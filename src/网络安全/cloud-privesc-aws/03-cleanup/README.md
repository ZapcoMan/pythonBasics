# 痕迹管理与收尾（L5）

## 一、先明确一件事：云上的"抹痕"是什么

不是删日志。云环境里日志的设计目标就是"操作者删不掉"：

| 机制 | 为什么删不掉 |
|---|---|
| CloudTrail 多账号投递 | 事件投到 **log archive 账号**的 S3，被测账号通常无 `s3:DeleteObject` 权限 |
| S3 Object Lock / Compliance 模式 | 保留期内任何人（含 root）都无法删除或覆盖 |
| CloudTrail Lake / 事件数据存储 | 追加写，无删除 API |
| 删除动作本身 | `StopLogging`、`DeleteTrail`、`DeleteLogGroup` 全部是管理事件，等于自报 |
| GuardDuty | 独立检测面，finding 与 CloudTrail 分离存储；停用 detector 也是事件 |
| AWS Config | 配置变更快照独立投递 |

所以在授权评估中，"痕迹清理"的正确工程定义是：

> **删掉自己创建的每一件工件（artifact），把被修改的配置恢复原状，并留下完整时间线作为报告附件。**

自建工件留着 = 事实上的后门，比日志问题严重得多。

## 二、你的动作落在哪些日志里

| 动作 | CloudTrail | GuardDuty finding | Config | 其他 |
|---|---|---|---|---|
| `GetCallerIdentity` | 管理事件 | `Discovery:IAMUser/…`（高频） | — | — |
| `ListRoles/ListUsers` | 管理事件 | `Discovery:IAMUser/AnomalousBehavior`（高频） | — | — |
| `SimulatePrincipalPolicy` | 管理事件 | `Discovery:IAMUser/…` | — | — |
| `CreateAccessKey` | 管理事件 + `responseElements` 含 AK | **`Persistence:IAMUser/UserPermissions` 必报** | 变更记录 | — |
| `CreateUser` / `CreateLoginProfile` | 管理事件 | `Persistence:IAMUser/…` 必报 | 变更记录 | — |
| `AttachUserPolicy` / `PutRolePolicy` | 管理事件 | `PrivilegeEscalation:User:IAM*` / `Persistence:IAMUser/UserPermissions` | 变更记录 | IAM Access Analyzer 会标"新增宽权限" |
| `UpdateAssumeRolePolicy` | 管理事件（含新旧策略全文） | `Persistence:IAMUser/UserPermissions` | 变更记录 | — |
| `PassRole` + `CreateFunction` | 两条管理事件，可用 `requestParameters.role` 串起来 | `PrivilegeEscalation:User/…`（组合规则） | — | — |
| `GetSecretValue` | **数据事件（默认不开）** | `CredentialAccess:…`（若开了数据事件） | — | Secrets Manager 自身无访问日志 |
| `S3 GetObject` | 数据事件（默认不开） | — | — | Server Access Log（若开启） |
| 从 EC2 访问 IMDS | — | `UnauthorizedAccess:IAMUser/InstanceCredentialExfiltration.*`（外部 IP 使用实例凭据） | — | VPC Flow Logs 有 `169.254.169.254` 连接记录 |
| `StopLogging` | 管理事件 | **`Stealth:IAMUser/CloudTrailLoggingDisabled` 必报** | 变更记录 | — |
| `DeleteTrail` / `DeleteLogGroup` | 管理事件 | `Stealth:*` | 变更记录 | — |

**结论性事实**：`GetSecretValue` 与 `S3 GetObject` 在数据事件未开启时几乎不留证据；而所有 IAM 写操作都是"双重留痕 + 高置信度告警"。这就是为什么提权链的优先级应当把"IAM 写"排在"读秘密"之后——只在必要时写。

## 三、测试前：baseline 备份（没备份就不要改）

