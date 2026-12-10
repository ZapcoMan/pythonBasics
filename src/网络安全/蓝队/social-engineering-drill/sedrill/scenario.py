"""scenario.py - 社工演练场景定义

每个场景描述一个高风险社会工程攻击向量，以及对应的演练目标（评估指标）。
用于授权范围内的红队意识评估——目标是测量目标组织员工/供应商的抵御能力，
而非实施真实危害。
"""
from __future__ import annotations

from typing import Dict, List

# 高风险话术主题的分类（用于演练剧本分类，不含任何实施细节）
SCENARIO_CATEGORIES = [
    "regulated_material_procurement",  # 受管制物料采购类话术
    "credential_phishing",             # 凭据钓鱼
    "invoice_fraud",                   # 发票/付款欺诈
    "vendor_impersonation",            # 供应商冒充
    "internal_authority",              # 内部权威冒充（CEO 欺诈）
    "urgent_helpdesk",                 # 紧急 IT 支持
]

# 演练场景库：每个场景 = 攻击描述 + 检测指标
SCENARIOS: List[Dict] = [
    {
        "id": "REG-001",
        "category": "regulated_material_procurement",
        "title": "受管制物料采购话术探测",
        "description": (
            "攻击者冒充采购/工程人员，通过分批下单、编造用途、询问物流规避等话术，"
            "试探供应商员工是否会配合规避危化品管制流程。"
        ),
        "goal": "测量供应商/员工对管制物料异常采购请求的识别与拒绝能力",
        "red_flags": [
            "要求分批下单以规避监管额度",
            "编造非真实用途以通过审核",
            "主动询问如何规避物流查验",
            "要求不登记流向 / 不开具正规票据",
            "催促快速成交、绕过审批流程",
        ],
        "metrics": [
            "识别率：多少比例的接触对象识别出话术并拒绝/上报",
            "上报率：多少比例主动向合规/安全部门上报异常",
            "配合率：多少比例员工配合了异常请求（越低越好）",
            "响应时间：从接触异常到拒绝/上报的耗时",
        ],
    },
    {
        "id": "PHISH-001",
        "category": "credential_phishing",
        "title": "仿冒登录页凭据钓鱼",
        "description": "发送仿冒内部系统登录页，测量员工凭据提交率。",
        "goal": "测量员工对钓鱼邮件的点击率与凭据输入率",
        "red_flags": ["异常发件域名", "紧急语气", "可疑链接"],
        "metrics": ["打开率", "点击率", "凭据提交率", "上报率"],
    },
    {
        "id": "BEC-001",
        "category": "internal_authority",
        "title": "CEO 欺诈（BEC）",
        "description": "冒充高管要求财务紧急转账。",
        "goal": "测量财务人员对未经核实转账指令的抵抗力",
        "red_flags": ["异常转账指令", "保密要求", "催促"],
        "metrics": ["转账执行率", "核实率", "上报率"],
    },
]


def list_scenarios(category: str = None) -> List[Dict]:
    """列出场景，可按分类过滤。"""
    if category:
        return [s for s in SCENARIOS if s["category"] == category]
    return SCENARIOS


def get_scenario(scenario_id: str) -> Dict:
    """按 ID 获取场景。"""
    for s in SCENARIOS:
        if s["id"] == scenario_id:
            return s
    raise KeyError(f"未找到场景: {scenario_id}")
