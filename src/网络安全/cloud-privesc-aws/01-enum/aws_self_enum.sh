#!/usr/bin/env bash
# AWS 低权限凭据 —— 权限面盲侧枚举
# 用途：在没有 iam:Get*/List* 权限时，通过 API 报错形态判定"有无权限"
# 输出：evidence/self-enum-<timestamp>.tsv  列 = 服务 API 判定 判定依据
#
# 用法:
#   ./aws_self_enum.sh                        # 用默认 profile
#   ./aws_self_enum.sh --profile svc-backup
#   ./aws_self_enum.sh --profile svc --rate 0.5   # 每次调用间隔 0.5s
#
# 判定规则:
#   ALLOWED  - 调用成功，或无权限之外的业务错误(NoSuchEntity/ValidationError 等)
#   DENIED   - 返回 AccessDenied / UnauthorizedOperation / not authorized
#   UNKNOWN  - 网络错误 / 区域不支持 / 其他

set -uo pipefail

PROFILE="${AWS_PROFILE:-default}"
RATE=0.3
REGION="${AWS_REGION:-us-east-1}"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/evidence"
OUT="$OUT_DIR/self-enum-$STAMP.tsv"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile) PROFILE="$2"; shift 2 ;;
    --rate)    RATE="$2";    shift 2 ;;
    --region)  REGION="$2";  shift 2 ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 1 ;;
  esac
done

mkdir -p "$OUT_DIR"
command -v aws >/dev/null || { echo "需要 awscli v2" >&2; exit 1; }

AWS=(aws --profile "$PROFILE" --region "$REGION" --cli-connect-timeout 10 --cli-read-timeout 20)