```bash
mkdir -p evidence/baseline

# 1. 所有将被修改角色的信任策略
for r in $(cat evidence/target-roles.txt); do
  aws iam get-role --role-name "$r" --query 'Role.AssumeRolePolicyDocument' \
    > "evidence/baseline/trust-$r.json"
done

# 2. 所有将被改版本的策略：记录当前默认版本 + 全版本列表
aws iam list-policies --scope Local --query 'Policies[].[PolicyName,Arn,DefaultVersionId]' \
  --output text > evidence/baseline/policies.tsv
while read -r name arn ver; do
  aws iam get-policy-version --policy-arn "$arn" --version-id "$ver" \
    --query 'PolicyVersion.Document' > "evidence/baseline/policy-${name}-${ver}.json"
done < evidence/baseline/policies.tsv

# 3. 桶策略 / KMS 密钥策略 / SQS 队列策略
aws s3api get-bucket-policy --bucket "$B" --query Policy --output text \
  > evidence/baseline/bucket-$B.json 2>/dev/null || echo '{"note":"no policy"}' > evidence/baseline/bucket-$B.json
aws kms get-key-policy --key-id "$K" --policy-name default --query Policy --output text \
  > evidence/baseline/kms-$K.json

# 4. 将被改代码的 Lambda（原始 zip）
aws lambda get-function --function-name "$FN" --query 'Code.Location' --output text \
  | xargs curl -s -o "evidence/baseline/$FN.zip"

# 5. 账号现状快照（对比用）
aws iam get-account-authorization-details > evidence/baseline/authz-before.json
aws ec2 describe-instances --query 'Reservations[].Instances[].[InstanceId,State.Name]' \
  --output text > evidence/baseline/instances-before.tsv
```

## 四、自动生成回滚清单

```bash
python 03-cleanup/cleanup_audit.py \
  --profile svc-backup \
  --since 2026-12-10T09:00:00Z \
  --out evidence/created-artifacts.json
# 产出: created-artifacts.json / .md / .sh / timeline.tsv
```

`cleanup_audit.py` 做三件事：
1. 拉 CloudTrail 事件历史（按 Username 过滤，无需提前配 trail）
2. 把创建类事件映射到具体资源和回滚命令（内置 40+ 规则）
3. 生成 dry-run 脚本 + 人读清单 + 时间线

执行前先看：

```bash
DRY=1 bash evidence/created-artifacts.sh    # 只打印
DRY=0 bash evidence/created-artifacts.sh    # 真执行
```

## 五、回滚顺序（固定，别乱）

```
① 拆入口     删除 AK、登录配置、自建用户
② 回滚权限   恢复信任策略 → 切回原策略版本 → detach/delete 内联策略
③ 拆载体     删 Lambda / 终止实例 / 删 Glue Endpoint / 删 CFN Stack / 删 EventBridge 规则
④ 恢复数据面 桶策略、KMS 密钥策略、Secrets 资源策略
⑤ 清测试数据 删测试对象、删测试桶
⑥ 核对       再跑一次 cleanup_audit --verify-clean
```

为什么先拆入口：后门类工件（AK、登录密码、信任策略）只要还活着，后续所有回滚都可能被"重新打开"，而且它们是最容易被蓝队扫出来的东西。

## 六、逐项命令

