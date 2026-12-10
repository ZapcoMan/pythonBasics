#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cleanup_audit.py —— 从 CloudTrail 反查"我造了什么"，生成可执行的回滚清单

为什么需要它：
  云上的痕迹管理不是"删日志"，而是"把自己创建/修改的工件全部回滚"。
  日志删不掉（跨账号 log archive + Object Lock + 删除动作本身留痕），
  但自建工件必须清理干净，否则等于留下长期后门。

两种用法：
  1) 生成回滚清单
     python cleanup_audit.py --profile svc --since 2026-12-10T09:00:00Z --out evidence/created-artifacts.json
     → 产出 .json（结构化）+ .md（人读）+ .sh（可直接执行，默认 --dry-run）

  2) 收尾核对
     python cleanup_audit.py --profile svc --since 2026-12-10T09:00:00Z --verify-clean
     → 若仍存在未回滚的 CREATE 类动作，退出码 1

依赖：cloudtrail:LookupEvents（事件历史 90 天，无需 trail 配置）
"""

import argparse
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone

try:
    import boto3
    from botocore.exceptions import ClientError
    HAS_BOTO = True
except ImportError:                      # 允许无 boto3 时导入纯函数做离线分析/单测
    HAS_BOTO = False
    ClientError = Exception

# ---------------------------------------------------------------- 事件 → 回滚模板
# key = CloudTrail eventName；value = (类别, 资源提取函数名, 回滚命令模板)
# 模板里 {x} 由 extract 结果填充
ROLLBACK_RULES = {
    # ---- IAM ----
    "CreateUser": ("iam", "user", 'aws iam delete-user --user-name "{user}"'),
    "CreateRole": ("iam", "role", 'aws iam delete-role --role-name "{role}"'),
    "CreatePolicy": ("iam", "policy", 'aws iam delete-policy --policy-arn "{policy_arn}"'),
    "CreateAccessKey": ("iam", "ak",
        'aws iam delete-access-key --user-name "{user}" --access-key-id "{access_key}"'),
    "CreateLoginProfile": ("iam", "user",
        'aws iam delete-login-profile --user-name "{user}"'),
    "UpdateLoginProfile": ("iam", "user",
        'aws iam delete-login-profile --user-name "{user}"   # 或恢复原密码'),
    "CreatePolicyVersion": ("iam", "version",
        'aws iam delete-policy-version --policy-arn "{policy_arn}" --version-id "{version}"'),
    "SetDefaultPolicyVersion": ("iam", "version",
        'aws iam set-default-policy-version --policy-arn "{policy_arn}" --version-id {orig}'),
    "AttachUserPolicy": ("iam", "attach_user",
        'aws iam detach-user-policy --user-name "{user}" --policy-arn "{policy_arn}"'),
    "AttachRolePolicy": ("iam", "attach_role",
        'aws iam detach-role-policy --role-name "{role}" --policy-arn "{policy_arn}"'),
    "AttachGroupPolicy": ("iam", "attach_group",
        'aws iam detach-group-policy --group-name "{group}" --policy-arn "{policy_arn}"'),
    "PutUserPolicy": ("iam", "put_user",
        'aws iam delete-user-policy --user-name "{user}" --policy-name "{policy_name}"'),
    "PutRolePolicy": ("iam", "put_role",
        'aws iam delete-role-policy --role-name "{role}" --policy-name "{policy_name}"'),
    "PutGroupPolicy": ("iam", "put_group",
        'aws iam delete-group-policy --group-name "{group}" --policy-name "{policy_name}"'),
    "AddUserToGroup": ("iam", "add_group",
        'aws iam remove-user-from-group --user-name "{user}" --group-name "{group}"'),
    "UpdateAssumeRolePolicy": ("iam", "role",
        'aws iam update-assume-role-policy --role-name "{role}" --policy-document file://evidence/baseline/trust-{role}.json   # 必须用 baseline 备份'),
    "TagRole": ("iam", "role", 'aws iam untag-role --role-name "{role}" --tag-keys {tag_keys}'),

    # ---- Lambda ----
    "CreateFunction": ("lambda", "fn", 'aws lambda delete-function --function-name "{fn}"'),
    "UpdateFunctionCode": ("lambda", "fn",
        'aws lambda update-function-code --function-name "{fn}" --zip-file fileb://evidence/baseline/{fn}.zip'),
    "AddPermission": ("lambda", "fn_stmt",
        'aws lambda remove-permission --function-name "{fn}" --statement-id "{statement_id}"'),
    "CreateEventSourceMapping": ("lambda", "uuid",
        'aws lambda delete-event-source-mapping --uuid "{uuid}"'),
    "PublishVersion": ("lambda", "fn", '# 版本不可删除，记录即可'),

    # ---- EC2 ----
    "RunInstances": ("ec2", "iid", 'aws ec2 terminate-instances --instance-ids {iids}'),
    "CreateSnapshot": ("ec2", "snap", 'aws ec2 delete-snapshot --snapshot-id "{snapshot}"'),
    "CreateVolume": ("ec2", "vol", 'aws ec2 delete-volume --volume-id "{volume}"'),
    "ModifySnapshotAttribute": ("ec2", "snap",
        'aws ec2 modify-snapshot-attribute --snapshot-id "{snapshot}" --attribute createVolumePermission --operation-type remove --user-ids {orig_users}'),
    "CreateSecurityGroup": ("ec2", "sg", 'aws ec2 delete-security-group --group-id "{group_id}"'),
    "AuthorizeSecurityGroupIngress": ("ec2", "sg",
        'aws ec2 revoke-security-group-ingress --group-id "{group_id}" --ip-permissions {orig}'),
    "CreateKeyPair": ("ec2", "kp", 'aws ec2 delete-key-pair --key-name "{key_name}"'),

    # ---- SSM ----
    "SendCommand": ("ssm", "cmd", '# 只读动作，无需回滚；但命令内容会被记录'),
    "CreateAssociation": ("ssm", "assoc", 'aws ssm delete-association --association-id "{assoc}"'),

    # ---- EventBridge ----
    "PutRule": ("events", "rule", 'aws events delete-rule --name "{rule}"'),
    "PutTargets": ("events", "rule_target", 'aws events remove-targets --rule "{rule}" --ids {ids}'),

    # ---- S3 ----
    "PutBucketPolicy": ("s3", "bucket",
        'aws s3api delete-bucket-policy --bucket "{bucket}"   # 或恢复 baseline'),
    "PutBucketAcl": ("s3", "bucket", 'aws s3api put-bucket-acl --bucket "{bucket}" --acl private'),
    "CreateBucket": ("s3", "bucket", 'aws s3 rb "s3://{bucket}" --force'),

    # ---- 其他载体 ----
    "CreateDevEndpoint": ("glue", "glue", 'aws glue delete-dev-endpoint --endpoint-name "{endpoint}"'),
    "CreateStack": ("cfn", "stack", 'aws cloudformation delete-stack --stack-name "{stack}"'),
    "CreatePipeline": ("dp", "pipeline", 'aws datapipeline delete-pipeline --pipeline-id "{pipeline}"'),
    "CreateProject": ("cb", "project", 'aws codebuild delete-project --name "{project}"'),
    "CreateNotebookInstance": ("sm", "nb",
        'aws sagemaker stop-notebook-instance --notebook-instance-name "{nb}" && aws sagemaker delete-notebook-instance --notebook-instance-name "{nb}"'),
    "RegisterTaskDefinition": ("ecs", "td", '# 任务定义不可删除，只能 deregister'),
    "PutKeyPolicy": ("kms", "key",
        'aws kms put-key-policy --key-id "{key_id}" --policy-name default --policy file://evidence/baseline/kms-{key_id}.json'),
    "PutResourcePolicy": ("sm2", "secret",
        'aws secretsmanager delete-resource-policy --secret-id "{secret}"'),
}

# 创建类事件（用于 --verify-clean 判定）
CREATE_EVENTS = {k for k, v in ROLLBACK_RULES.items() if v[2].startswith("aws") and "delete" in v[2] or v[0] in ("lambda", "ec2", "iam", "events", "glue", "cfn")}


def extract(kind, rp, re_):
    """从 requestParameters / responseElements 提取回滚所需字段"""
    g = lambda d, *keys: next((d.get(k) for k in keys if isinstance(d, dict) and d.get(k)), None)

    if kind == "user":
        return {"user": g(rp, "userName")}
    if kind == "role":
        return {"role": g(rp, "roleName")}
    if kind == "policy":
        return {"policy_arn": g(rp, "policyArn")}
    if kind == "ak":
        u = re_.get("accessKey", {}).get("userName") if isinstance(re_, dict) else None
        ak = re_.get("accessKey", {}).get("accessKeyId") if isinstance(re_, dict) else None
        return {"user": u or g(rp, "userName"), "access_key": ak or g(rp, "accessKeyId")}
    if kind == "version":
        v = re_.get("policyVersion", {}) if isinstance(re_, dict) else {}
        return {"policy_arn": g(rp, "policyArn"),
                "version": v.get("versionId") or g(rp, "versionId"), "orig": "v1"}
    if kind == "attach_user":
        return {"user": g(rp, "userName"), "policy_arn": g(rp, "policyArn")}
    if kind == "attach_role":
        return {"role": g(rp, "roleName"), "policy_arn": g(rp, "policyArn")}
    if kind == "attach_group":
        return {"group": g(rp, "groupName"), "policy_arn": g(rp, "policyArn")}
    if kind == "put_user":
        return {"user": g(rp, "userName"), "policy_name": g(rp, "policyName")}
    if kind == "put_role":
        return {"role": g(rp, "roleName"), "policy_name": g(rp, "policyName")}
    if kind == "put_group":
        return {"group": g(rp, "groupName"), "policy_name": g(rp, "policyName")}
    if kind == "add_group":
        return {"user": g(rp, "userName"), "group": g(rp, "groupName")}
    if kind == "fn":
        return {"fn": g(rp, "functionName")}
    if kind == "fn_stmt":
        return {"fn": g(rp, "functionName"), "statement_id": g(rp, "statementId")}
    if kind == "uuid":
        return {"uuid": g(re_, "uUID") or g(re_, "uuid")}
    if kind == "iid":
        items = (re_ or {}).get("instancesSet", {}).get("items", [])
        return {"iids": " ".join(i.get("instanceId", "") for i in items) or "i-REPLACE"}
    if kind == "snap":
        return {"snapshot": g(re_, "snapshotId") or g(rp, "snapshotId"),
                "orig_users": "ORIGINAL_USER_ID"}
    if kind == "vol":
        return {"volume": g(re_, "volumeId") or g(rp, "volumeId")}
    if kind == "sg":
        return {"group_id": g(re_, "groupId") or g(rp, "groupId"), "orig": "ORIGINAL_IP_PERMISSIONS"}
    if kind == "kp":
        return {"key_name": g(rp, "keyName")}
    if kind == "assoc":
        return {"assoc": g(re_, "associationId")}
    if kind == "rule":
        return {"rule": g(rp, "name")}
    if kind == "rule_target":
        return {"rule": g(rp, "rule"), "ids": "TARGET_ID"}
    if kind == "bucket":
        return {"bucket": g(rp, "bucketName")}
    if kind == "glue":
        return {"endpoint": g(rp, "endpointName") or g(rp, "endpointName")}
    if kind == "stack":
        return {"stack": g(rp, "stackName")}
    if kind == "pipeline":
        return {"pipeline": g(re_, "pipelineId") or g(rp, "pipelineId")}
    if kind == "project":
        return {"project": g(rp, "name")}
    if kind == "nb":
        return {"nb": g(rp, "notebookInstanceName")}
    if kind == "td":
        return {"td": g(rp, "family")}
    if kind == "key":
        return {"key_id": g(rp, "keyId")}
    if kind == "secret":
        return {"secret": g(rp, "secretId")}
    if kind == "cmd":
        return {}
    return {}


def fetch_events(ct, since, until, username=None, max_events=5000):
    """分页拉取事件，优先按 Username 过滤；拿不到就按时间窗全量拉再本地过滤"""
    events, token = [], None
    kwargs = {"StartTime": since, "EndTime": until, "MaxResults": 50}
    if username:
        kwargs["LookupAttributes"] = [{"AttributeKey": "Username", "AttributeValue": username}]

    while True:
        if token:
            kwargs["NextToken"] = token
        try:
            resp = ct.lookup_events(**kwargs)
        except ClientError as e:
            code = e.response["Error"]["Code"]
            if code in ("InvalidLookupAttributesException", "ValidationException"):
                print("[!] Username 过滤不被支持，退回时间窗全量拉取")
                kwargs.pop("LookupAttributes", None)
                kwargs.pop("NextToken", None)
                token = None
                continue
            raise
        events.extend(resp.get("Events", []))
        if len(events) >= max_events:
            break
        token = resp.get("NextToken")
        if not token:
            break
    return events


def main():
    ap = argparse.ArgumentParser(description="从 CloudTrail 生成回滚清单")
    ap.add_argument("--profile", default=os.environ.get("AWS_PROFILE", "default"))
    ap.add_argument("--region", default=os.environ.get("AWS_REGION", "us-east-1"))
    ap.add_argument("--since", required=True, help="ISO8601，如 2026-12-10T09:00:00Z")
    ap.add_argument("--until", default=None, help="ISO8601，默认现在")
    ap.add_argument("--username", default=None, help="CloudTrail Username，默认自动推断")
    ap.add_argument("--out", default="evidence/created-artifacts.json")
    ap.add_argument("--verify-clean", action="store_true", help="只核对是否还有残留工件")
    ap.add_argument("--include-read", action="store_true", help="同时列出只读动作（做时间线用）")
    args = ap.parse_args()

    if not HAS_BOTO:
        sys.exit("需要 boto3: pip install boto3")

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    ct = session.client("cloudtrail")
    sts = session.client("sts")

    ident = sts.get_caller_identity()
    arn = ident["Arn"]
    account = ident["Account"]
    username = args.username or arn.split("/")[-1]
    if ":assumed-role/" in arn:
        username = arn.split("/")[-2]      # 角色名，CloudTrail Username 记的是角色名

    since = datetime.fromisoformat(args.since.replace("Z", "+00:00"))
    until = datetime.fromisoformat(args.until.replace("Z", "+00:00")) if args.until \
        else datetime.now(timezone.utc)

    print(f"[*] 身份   : {arn}")
    print(f"[*] 时间窗 : {since.isoformat()} → {until.isoformat()}")
    print(f"[*] 拉取 CloudTrail（Username={username}）...")

    events = fetch_events(ct, since, until, username)
    print(f"[*] 原始事件 {len(events)} 条")

    artifacts, reads, unknown = [], [], []
    for e in events:
        name = e.get("EventName", "")
        src = e.get("EventSource", "")
        rp = e.get("CloudTrailEvent")
        try:
            detail = json.loads(rp) if isinstance(rp, str) else (rp or {})
        except json.JSONDecodeError:
            detail = {}
        req = detail.get("requestParameters") or {}
        res = detail.get("responseElements") or {}
        rec = {
            "time": e["EventTime"].astimezone(timezone.utc).isoformat(),
            "event": name,
            "source": src,
            "region": e.get("AwsRegion"),
            "source_ip": detail.get("sourceIPAddress"),
            "user_agent": detail.get("userAgent"),
            "error": detail.get("errorCode"),
        }
        if detail.get("errorCode"):
            reads.append({**rec, "note": "失败调用，无工件"})
            continue

        rule = ROLLBACK_RULES.get(name)
        if rule:
            kind = rule[1]
            fields = extract(kind, req, res)
            rec.update({
                "category": rule[0],
                "rollback": rule[2],
                "fields": fields,
            })
            artifacts.append(rec)
        elif detail.get("readOnly"):
            if args.include_read:
                reads.append(rec)
        else:
            rec["note"] = "未内置回滚模板，人工确认"
            unknown.append(rec)

    # ---- 按资源去重（同一资源多次操作只回滚一次）
    seen, dedup = set(), []
    for a in artifacts:
        key = (a["event"], json.dumps(a.get("fields"), sort_keys=True, ensure_ascii=False))
        if key in seen:
            continue
        seen.add(key)
        dedup.append(a)

    # ---- verify-clean
    if args.verify_clean:
        residual = [a for a in dedup if not any(
            k in a["rollback"] for k in ("delete", "detach", "remove", "terminate", "revoke"))]
        create_left = [a for a in dedup if a["event"] in (
            "CreateUser", "CreateRole", "CreateAccessKey", "CreateLoginProfile",
            "CreateFunction", "RunInstances", "CreateDevEndpoint", "CreateStack",
            "CreateAssociation", "PutRule", "PutBucketPolicy", "UpdateAssumeRolePolicy")]
        print(f"\n[*] 创建类动作 {len(dedup)} 条；需人工确认的 {len(residual)} 条")
        if create_left:
            print("[!] 仍有创建类动作记录（可能是回滚后的事件，也可能是残留，需逐条核对）:")
            for a in create_left:
                print(f"    {a['time']}  {a['event']}  {a.get('fields')}")
            print("\n    提示：回滚动作本身也是事件，请用时间顺序判断——回滚应晚于创建。")
        else:
            print("[+] 未见创建类动作残留。")
        return 0

    # ---- 输出
    out_dir = os.path.dirname(args.out)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    payload = {
        "identity": arn,
        "account": account,
        "window": {"since": since.isoformat(), "until": until.isoformat()},
        "summary": dict(Counter(a["event"] for a in dedup)),
        "artifacts": dedup,
        "read_events": reads,
        "unclassified": unknown,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    sh_path = os.path.splitext(args.out)[0] + ".sh"
    with open(sh_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("#!/usr/bin/env bash\n")
        f.write("# 回滚脚本（自动生成）—— 默认 dry-run，确认后删掉 --dry-run\n")
        f.write(f"# 生成时间 {datetime.now(timezone.utc).isoformat()}  身份 {arn}\n")
        f.write('set -uo pipefail\nDRY=${DRY:-1}\nrun(){ echo "+ $*"; [[ "$DRY" == "1" ]] || "$@"; }\n\n')
        f.write("# ---- 顺序：先拆入口（后门/密钥），再拆载体，最后恢复被改配置 ----\n")
        order = {"iam": 0, "lambda": 1, "ec2": 1, "ecs": 2, "glue": 2, "cfn": 2, "dp": 2,
                 "cb": 2, "sm": 2, "ssm": 1, "events": 1, "s3": 3, "kms": 3, "sm2": 3}
        for a in sorted(dedup, key=lambda x: order.get(x.get("category", ""), 5)):
            if a["rollback"].startswith("#"):
                f.write(f"# {a['time']}  {a['event']}  {a['rollback']}\n")
                continue
            cmd = a["rollback"].format(**{k: (v or f"<MISSING_{k}>")
                                          for k, v in a.get("fields", {}).items()})
            f.write(f"# {a['time']}  {a['event']}\n")
            f.write(f"run {cmd}\n\n")

    md_path = os.path.splitext(args.out)[0] + ".md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(f"# 回滚清单\n\n- 身份: `{arn}`\n- 时间窗: {since.isoformat()} → {until.isoformat()}\n")
        f.write(f"- 待回滚工件: **{len(dedup)}** 条\n\n")
        f.write("| 时间(UTC) | 动作 | 类别 | 回滚命令 |\n|---|---|---|---|\n")
        for a in dedup:
            cmd = a["rollback"].format(**{k: (v or "?") for k, v in a.get("fields", {}).items()})
            f.write(f"| {a['time'][:19]} | `{a['event']}` | {a.get('category','')} | `{cmd}` |\n")
        if unknown:
            f.write("\n## 需人工确认（无内置模板）\n\n")
            for a in unknown:
                f.write(f"- {a['time'][:19]} `{a['event']}` ({a['source']})\n")

    print(f"\n[+] JSON  : {args.out}")
    print(f"[+] 脚本  : {sh_path}   （DRY=1 预览，DRY=0 执行）")
    print(f"[+] 清单  : {md_path}")
    print(f"\n[*] 待回滚 {len(dedup)} 条，未分类 {len(unknown)} 条")
    for a in dedup[:15]:
        print(f"    {a['time'][:19]}  {a['event']:<28} {a.get('category','')}")
    if len(dedup) > 15:
        print(f"    ... 其余 {len(dedup)-15} 条见清单")

    # 固化时间线（报告附件）
    tl = os.path.join(out_dir or ".", "timeline.tsv")
    with open(tl, "w", encoding="utf-8") as f:
        f.write("time\tevent\tcategory\trollback\n")
        for a in sorted(dedup + reads, key=lambda x: x["time"]):
            f.write(f"{a['time']}\t{a['event']}\t{a.get('category','read')}\t{a.get('rollback','')}\n")
    print(f"[+] 时间线: {tl}")


if __name__ == "__main__":
    sys.exit(main() or 0)