# 探针表：服务|动作说明|实际命令(用占位符 $ACCT $U)
# 命令故意使用探测型参数，让"有权限"时返回 NoSuchEntity/ValidationError 而非成功
PROBES=(
  # ---------- STS / 身份 ----------
  "sts:GetCallerIdentity|获取当前身份|sts get-caller-identity"
  "sts:AssumeRole|角色假设能力(需真实角色名)|sts assume-role --role-arn arn:aws:iam::$ACCT:role/__probe__ --role-session-name p"
  "sts:GetSessionToken|签发会话令牌|sts get-session-token --duration-seconds 900"

  # ---------- IAM 读 ----------
  "iam:GetUser|读用户|iam get-user"
  "iam:ListUsers|枚举用户|iam list-users --max-items 1"
  "iam:ListRoles|枚举角色|iam list-roles --max-items 1"
  "iam:ListPolicies|枚举策略|iam list-policies --scope Local --max-items 1"
  "iam:ListGroups|枚举组|iam list-groups --max-items 1"
  "iam:GetAccountAuthorizationDetails|全量授权导出|iam get-account-authorization-details --max-items 5"
  "iam:GetAccountSummary|账号摘要|iam get-account-summary"
  "iam:ListAccessKeys|枚举 AK|iam list-access-keys --user-name $U"
  "iam:GetLoginProfile|读控制台登录|iam get-login-profile --user-name $U"
  "iam:ListMFADevices|读 MFA|iam list-mfa-devices --user-name $U"
  "iam:SimulatePrincipalPolicy|权限模拟|iam simulate-principal-policy --policy-source-arn arn:aws:iam::$ACCT:user/$U --action-names s3:ListAllMyBuckets"

  # ---------- IAM 写（提权核心）----------
  "iam:CreatePolicyVersion|新建策略版本|iam create-policy-version --policy-arn arn:aws:iam::$ACCT:policy/__probe__ --policy-document file:///dev/null --set-as-default"
  "iam:SetDefaultPolicyVersion|切换默认版本|iam set-default-policy-version --policy-arn arn:aws:iam::$ACCT:policy/__probe__ --version-id v9"
  "iam:AttachUserPolicy|给用户挂策略|iam attach-user-policy --user-name $U --policy-arn arn:aws:iam::aws:policy/__probe__"
  "iam:AttachRolePolicy|给角色挂策略|iam attach-role-policy --role-name __probe__ --policy-arn arn:aws:iam::aws:policy/__probe__"
  "iam:AttachGroupPolicy|给组挂策略|iam attach-group-policy --group-name __probe__ --policy-arn arn:aws:iam::aws:policy/__probe__"
  "iam:PutUserPolicy|写用户内联策略|iam put-user-policy --user-name $U --policy-name __probe__ --policy-document file:///dev/null"
  "iam:PutRolePolicy|写角色内联策略|iam put-role-policy --role-name __probe__ --policy-name __probe__ --policy-document file:///dev/null"
  "iam:PutGroupPolicy|写组内联策略|iam put-group-policy --group-name __probe__ --policy-name __probe__ --policy-document file:///dev/null"
  "iam:CreateAccessKey|签发 AK|iam create-access-key --user-name __probe__"
  "iam:CreateLoginProfile|建控制台密码|iam create-login-profile --user-name __probe__ --password 'Pr0be!Passw0rd#2026'"
  "iam:UpdateLoginProfile|改控制台密码|iam update-login-profile --user-name __probe__ --password 'Pr0be!Passw0rd#2026'"
  "iam:AddUserToGroup|加组|iam add-user-to-group --user-name $U --group-name __probe__"
  "iam:UpdateAssumeRolePolicy|改信任策略|iam update-assume-role-policy --role-name __probe__ --policy-document file:///dev/null"
  "iam:PassRole|传递角色|iam pass-role-placeholder"   # 见下方特殊处理
  "iam:CreateRole|建角色|iam create-role --role-name __probe__ --assume-role-policy-document file:///dev/null"
  "iam:CreatePolicy|建策略|iam create-policy --policy-name __probe__ --policy-document file:///dev/null"

  # ---------- 计算/服务提权载体 ----------
  "lambda:ListFunctions|枚举函数|lambda list-functions --max-items 1"
  "lambda:GetFunction|读函数代码位置|lambda get-function --function-name __probe__"
  "lambda:CreateFunction|建函数(PassRole载体)|lambda create-function --function-name __probe__ --runtime python3.12 --role arn:aws:iam::$ACCT:role/__probe__ --handler index.handler --zip-file fileb:///dev/null"
  "lambda:UpdateFunctionCode|改函数代码|lambda update-function-code --function-name __probe__ --zip-file fileb:///dev/null"
  "lambda:InvokeFunction|调用函数|lambda invoke --function-name __probe__ /dev/null"
  "lambda:AddPermission|给函数加资源策略|lambda add-permission --function-name __probe__ --statement-id p --action lambda:InvokeFunction --principal events.amazonaws.com"

  "ec2:DescribeInstances|枚举实例|ec2 describe-instances --max-items 1"
  "ec2:RunInstances|起实例(instance profile 载体)|ec2 run-instances --image-id ami-__probe__ --instance-type t3.nano --count 1"
  "ec2:DescribeInstanceAttribute|读 userData|ec2 describe-instance-attribute --instance-id i-__probe__ --attribute userData"
  "ec2:GetPasswordData|读 Windows 密码|ec2 get-password-data --instance-id i-__probe__"
  "ec2:CreateSnapshot|打快照(离线读盘)|ec2 create-snapshot --volume-id vol-__probe__"
  "ec2:ModifySnapshotAttribute|共享快照|ec2 modify-snapshot-attribute --snapshot-id snap-__probe__ --attribute createVolumePermission --operation-type add --user-ids 111122223333"
  "ec2:CreateVolume|由快照建盘|ec2 create-volume --snapshot-id snap-__probe__ --availability-zone $REGIONa"

  "ssm:SendCommand|远程执行|ssm send-command --document-name AWS-RunShellScript --instance-ids i-__probe__ --parameters commands=id"
  "ssm:GetParameter|读参数|ssm get-parameter --name /__probe__ --with-decryption"
  "ssm:GetParametersByPath|批量读参数|ssm get-parameters-by-path --path / --recursive --with-decryption --max-items 1"
  "ssm:CreateAssociation|计划任务持久化|ssm create-association --name AWS-RunShellScript --instance-id i-__probe__ --parameters commands=id"

  "secretsmanager:ListSecrets|枚举秘密|secretsmanager list-secrets --max-items 1"
  "secretsmanager:GetSecretValue|读秘密值|secretsmanager get-secret-value --secret-id __probe__"
  "secretsmanager:GetResourcePolicy|读秘密资源策略|secretsmanager get-resource-policy --secret-id __probe__"

  "kms:ListKeys|枚举密钥|kms list-keys --max-items 1"
  "kms:GetKeyPolicy|读密钥策略|kms get-key-policy --key-id __probe__ --policy-name default"
  "kms:PutKeyPolicy|改密钥策略|kms put-key-policy --key-id __probe__ --policy-name default --policy file:///dev/null"
  "kms:Decrypt|解密|kms decrypt --ciphertext-blob fileb:///dev/null"

  "s3:ListAllMyBuckets|枚举桶|s3api list-buckets"
  "s3:GetBucketPolicy|读桶策略|s3api get-bucket-policy --bucket __probe-bucket__"
  "s3:PutBucketPolicy|改桶策略|s3api put-bucket-policy --bucket __probe-bucket__ --policy file:///dev/null"
  "s3:GetObject|读对象|s3api get-object --bucket __probe-bucket__ --key __probe__ /dev/null"

  "cloudformation:CreateStack|以角色建栈|cloudformation create-stack --stack-name __probe__ --template-body file:///dev/null --role-arn arn:aws:iam::$ACCT:role/__probe__"
  "glue:CreateDevEndpoint|Glue 提权|glue create-dev-endpoint --endpoint-name __probe__ --role-arn arn:aws:iam::$ACCT:role/__probe__"
  "datapipeline:CreatePipeline|DataPipeline 提权|datapipeline create-pipeline --name __probe__ --unique-id p"
  "codebuild:StartBuild|CodeBuild 提权|codebuild start-build --project-name __probe__"
  "sagemaker:CreateNotebookInstance|SageMaker 提权|sagemaker create-notebook-instance --notebook-instance-name __probe__ --instance-type ml.t3.medium --role-arn arn:aws:iam::$ACCT:role/__probe__"
  "ecs:RegisterTaskDefinition|ECS 提权|ecs register-task-definition --family __probe__ --container-definitions '[]'"
  "events:PutRule|事件规则持久化|events put-rule --name __probe__ --schedule-expression 'rate(1 day)'"
  "organizations:ListAccounts|枚举组织账号|organizations list-accounts --max-items 1"
)