```bash
# ---- ① IAM 后门 ----
aws iam delete-access-key --user-name "$U" --access-key-id "$AK"
aws iam delete-login-profile --user-name "$U"
aws iam remove-user-from-group --user-name "$U" --group-name "$G"
aws iam detach-user-policy --user-name "$U" --policy-arn "$POL"
aws iam delete-user-policy --user-name "$U" --policy-name "$PNAME"
aws iam delete-user --user-name "$U"

# ---- ② 权限回滚 ----
aws iam update-assume-role-policy --role-name "$ROLE" \
  --policy-document "file://evidence/baseline/trust-$ROLE.json"
aws iam detach-role-policy --role-name "$ROLE" \
  --policy-arn arn:aws:iam::aws:policy/AdministratorAccess
aws iam delete-role-policy --role-name "$ROLE" --policy-name debug-helper
aws iam set-default-policy-version --policy-arn "$POL" --version-id v1
aws iam delete-policy-version --policy-arn "$POL" --version-id v2

# ---- ③ 载体 ----
aws lambda delete-function --function-name audit-helper
aws lambda remove-permission --function-name "$FN" --statement-id "$SID"
aws events remove-targets --rule "$RULE" --ids "$TID"
aws events delete-rule --name "$RULE"
aws ec2 terminate-instances --instance-ids "$IID"
aws ec2 delete-snapshot --snapshot-id "$SNAP"
aws ec2 delete-volume --volume-id "$VOL"
aws ec2 delete-key-pair --key-name "$KP"
aws ec2 delete-security-group --group-id "$SG"
aws ssm delete-association --association-id "$AID"
aws glue delete-dev-endpoint --endpoint-name "$EP"
aws cloudformation delete-stack --stack-name "$STACK"
aws datapipeline delete-pipeline --pipeline-id "$PID"
aws codebuild delete-project --name "$PROJ"
aws sagemaker delete-notebook-instance --notebook-instance-name "$NB"

# ---- ④ 数据面 ----
aws s3api put-bucket-policy --bucket "$B" --policy "file://evidence/baseline/bucket-$B.json"
aws kms put-key-policy --key-id "$K" --policy-name default \
  --policy "file://evidence/baseline/kms-$K.json"
aws secretsmanager delete-resource-policy --secret-id "$SECRET"

# ---- ⑤ 测试数据 ----
aws s3 rm "s3://$B/redteam-test/" --recursive
aws s3api delete-objects --bucket "$B" --delete "$(aws s3api list-objects-v2 \
  --bucket "$B" --prefix redteam-test/ --query '{Objects:Contents[].{Key:Key}}' --output json)"

# ---- ⑥ 核对 ----
python 03-cleanup/cleanup_audit.py --profile "$PROFILE" \
  --since "$START" --verify-clean
aws iam get-account-authorization-details > evidence/baseline/authz-after.json
diff <(jq -S 'del(.ResponseMetadata)' evidence/baseline/authz-before.json) \
     <(jq -S 'del(.ResponseMetadata)' evidence/baseline/authz-after.json) \
  && echo "[+] IAM 已复原" || echo "[!] 仍有差异，逐条核对"
```

## 七、降低可见度的工程原则

目标是"不污染业务告警队列"，而不是规避取证。前提是与蓝队约定检测窗口并知会时间范围。

1. **不改 IAM，只读**。`GetSecretValue`/`GetObject`（数据事件未开时）几乎零噪声；任何 IAM 写都是高置信度告警。
2. **不 `CreateAccessKey` / `CreateUser` / `CreateLoginProfile`**。这三个是 GuardDuty 的确定性触发器，一旦出现就从"可疑"变成"已确认"。
3. **不 `StopLogging`**。这是最典型的反检测动作，直接触发 `Stealth:IAMUser/CloudTrailLoggingDisabled`。
4. **复用已有角色链**，而不是新建角色/用户。走 `AssumeRole` 链时 CloudTrail 里只有 `AssumeRole` 一条，比"新建→挂策略→使用"干净一个数量级。
5. **控制枚举速率并加抖动**（`--rate 0.3~1`）。单位时间内大量 `AccessDenied` 会命中 `Discovery:IAMUser/AnomalousBehavior` 的启发式规则。
6. **User-Agent 要对齐环境**。`aws-cli/2.x` 出现在一个只跑 Java SDK 的账号里非常显眼；必要时用同版本 SDK 或设置 `--user-agent`。
7. **出口 IP 是强关联项**。同一 IP 既跑正常业务又跑枚举流量，CloudTrail 里会被直接串成一条链。用约定的跳板，并让蓝队知道这个 IP 属于测试。
8. **时间窗收敛**。把动作压缩在约定窗口内，避免"凌晨三点的 IAM 变更"这类时间异常信号。

## 八、报告里怎么写"痕迹"这一章

结构建议：

```
5. 检测覆盖评估
   5.1 被捕获的动作（表格：时间 / API / 日志源 / 触发规则 / 告警等级）
   5.2 未被捕获的动作及原因（数据事件未开启 / 未配 GuardDuty 规则 / 只在 VPC 层可见）
   5.3 检测盲区结论（例如：S3 数据面 0 覆盖，凭据读取全程无告警）
   5.4 改进建议（开启 S3/Lambda 数据事件、启用 GuardDuty 全部规则集、
        CloudTrail 投递到独立 log archive 账号 + Object Lock）
```

这一章比"我怎么提权"更有价值——它把一次提权变成一份可落地的检测改进清单。
