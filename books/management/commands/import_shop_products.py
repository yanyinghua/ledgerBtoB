"""导入店铺商品管理 Excel，并关联商城分类/区域类目。"""
from collections import Counter

from django.core.management.base import BaseCommand
from django.db import transaction

from books.imports.category_import import load_rows
from books.imports.utils import excel_sid
from books.models import MallCategory, RegionCategory, ShopProduct


def _int_or_none(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


class Command(BaseCommand):
    help = '导入店铺商品管理 Excel'

    def add_arguments(self, parser):
        parser.add_argument('--file', required=True, help='店铺商品管理 xlsx')
        parser.add_argument('--dry-run', action='store_true', help='仅预览，不写库')

    @transaction.atomic
    def handle(self, *args, **options):
        dry = options['dry_run']
        cols, rows = load_rows(options['file'], ('商品Id', '所属店铺', '分类名'))
        idx = {name: i for i, name in enumerate(cols)}

        def val(row, key):
            i = idx.get(key)
            return row[i] if i is not None and i < len(row) and row[i] is not None else ''

        records = []
        seen = set()
        duplicates = 0
        for row in rows:
            goods_id = excel_sid(val(row, '商品Id'))
            sku_id = excel_sid(val(row, '规格Id'))
            if not goods_id:
                continue
            key = (goods_id, sku_id)
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
            status = str(val(row, '商品状态') or '').strip() or '正常'
            if status not in ('正常', '停采', '淘汰'):
                status = '正常'
            records.append({
                'goods_id': goods_id,
                'sku_id': sku_id,
                'sku': str(val(row, '编码') or '').strip(),
                'spec_code': str(val(row, '规格编码') or '').strip(),
                'barcode': excel_sid(val(row, '商品条码')),
                'shop_name': str(val(row, '所属店铺') or '').strip(),
                'category_path': str(val(row, '分类名') or '').strip(),
                'big_category': (str(val(row, '分类名') or '').strip().split('/')[0])[:200],
                'brand_id': excel_sid(val(row, '品牌Id')),
                'account_brand_id': excel_sid(val(row, '核算品牌Id')),
                'product_name': str(val(row, '商品') or '').strip()[:255],
                'subtitle': str(val(row, '商品副标题') or '').strip()[:255],
                'spec': str(val(row, '规格') or '').strip()[:255],
                'attribute': str(val(row, '属性') or '').strip()[:255],
                'image_urls': str(val(row, '主图与详情图') or '').strip(),
                'shelf_days': _int_or_none(val(row, '保质天数')),
                'region_id': excel_sid(val(row, '区域Id')),
                'responsible': str(val(row, '责任人') or '').strip(),
                'creator_id': excel_sid(val(row, '创建人Id')),
                'source_time': str(val(row, '时间') or '').strip(),
                'status': status,
                'is_active': status == '正常',
            })

        goods_counts = Counter(r['goods_id'] for r in records)
        for r in records:
            if goods_counts[r['goods_id']] == 1:
                r['match_key'] = r['goods_id']
            else:
                r['match_key'] = f"{r['goods_id']}|{r['sku_id'] or r['sku'] or r['goods_id']}"

        if dry:
            existing = set(ShopProduct.objects.values_list('goods_id', 'sku_id'))
            created = sum(1 for r in records if (r['goods_id'], r['sku_id']) not in existing)
            self.stdout.write(self.style.SUCCESS(
                f'店铺商品导入预览：将新增 {created}，更新 {len(records) - created}，'
                f'重复跳过 {duplicates}（dry-run，未写库）'))
            return

        mall_map = {}
        for name, root in MallCategory.objects.filter(level=3).values_list('name', 'root_name'):
            mall_map.setdefault(name, []).append(root)
        region_map = {}
        for name in RegionCategory.objects.filter(level=3).values_list('name', flat=True):
            region_map.setdefault(name, []).append(name)

        created = updated = 0
        for r in records:
            obj, was_created = ShopProduct.objects.get_or_create(
                goods_id=r['goods_id'], sku_id=r['sku_id'], defaults=r)
            if was_created:
                created += 1
            else:
                changed = []
                for key, value in r.items():
                    if getattr(obj, key) != value:
                        setattr(obj, key, value)
                        changed.append(key)
                if changed:
                    obj.save(update_fields=changed)
                    updated += 1
            leaf = r['category_path'].rsplit('/', 1)[-1].strip() if r['category_path'] else ''
            roots = mall_map.get(leaf) or []
            if len(roots) == 1:
                obj.mall_category = MallCategory.objects.filter(level=3, name=leaf).first()
                obj.save(update_fields=['mall_category'])
            if leaf and leaf in region_map:
                obj.region_category = RegionCategory.objects.filter(level=3, name=leaf).first()
                obj.save(update_fields=['region_category'])

        self.stdout.write(self.style.SUCCESS(
            f'店铺商品导入：新增 {created}，更新 {updated}，重复跳过 {duplicates}'))
