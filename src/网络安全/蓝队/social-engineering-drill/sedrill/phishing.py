"""phishing.py - 社工演练邮件/消息模板生成器

生成用于演练的模拟攻击邮件，以及配套的安全提示邮件（用于演练结束后的 debrief）。
所有模板含可替换占位符，部署前必须替换为目标组织授权的测试信息。
"""
from __future__ import annotations

from typing import Dict, Optional


def render(template: str, **kwargs) -> str:
    """用占位符渲染模板。占位符形如 {name}。"""
    for k, v in kwargs.items():
        template = template.replace("{" + k + "}", str(v))
    return template


# 模拟攻击邮件模板（红队演练用，发送前需替换占位符并确保授权）
PHISH_TEMPLATES: Dict[str, str] = {
    "credential": """主题：{subject}

{greeting}，

我们检测到您的 {system} 账户近期有异常登录，为保障账户安全，
请立即点击以下链接验证身份并重置密码：
{link}

此链接将在 24 小时内失效。若未及时处理，账户将被临时锁定。

{signature}
""",
    "invoice": """主题：{subject}

{greeting}，

附件为 {company} 本月应付账款发票（{invoice_no}），
请核对后尽快安排付款，逾期将影响后续合作。

{signature}
""",
    "urgent_ceo": """主题：{subject}

{greeting}，

我是 {ceo_name}，现在在外出差，有一笔紧急款项需要你立即处理，
金额 {amount}，收款账户稍后发你。此事保密，先不要声张，处理完回复我。

{signature}
""",
}


def build_phishing_email(template_key: str, **kwargs) -> str:
    """生成一封模拟攻击邮件。"""
    if template_key not in PHISH_TEMPLATES:
        raise KeyError(f"未知模板: {template_key}")
    return render(PHISH_TEMPLATES[template_key], **kwargs)


# debrief 安全提示邮件（演练结束后发给参与者的培训材料）
DEBRIEF_TEMPLATE = """主题：安全演练结果通知（非真实攻击）

{greeting}，

您近期收到的一封邮件/消息是公司授权开展的社会工程安全演练的一部分，
并非真实攻击，您的账户和数据是安全的，请放心。

{result_summary}

【本次演练目的】
{goal}

【识别要点回顾】
{red_flags_summary}

【正确做法】
{best_practices}

感谢您的参与。如有疑问，请联系信息安全部门。

{signature}
"""


def build_debrief_email(**kwargs) -> str:
    """生成演练结束后的 debrief 邮件。"""
    return render(DEBRIEF_TEMPLATE, **kwargs)