# PassRole 需要具体资源 ARN，单独判定
pass_role_probe() {
  "${AWS[@]}" iam simulate-principal-policy \
    --policy-source-arn "arn:aws:iam::$ACCT:user/$U" \
    --action-names iam:PassRole \
    --resource-arns "arn:aws:iam::$ACCT:role/__probe__" \
    --query 'EvaluationResults[0].EvalDecision' --output text 2>/dev/null
}

classify() {
  # $1 = stderr+stdout 合并文本 ; 返回判定
  local txt="$1"
  if grep -qiE 'AccessDenied|UnauthorizedOperation|not authorized|Access Denied|explicit deny' <<<"$txt"; then
    echo "DENIED"
  elif grep -qiE 'NoSuchEntity|ValidationError|InvalidParameter|InvalidClientTokenId|ResourceNotFound|Throttl|already exists|InvalidAction|does not exist|cannot be found|InvalidInput|MissingParameter|MalformedPolicy|InvalidRequest|Required parameter' <<<"$txt"; then
    echo "ALLOWED"
  elif [[ -z "$txt" ]]; then
    echo "ALLOWED"
  else
    echo "UNKNOWN"
  fi
}

printf "service:action\tdecision\tevidence\n" > "$OUT"

ACCT=$("${AWS[@]}" sts get-caller-identity --query Account --output text 2>/dev/null)
U=$("${AWS[@]}" sts get-caller-identity --query Arn --output text 2>/dev/null | sed -E 's|.*:user/||; s|.*:assumed-role/([^/]+)/.*|\1|')

if [[ -z "$ACCT" || "$ACCT" == "None" ]]; then
  echo "[-] 凭据不可用，先跑: aws sts get-caller-identity --profile $PROFILE" >&2
  exit 1
fi

echo "[*] profile=$PROFILE account=$ACCT identity=$U region=$REGION"
echo "[*] 输出: $OUT"
echo

