"""回款来源/渠道账户的统一分类与建档。

收款账户档案用 account_name 承载展示名（招行/建行/富掌柜/拉卡拉/微信/支付宝/现金），
channel 仍表示支付载体（银行/微信/支付宝/拉卡拉/现金/其他），两者语义不混用。
"""
import unicodedata

from books.models import ReceivingAccount

# (展示名, channel, channel_type)
ACCOUNT_SPECS = (
    ('招行', '银行', '线下'),
    ('建行', '银行', '线下'),
    ('富掌柜', '其他', '线上'),
    ('拉卡拉', '拉卡拉', '线上'),
    ('微信', '微信', '线上'),
    ('支付宝', '支付宝', '线上'),
    ('现金', '现金', '线下'),
)

_PREFIX_RULES = (
    ('招行', '招行'), ('招商', '招行'),
    ('建行', '建行'), ('建设银行', '建行'),
    ('富掌柜', '富掌柜'), ('富友', '富掌柜'),
    ('拉卡拉', '拉卡拉'), ('线上', '拉卡拉'),
)

_PAY_METHOD_RULES = (
    ('微信', '微信'), ('支付宝', '支付宝'), ('现金', '现金'),
)


def _norm(value):
    s = unicodedata.normalize('NFKC', str(value or '')).strip()
    if s.startswith("'"):
        s = s[1:].strip()
    return s


def prefix_from_external_ref(ref):
    """从 external_ref 取来源前缀（文件名前缀，兼容全角冒号）。"""
    s = _norm(ref)
    for sep in (':', '：'):
        if sep in s:
            return s.split(sep, 1)[0].strip()
    return ''


def classify_receipt(ref_prefix='', pay_method='', payer_account=''):
    """按来源前缀 → 收款方式 → 付款账号顺序分类，返回账户展示名或 None。"""
    prefix = _norm(ref_prefix)
    for token, name in _PREFIX_RULES:
        if token in prefix:
            return name
    method = _norm(pay_method)
    for token, name in _PAY_METHOD_RULES:
        if token in method:
            return name
    account = _norm(payer_account)
    if account.startswith('o') and len(account) > 10:
        return '微信'
    if account.startswith('2088'):
        return '支付宝'
    return None


def ensure_receiving_accounts():
    """按 ACCOUNT_SPECS 建档（幂等，不覆盖已有档案），返回 {展示名: 账户}。"""
    result = {}
    for name, channel, channel_type in ACCOUNT_SPECS:
        account, _ = ReceivingAccount.objects.get_or_create(
            account_name=name,
            defaults={'channel': channel, 'channel_type': channel_type})
        result[name] = account
    return result
