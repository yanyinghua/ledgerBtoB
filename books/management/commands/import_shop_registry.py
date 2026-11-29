"""导入「店铺基础数据」：店铺名 / 工商登记名称 / 统一社会信用代码及常用字段。

表头需含「店铺」，其余列可缺省：工商登记名称、统一社会信用代码、平台/渠道、
业务员、区域、联系人、启用、备注。按 credit_code 或 shop_name upsert，幂等；
新字段仅在导入值非空时覆盖，支持 --dry-run。

用法：
  python3 manage.py import_shop_registry --file 店铺基础数据.xlsx --dry-run
  python3 manage.py import_shop_registry --file 店铺基础数据.xlsx
"""
import openpyxl
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from books.models import ShopBusinessRegistry, CustomerAlias, SalespersonProfile
from books.imports.utils import normalize_account_name


def _parse_bool(value):
    s = str(value or '').strip().lower()
    if s in ('是', '1', 'true', '启用', 'y', 'yes'):
        return True
    if s in ('否', '0', 'false', '停用', 'n', 'no'):
        return False
    return None


class Command(BaseCommand):
    help = '导入店铺基础数据（店铺名/工商名/信用代码及常用字段）'

    def add_arguments(self, parser):
        parser.add_argument('--file', required=True, help='基础数据 xlsx 文件')
        parser.add_argument('--dry-run', action='store_true', help='仅预览，不写库')
        parser.add_argument('--sheet', default='', help='指定 sheet（默认自动找表头）')

    @transaction.atomic
    def handle(self, *args, **options):
        path = options['file']
        try:
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        except Exception as exc:
            raise CommandError(f'无法打开文件：{exc}')

        target = None
        for sn in ([options['sheet']] if options['sheet'] else wb.sheetnames):
            if sn not in wb.sheetnames:
                continue
            for idx, row in enumerate(wb[sn].iter_rows(values_only=True)):
                cols = [str(c).strip() if c is not None else '' for c in row]
                if '店铺' in cols:
                    target = (sn, idx, cols)
                    break
            if target:
                break
        if not target:
            raise CommandError('未找到含「店铺」表头的 sheet')

        def find_col(keywords):
            return next((i for i, c in enumerate(cols)
                         if any(k in c for k in keywords)), None)

        sn, hdr_row, cols = target
        i_shop = cols.index('店铺')
        indexes = {
            'registered_name': find_col(('工商',)),
            'credit_code': find_col(('信用', '代码')),
            'platform': find_col(('平台', '渠道')),
            'salesperson': find_col(('业务员',)),
            'region': find_col(('区域',)),
            'contact': find_col(('联系人',)),
            'is_active': find_col(('启用',)),
            'remark': find_col(('备注',)),
        }
        dry = options['dry_run']
        created = updated = skipped = 0
        warn_sp = set()

        for row in list(wb[sn].iter_rows(values_only=True))[hdr_row + 1:]:
            def val(key):
                i = indexes.get(key)
                return str(row[i]).strip() if i is not None and i < len(row) and row[i] is not None else ''
            shop = str(row[i_shop]).strip() if i_shop < len(row) and row[i_shop] is not None else ''
            if not shop:
                skipped += 1
                continue
            registered = val('registered_name')
            code = val('credit_code')
            if dry:
                exists = ShopBusinessRegistry.objects.filter(
                    shop_name=shop).exists() or (code and ShopBusinessRegistry.objects.filter(credit_code=code).exists())
                if exists:
                    updated += 1
                else:
                    created += 1
                sp_name = val('salesperson')
                if sp_name and not SalespersonProfile.objects.filter(name=sp_name).exists():
                    warn_sp.add(sp_name)
                continue

            # 优先信用代码命中，其次店铺名
            obj = ShopBusinessRegistry.objects.filter(credit_code=code).first() if code else None
            if not obj:
                obj = ShopBusinessRegistry.objects.filter(shop_name=shop).first()
            if not obj:
                obj = ShopBusinessRegistry(shop_name=shop)
                created += 1
            else:
                updated += 1
            obj.registered_name = registered
            if code:
                obj.credit_code = code
            if not obj.entity_id:
                norm = normalize_account_name(shop)
                alias = CustomerAlias.objects.filter(normalized_value=norm, entity__isnull=False).first()
                if alias:
                    obj.entity = alias.entity
            for key, field in (('platform', 'platform'), ('region', 'region'),
                               ('contact', 'contact'), ('remark', 'remark')):
                value = val(key)
                if value:
                    setattr(obj, field, value)
            sp_name = val('salesperson')
            if sp_name:
                sp = SalespersonProfile.objects.filter(name=sp_name).first()
                if sp:
                    obj.salesperson = sp
                else:
                    warn_sp.add(sp_name)
            active = _parse_bool(val('is_active'))
            if active is not None:
                obj.is_active = active
            obj.source = obj.source or '导入'
            obj.save()

        for name in sorted(warn_sp):
            self.stderr.write(self.style.WARNING(f'业务员未建档，已留空：{name}'))
        self.stdout.write(self.style.SUCCESS(
            f'店铺基础数据导入完成：新增 {created}，更新 {updated}，跳过 {skipped}'
            + ('（dry-run，未写库）' if dry else '')))