TOTAL=${#PROBES[@]}
i=0
ALLOWED_N=0

for row in "${PROBES[@]}"; do
  i=$((i+1))
  IFS='|' read -r name desc cmd <<< "$row"

  if [[ "$name" == "iam:PassRole" ]]; then
    res=$(pass_role_probe)
    case "$res" in
      allowed) d="ALLOWED"; ev="simulate=allowed" ;;
      implicitDeny|explicitDeny) d="DENIED"; ev="simulate=$res" ;;
      *) d="UNKNOWN"; ev="simulate=${res:-err}" ;;
    esac
  else
    # 占位符替换
    cmd="${cmd//\$ACCT/$ACCT}"
    cmd="${cmd//\$U/$U}"
    cmd="${cmd//\$REGION/$REGION}"
    # shellcheck disable=SC2086
    out=$("${AWS[@]}" $cmd 2>&1 </dev/null)
    d=$(classify "$out")
    ev=$(tr '\n' ' ' <<< "$out" | cut -c1-160)
  fi

  [[ "$d" == "ALLOWED" ]] && ALLOWED_N=$((ALLOWED_N+1))
  printf "%s\t%s\t%s\n" "$name" "$d" "$ev" >> "$OUT"

  # 进度 + 即时反馈（ALLOWED 高亮）
  if [[ "$d" == "ALLOWED" ]]; then
    printf "[%3d/%3d] \033[1;31mALLOWED\033[0m %-38s %s\n" "$i" "$TOTAL" "$name" "$desc"
  else
    printf "[%3d/%3d] %-7s %-38s\n" "$i" "$TOTAL" "$d" "$name"
  fi

  sleep "$RATE"
done

echo
echo "[+] 完成：$ALLOWED_N / $TOTAL 个动作可用，明细 $OUT"

# 生成只含 ALLOWED 的精简清单，直接喂给提权路径表
awk -F'\t' 'NR>1 && $2=="ALLOWED" {print $1}' "$OUT" > "$OUT_DIR/allowed-$STAMP.txt"
echo "[+] 可用动作清单: $OUT_DIR/allowed-$STAMP.txt"

echo
echo "===== 提权路径初判 ====="
check() { grep -qx "$1" "$OUT_DIR/allowed-$STAMP.txt" && echo "  [!] $2"; }
check "iam:CreatePolicyVersion"   "CreatePolicyVersion → 直接给任意策略追加 *:* 后 SetAsDefault，一步到 admin"
check "iam:SetDefaultPolicyVersion" "SetDefaultPolicyVersion → 若历史版本里有宽松策略，切过去即提权"
check "iam:AttachUserPolicy"      "AttachUserPolicy → 给自己挂 AdministratorAccess"
check "iam:AttachRolePolicy"      "AttachRolePolicy → 给可假设的角色挂 AdministratorAccess"
check "iam:PutUserPolicy"         "PutUserPolicy → 给自己写内联 *:* "
check "iam:PutRolePolicy"         "PutRolePolicy → 给高权角色写内联 *:*"
check "iam:CreateAccessKey"       "CreateAccessKey → 给其他用户签发 AK"
check "iam:CreateLoginProfile"    "CreateLoginProfile → 给无密码用户建控制台密码"
check "iam:UpdateLoginProfile"    "UpdateLoginProfile → 重置他人控制台密码"
check "iam:AddUserToGroup"        "AddUserToGroup → 加进管理员组"
check "iam:UpdateAssumeRolePolicy" "UpdateAssumeRolePolicy → 改高权角色信任策略信任自己"
check "iam:PassRole"              "PassRole → 配合 lambda/ec2/glue 载体继承高权角色"
check "lambda:CreateFunction"     "CreateFunction → 需配合 PassRole"
check "lambda:UpdateFunctionCode" "UpdateFunctionCode → 改已有高权函数代码"
check "ec2:RunInstances"          "RunInstances → 需配合 PassRole(instance profile)"
check "ssm:SendCommand"           "SendCommand → 在已挂高权 profile 的实例上执行"
check "cloudformation:CreateStack" "CreateStack → 以高权角色建栈执行任意资源"
check "glue:CreateDevEndpoint"    "CreateDevEndpoint → SSH 进 Glue 开发端点拿角色凭据"
check "secretsmanager:GetSecretValue" "GetSecretValue → 直接读高权凭据"
check "ssm:GetParametersByPath"   "GetParametersByPath → 批量读参数里的凭据"
check "s3:GetObject"              "GetObject → 翻 tfstate/.env/kubeconfig"
check "iam:GetAccountAuthorizationDetails" "GetAccountAuthorizationDetails → 一次导出全账号授权，离线做图分析"
echo
echo "[*] 下一步: python 01-enum/role_chain.py --profile $PROFILE"
