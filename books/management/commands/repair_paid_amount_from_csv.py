"""按原始 CSV 重新计算已导入订单的实收金额（Order.paid_amount）。

用于修复旧映射正则不识别千分位逗号导致的「实收￥10,891.71 → 10.00」问题。
按订单号匹配已存在订单，仅更新金额不同的记录，幂等；支持 --dry-run。

用法：
  python3 manage.py repair_paid_amount_from_csv --file 订单中心汇总10-11.csv --dry-run
  python3 manage.py repair_paid_amount_from_csv --file 订单中心汇总07-09.csv --file 订单中心汇总10-11.csv
"""
import csv

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from books.imports.engine import extract_fields, load_active_mappings
from books.imports.lakala import _clean_order_no
from books.imports.utils import to_decimal
from books.models import Order


class Command(BaseCommand):
    help = '按原始 CSV 修正已导入订单的实收金额'

    def add_arguments(self, parser):
        parser.add_argument('--file', action='append', required=True, help='原始 CSV（可多次传入）')
        parser.add_argument('--dry-run', action='store_true', help='仅预览，不写库')

    @transaction.atomic
    def handle(self, *args, **options):
        mappings = load_active_mappings('lakala_order')
        dry = options['dry_run']
        seen = updated = skipped = 0
        for path in options['file']:
            try:
                fh = open(path, encoding='utf-8-sig', newline='')
            except OSError as exc:
                raise CommandError(f'无法打开文件 {path}：{exc}')
            with fh:
                for row in csv.DictReader(fh):
                    fields = extract_fields(row, mappings)
                    order_no = _clean_order_no(fields.get('order_no'))
                    if not order_no:
                        skipped += 1
                        continue
                    paid = to_decimal(fields.get('paid_amount'))
                    order = Order.objects.filter(external_order_no=order_no).first()
                    if not order:
                        skipped += 1
                        continue
                    seen += 1
                    if order.paid_amount == paid:
                        continue
                    old = order.paid_amount
                    updated += 1
                    if dry:
                        continue
                    order.paid_amount = paid
                    order.save(update_fields=['paid_amount', 'updated_at'])
                    # 由订单内收款列生成的收付款子行同步修正，保持往来口径一致
                    for payment in order.payments.all():
                        if payment.amount == old:
                            payment.amount = paid
                            payment.save(update_fields=['amount'])
        self.stdout.write(self.style.SUCCESS(
            f'实收金额修正：命中 {seen}，更新 {updated}，未匹配/无单号 {skipped}'
            + ('（dry-run，未写库）' if dry else '')))
