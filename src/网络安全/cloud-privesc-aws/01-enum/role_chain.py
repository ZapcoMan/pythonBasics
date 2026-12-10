#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
role_chain.py —— AWS 角色信任链分析器

回答三个问题：
  1. 以我当前身份，能直接 AssumeRole 到哪些角色？
  2. 从这些角色出发，多跳之后能到哪些更高权的角色？
  3. 哪条路径最短、哪条路径上的角色最"值钱"？

原理：角色能否被假设只由 trust policy(AssumeRolePolicyDocument) 决定，
      与角色自身权限无关。因此把全账号角色信任关系建成有向图，
      以当前身份为起点做 BFS 即可。

用法：
    python role_chain.py --profile svc-backup
    python role_chain.py --profile svc --start arn:aws:iam::111122223333:user/svc-backup
    python role_chain.py --profile svc --cache evidence/roles-cache.json --out evidence/role-graph
    python role_chain.py --profile svc --include-resource-policies

输出：
    <out>.json   完整图数据（节点评分、边、路径、风险标签）
    <out>.dot    graphviz 源码，可 dot -Tpng 出图
    控制台       按评分降序的可达角色 + 最短提权路径
"""

import argparse
import json
import os
import re
import sys
from collections import deque
from datetime import datetime, timezone

try:
    import boto3
    from botocore.exceptions import ClientError, NoCredentialsError
    HAS_BOTO = True
except ImportError:                      # 允许无 boto3 时导入纯函数做离线分析/单测
    HAS_BOTO = False
    ClientError = NoCredentialsError = Exception

# ---------------------------------------------------------------- 权限评分

# 命中即视为"直接一步到管理员"的动作前缀/关键字
CRITICAL_ACTIONS = {
    "iam:createpolicyversion": 100,
    "iam:setdefaultpolicyversion": 95,
    "iam:attachuserpolicy": 100,
    "iam:attachrolepolicy": 100,
    "iam:attachgrouppolicy": 95,
    "iam:putuserpolicy": 100,
    "iam:putrolepolicy": 100,
    "iam:putgrouppolicy": 95,
    "iam:createaccesskey": 90,
    "iam:createloginprofile": 90,
    "iam:updateloginprofile": 85,
    "iam:addusertogroup": 85,
    "iam:updateassumerolepolicy": 100,
    "iam:createuser": 70,
    "iam:createrole": 70,
    "iam:passrole": 80,
    "lambda:createfunction": 80,
    "lambda:updatefunctioncode": 80,
    "ec2:runinstances": 75,
    "ssm:sendcommand": 70,
    "cloudformation:createstack": 75,
    "glue:createdevendpoint": 75,
    "datapipeline:createpipeline": 70,
    "codebuild:startbuild": 65,
    "ecs:registertaskdefinition": 65,
    "secretsmanager:getsecretvalue": 60,
    "ssm:getparametersbypath": 55,
    "kms:putkeypolicy": 65,
    "organizations:*": 90,
    "sts:assumerole": 40,
}

DATA_ACTIONS = ("s3:getobject", "s3:listbucket", "kms:decrypt", "ssm:getparameter",
                "ec2:describ", "lambda:getfunction", "dynamodb:getitem", "sqs:receive")


def score_statement(stmt):
    """给一条 IAM 语句打分，返回 (分数, 命中的动作列表)"""
    if stmt.get("Effect") != "Allow":
        return 0, []
    actions = stmt.get("Action", [])
    if isinstance(actions, str):
        actions = [actions]
    hits, best = [], 0
    for a in actions:
        al = a.lower()
        if al in ("*", "*:*"):
            hits.append(a)
            best = max(best, 100)
            continue
        for key, val in CRITICAL_ACTIONS.items():
            if al == key or al == key.split(":")[0] + ":*" :
                hits.append(a)
                best = max(best, val)
        if any(al == d or al.startswith(d) for d in DATA_ACTIONS):
            hits.append(a)
            best = max(best, 30)
    # 有 Resource: * 时加权
    res = stmt.get("Resource", "*")
    if best >= 70 and (res == "*" or res == ["*"] or res == [{"*"}]):
        best = min(100, best + 5)
    return best, hits


def score_document(doc):
    total, hits = 0, []
    stmts = doc.get("Statement", []) if isinstance(doc, dict) else []
    if isinstance(stmts, dict):
        stmts = [stmts]
    for s in stmts:
        sc, h = score_statement(s)
        total = max(total, sc)
        hits.extend(h)
    return total, sorted(set(hits))


# ---------------------------------------------------------------- 信任策略匹配

def principal_matches(principal, identity_arn, account_id):
    """
    判断 trust policy 的 Principal 是否覆盖当前身份。
    principal 可能是 str / list / {"AWS": ...} / {"Service": ...} / {"Federated": ...}
    """
    if principal == "*":
        return True, "Principal=* (任意主体)"

    vals = []
    if isinstance(principal, str):
        vals = [principal]
    elif isinstance(principal, list):
        vals = principal
    elif isinstance(principal, dict):
        for k in ("AWS", "Service", "Federated", "CanonicalUser"):
            v = principal.get(k)
            if v is None:
                continue
            vals.extend(v if isinstance(v, list) else [v])
            if k == "Service":
                return False, f"仅服务主体 {v}"

    for v in vals:
        if not isinstance(v, str):
            continue
        if v == identity_arn:
            return True, f"精确匹配 {v}"
        if v == "*":
            return True, "Principal 含 *"
        # 账号根：该账号内任意主体都可 assume
        if re.fullmatch(r"arn:aws:iam::\d{12}:root", v):
            if f":{account_id}:" in v:
                return True, f"账号根 {v}（本账号任意主体）"
            return False, f"账号根 {v}（其他账号）"
        # 通配 arn
        if "*" in v:
            pat = "^" + re.escape(v).replace(r"\*", ".*") + "$"
            if re.match(pat, identity_arn):
                return True, f"通配匹配 {v}"
    return False, "无匹配主体"


def trust_risks(doc):
    """给信任策略打风险标签"""
    risks = []
    text = json.dumps(doc, ensure_ascii=False)
    stmts = doc.get("Statement", []) if isinstance(doc, dict) else []
    if isinstance(stmts, dict):
        stmts = [stmts]
    for s in stmts:
        cond = s.get("Condition") or {}
        p = s.get("Principal")
        if p == "*" or (isinstance(p, dict) and p.get("AWS") == "*"):
            risks.append("PRINCIPAL_WILDCARD: 任意主体可假设，极高危")
        pj = json.dumps(p, ensure_ascii=False) if p else ""
        if ":root" in pj and "Condition" not in s:
            risks.append("ACCOUNT_ROOT_NO_CONDITION: 信任整账号且无条件，跨账号横向入口")
        if "Federated" in pj:
            if "StringLike" in json.dumps(cond) and "sub" in json.dumps(cond):
                risks.append("OIDC_SUB_WILDLIKE: OIDC sub 使用通配，可在对应租户内自建主体换凭据")
            if not cond:
                risks.append("FEDERATED_NO_CONDITION: 联合身份信任无 Condition 约束")
        if "Service" in pj and not cond:
            risks.append("SERVICE_NO_SOURCE_CONDITION: 服务主体无 SourceAccount/SourceArn 约束，存在混淆代理")
        if "ExternalId" not in json.dumps(cond) and "root" in pj and "sts:ExternalId" not in text:
            risks.append("NO_EXTERNAL_ID: 第三方角色缺少 ExternalId")
    return sorted(set(risks))


# ---------------------------------------------------------------- 数据采集

def collect_roles(session, cache_path=None, refresh=False):
    if cache_path and os.path.exists(cache_path) and not refresh:
        with open(cache_path, encoding="utf-8") as f:
            print(f"[*] 复用缓存 {cache_path}")
            return json.load(f)

    iam = session.client("iam")
    roles, marker = [], None
    while True:
        kw = {"MaxItems": 200}
        if marker:
            kw["Marker"] = marker
        resp = iam.list_roles(**kw)
        roles.extend(resp.get("Roles", []))
        if not resp.get("IsTruncated"):
            break
        marker = resp.get("Marker")
    print(f"[*] 拉到 {len(roles)} 个角色")

    out = []
    for r in roles:
        item = {
            "name": r["RoleName"],
            "arn": r["Arn"],
            "trust": r.get("AssumeRolePolicyDocument", {}),
            "description": r.get("Description", ""),
            "max_session": r.get("MaxSessionDuration"),
        }
        # 尝试拉附加策略，失败则置空（权限不足时不影响建图）
        try:
            att = iam.list_attached_role_policies(RoleName=r["RoleName"]).get("AttachedPolicies", [])
            item["attached"] = [a["PolicyArn"] for a in att]
        except ClientError:
            item["attached"] = None
        try:
            inline = iam.list_role_policies(RoleName=r["RoleName"]).get("PolicyNames", [])
            item["inline"] = inline
        except ClientError:
            item["inline"] = None
        out.append(item)

    if cache_path:
        os.makedirs(os.path.dirname(cache_path) or ".", exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(f"[*] 缓存写入 {cache_path}")
    return out


def policy_score_by_arn(session, arns):
    """按策略 ARN 聚合评分（管理员托管策略直接 100）"""
    score, hits = 0, []
    iam = session.client("iam")
    for arn in arns or []:
        if arn.endswith("AdministratorAccess"):
            return 100, ["AdministratorAccess"]
        if arn.endswith("PowerUserAccess"):
            score = max(score, 90)
            hits.append("PowerUserAccess")
            continue
        try:
            meta = iam.get_policy(PolicyArn=arn)["Policy"]
            ver = iam.get_policy_version(PolicyArn=arn,
                                         VersionId=meta["DefaultVersionId"])["PolicyVersion"]["Document"]
            s, h = score_document(ver)
            score = max(score, s)
            hits.extend(h)
        except ClientError:
            continue
    return score, sorted(set(hits))


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser(description="AWS 角色信任链 BFS 分析")
    ap.add_argument("--profile", default=os.environ.get("AWS_PROFILE", "default"))
    ap.add_argument("--region", default=os.environ.get("AWS_REGION", "us-east-1"))
    ap.add_argument("--start", help="起始主体 ARN，默认取 sts:GetCallerIdentity")
    ap.add_argument("--out", default="evidence/role-graph", help="输出前缀")
    ap.add_argument("--cache", default="evidence/roles-cache.json")
    ap.add_argument("--refresh", action="store_true", help="忽略缓存重新拉取")
    ap.add_argument("--deep-score", action="store_true",
                    help="解析托管策略文档给角色打分（更准但更慢、需要 iam:GetPolicyVersion）")
    ap.add_argument("--max-depth", type=int, default=6)
    args = ap.parse_args()

    if not HAS_BOTO:
        sys.exit("需要 boto3: pip install boto3")

    session = boto3.Session(profile_name=args.profile, region_name=args.region)

    try:
        ident = session.client("sts").get_caller_identity()
    except NoCredentialsError:
        sys.exit("[-] 凭据不可用")
    start_arn = args.start or ident["Arn"]
    account = ident["Account"]
    print(f"[*] 起点身份: {start_arn}")
    print(f"[*] 账号: {account}")

    roles = collect_roles(session, args.cache, args.refresh)
    by_arn = {r["arn"]: r for r in roles}

    # ---- 边：谁能 assume 谁
    print("[*] 解析信任策略 ...")
    edges = []          # (from_pattern, to_role_arn, reason, risks)
    for r in roles:
        risks = trust_risks(r["trust"])
        stmts = r["trust"].get("Statement", []) if isinstance(r["trust"], dict) else []
        if isinstance(stmts, dict):
            stmts = [stmts]
        for s in stmts:
            if s.get("Effect") != "Allow":
                continue
            act = s.get("Action", [])
            act = [act] if isinstance(act, str) else act
            if not any(a in ("sts:AssumeRole", "sts:*", "*") for a in act):
                continue
            p = s.get("Principal")
            edges.append({"role": r["arn"], "principal": p, "condition": s.get("Condition"),
                          "risks": risks})

    # ---- 建图：从起点 BFS
    # 节点 = 角色 ARN；起点单独作为虚拟节点
    graph = {start_arn: []}
    path_of = {start_arn: [start_arn]}
    reachable = []          # (depth, role_arn, reason, risks)
    q = deque([(start_arn, 0)])
    visited = {start_arn}

    while q:
        cur, depth = q.popleft()
        if depth >= args.max_depth:
            continue
        for e in edges:
            target = e["role"]
            if target in visited:
                continue
            ok, reason = principal_matches(e["principal"], cur, account)
            # 角色会话身份也要能用角色 ARN 去匹配信任（很多 trust 直接写 role arn）
            if not ok and ":assumed-role/" in cur:
                role_arn = re.sub(r":assumed-role/([^/]+)/.*", r":role/\1", cur)
                ok, reason = principal_matches(e["principal"], role_arn, account)
                if ok:
                    reason += "（角色 ARN 匹配）"
            if not ok:
                continue
            visited.add(target)
            graph.setdefault(cur, []).append(target)
            path_of[target] = path_of[cur] + [target]
            reachable.append({"depth": depth + 1, "arn": target, "via": reason,
                              "risks": e["risks"],
                              "path": path_of[target]})
            q.append((target, depth + 1))

    # ---- 评分
    print(f"[*] 可达角色 {len(reachable)} 个，计算权限分 ...")
    nodes = []
    for item in reachable:
        r = by_arn.get(item["arn"], {})
        if args.deep_score and r.get("attached"):
            sc, hits = policy_score_by_arn(session, r["attached"])
        else:
            # 浅评分：只看策略名是否暗示高权
            names = " ".join(r.get("attached") or [])
            sc, hits = 0, []
            for kw, val in (("AdministratorAccess", 100), ("PowerUser", 90),
                            ("IAMFullAccess", 100), ("*FullAccess", 60),
                            ("SecurityAudit", 50), ("ReadOnly", 20)):
                if kw in names:
                    sc = max(sc, val)
                    hits.append(kw)
        item["score"] = sc
        item["permission_hints"] = hits
        item["role_name"] = r.get("name", item["arn"].split("/")[-1])
        item["description"] = r.get("description", "")
        nodes.append(item)

    nodes.sort(key=lambda x: (-x["score"], x["depth"]))

    # ---- 控制台输出
    print("\n" + "=" * 78)
    print("可 达 角 色（按权限分降序）")
    print("=" * 78)
    if not nodes:
        print("  (无) 当前身份无法 AssumeRole 到任何角色。")
        print("  下一步：检查 iam:PassRole + 计算服务载体，或看资源策略直连。")
    for n in nodes:
        flag = "★ ADMIN" if n["score"] >= 95 else ("☆ HIGH" if n["score"] >= 75 else "  ")
        print(f"\n{flag} [{n['score']:3d}] {n['role_name']}  (跳数 {n['depth']})")
        print(f"       ARN : {n['arn']}")
        print(f"       依据: {n['via']}")
        if n["permission_hints"]:
            print(f"       权限: {', '.join(n['permission_hints'])}")
        if n["risks"]:
            for rk in n["risks"]:
                print(f"       ⚠ {rk}")
        print("       路径: " + "  →  ".join(p.split("/")[-1] for p in n["path"]))

    # ---- 落盘
    out_dir = os.path.dirname(args.out)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    data = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "account": account,
        "start": start_arn,
        "total_roles": len(roles),
        "reachable": nodes,
        "edges": edges,
    }
    with open(args.out + ".json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    # graphviz
    lines = ["digraph role_chain {", '  rankdir=LR;',
             '  node [shape=box, style="rounded,filled", fontname="Helvetica"];',
             f'  "START" [label="{start_arn.split("/")[-1]}", fillcolor="#ffd9d9"];']
    for n in nodes:
        color = "#ffb3b3" if n["score"] >= 95 else ("#ffe0a3" if n["score"] >= 75 else "#dbe9ff")
        lines.append(f'  "{n["arn"]}" [label="{n["role_name"]}\\n[{n["score"]}]", fillcolor="{color}"];')
    for p in path_of.values():
        for a, b in zip(p, p[1:]):
            la = "START" if a == start_arn else a
            lb = "START" if b == start_arn else b
            lines.append(f'  "{la}" -> "{lb}";')
    lines.append("}")
    with open(args.out + ".dot", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"\n[+] 图数据: {args.out}.json")
    print(f"[+] 出图  : dot -Tpng {args.out}.dot -o {args.out}.png")
    print("\n[*] 拿到高权角色后，按 02-privesc/privesc_matrix.md 兑换成管理员。")


if __name__ == "__main__":
    main()
