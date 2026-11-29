"""从订单/回款/对账单中的历史店铺名初始化「店铺基础数据」。

按店铺名 upsert ShopBusinessRegistry；仅填补空白字段（客户主体/业务员/区域），
不覆盖人工维护的内容。可重复执行，支持 --dry-run。

用法：
  python3 manage.py seed_shop_registry --dry-run
  python3 manage.py seed_shop_registry --username admin
"""
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from books.models import Order, PaymentReceipt, ShopStatement, ShopBusinessRegistry, log_operation


class Command(BaseCommand):
    help = '从订单/回款/对账单回填店铺基础数据'

    def add_arguments(self, parser):
        parser.add_argument('--username', default='', help='记为创建/更新人的用户名（默认首个超管）')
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

        meta = {}

        def collect(name, **values):
            name = str(name or '').strip()
            if not name or len(name) > 200 or name in ('（未填店铺）', '未填店铺', '-'):
                return
            info = meta.setdefault(name, {'entity_id': None, 'salesperson_id': None, 'region': ''})
            for key, value in values.items():
                if value and not info[key]:
                    info[key] = value

        # 订单按日期倒序，取每个店铺最近一单的主体/业务员/区域
        for o in Order.objects.exclude(shop_name='').order_by('-order_date', '-id').values(
                'shop_name', 'customer_entity_id', 'salesperson_id', 'region').iterator():
            collect(o['shop_name'], entity_id=o['customer_entity_id'],
                    salesperson_id=o['salesperson_id'], region=o['region'])
        for r in PaymentReceipt.objects.exclude(shop_name='').values('shop_name', 'entity_id').iterator():
            collect(r['shop_name'], entity_id=r['entity_id'])
        for st in ShopStatement.objects.exclude(shop_name='').values('shop_name', 'entity_id').iterator():
            collect(st['shop_name'], entity_id=st['entity_id'])

        existing = {r.shop_name: r for r in ShopBusinessRegistry.objects.filter(
            shop_name__in=meta.keys())}
        dry = options['dry_run']
        created = updated = 0
        for name, info in meta.items():
            obj = existing.get(name)
            if obj is None:
                created += 1
                if not dry:
                    ShopBusinessRegistry.objects.create(
                        shop_name=name, source='历史回填', created_by=user, updated_by=user,
                        entity_id=info['entity_id'], salesperson_id=info['salesperson_id'],
                        region=info['region'] or '')
                continue
            changed = []
            for field, value in (('entity_id', info['entity_id']),
                                 ('salesperson_id', info['salesperson_id']),
                                 ('region', info['region'])):
                if value and not getattr(obj, field):
                    setattr(obj, field, value)
                    changed.append(field)
            if not obj.source:
                obj.source = '历史回填'
                changed.append('source')
            if changed:
                updated += 1
                if not dry:
                    obj.updated_by = user
                    obj.save(update_fields=changed + ['updated_by', 'updated_at'])

        if not dry and (created or updated):
            log_operation(user, '回填店铺基础数据', target_type='ShopBusinessRegistry',
                          target_id='', detail=f'新增 {created}，补全 {updated}', request=None)
        self.stdout.write(self.style.SUCCESS(
            f'店铺基础数据回填：新增 {created}，补全 {updated}' + ('（dry-run，未写库）' if dry else '')))
