"""按回款来源（文件名前缀/收款方式/付款账号）回填收款渠道账户。

不覆盖已手工关联的账户；幂等，支持 --dry-run。

用法：
  python3 manage.py backfill_receipt_channel_account --dry-run
  python3 manage.py backfill_receipt_channel_account --username admin
"""
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from books.models import PaymentReceipt, log_operation
from books.receipt_accounts import classify_receipt, ensure_receiving_accounts, prefix_from_external_ref


class Command(BaseCommand):
    help = '回填回款的收款渠道账户（招行/建行/富掌柜/拉卡拉/微信/支付宝/现金）'

    def add_arguments(self, parser):
        parser.add_argument('--username', default='', help='记为操作人的用户名（默认首个超管）')
        parser.add_argument('--dry-run', action='store_true', help='仅预览，不写库')

    @transaction.atomic
    def handle(self, *args, **options):
        user = None
        if options['username']:
            user = User.objects.filter(username=options['username']).first()
            if not user:
                raise CommandError(f'用户不存在：{options["username"]}')
        if not user:
            user = User.objects.filter(is_superuser=True).first()

        dry = options['dry_run']
        accounts_before = PaymentReceipt.objects.filter(receiving_account__isnull=False).count()
        accounts = ensure_receiving_accounts() if not dry else {}
        scanned = linked = unclassified = 0
        for r in PaymentReceipt.objects.filter(receiving_account__isnull=True):
            scanned += 1
            name = classify_receipt(prefix_from_external_ref(r.external_ref),
                                    r.pay_method, r.payer_account)
            if not name:
                unclassified += 1
                continue
            linked += 1
            if dry:
                continue
            r.receiving_account = accounts[name]
            r.save(update_fields=['receiving_account', 'updated_at'])

        linked_after = PaymentReceipt.objects.filter(receiving_account__isnull=False).count()
        if not dry and linked:
            from collections import Counter
            dist = dict(Counter(PaymentReceipt.objects.exclude(receiving_account=None)
                                .values_list('receiving_account__account_name', flat=True)))
            log_operation(user, '回填回款收款渠道账户', target_type='PaymentReceipt',
                          target_id='', detail=f'关联 {linked} 笔；分布 {dist}', request=None)
        self.stdout.write(self.style.SUCCESS(
            f'回款渠道账户回填：待处理 {scanned}，可关联 {linked}，未分类 {unclassified}，'
            f'原有已关联 {accounts_before} → 现有 {linked_after}'
            + ('（dry-run，未写库）' if dry else '')))
