"""商城分类 / 区域类目 Excel 导入的共用逻辑。

两遍导入：先 upsert 记录并保留 parent_id_raw，再构建父子关系与物化 path/一级大类。
19 位雪花 ID 全程按字符串处理。
"""
import openpyxl
from django.core.management.base import CommandError

from books.imports.utils import excel_sid


def load_rows(path, required):
    """扫描表头，返回 (表头列表, 数据行列表)。"""
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise CommandError(f'无法打开文件：{exc}')
    for sn in wb.sheetnames:
        rows = list(wb[sn].iter_rows(values_only=True))
        for idx, row in enumerate(rows[:12]):
            cols = [str(c).strip() if c is not None else '' for c in row]
            if all(key in cols for key in required):
                return cols, rows[idx + 1:]
    raise CommandError(f'未找到含 {required} 表头的 sheet：{path}')


def import_categories(model, path, scope_field, dry_run=False):
    """返回 (created, updated, skipped, dangling)。"""
    cols, rows = load_rows(path, ('id', '类目名', '父类目Id', '层级'))
    idx = {name: i for i, name in enumerate(cols)}

    def val(row, key):
        i = idx.get(key)
        return row[i] if i is not None and i < len(row) and row[i] is not None else ''

    data = []
    seen_ids = set()
    skipped = 0
    for row in rows:
        cid = excel_sid(val(row, 'id'))
        if not cid or cid in seen_ids:
            skipped += 1
            continue
        seen_ids.add(cid)
        try:
            level = int(val(row, '层级') or 1)
        except (TypeError, ValueError):
            level = 1
        app_visible = str(val(row, 'APP可见') or '').strip()
        data.append({
            'category_id': cid,
            'parent_id_raw': excel_sid(val(row, '父类目Id')),
            'level': level,
            'name': str(val(row, '类目名') or '').strip(),
            'code': str(val(row, '编码') or '').strip(),
            'sort_order': int(float(val(row, '显示顺序') or 0)),
            'app_visible': app_visible not in ('否', '0', 'false', 'False'),
            'image': str(val(row, '图片') or '').strip(),
            'remark': str(val(row, '备注') or '').strip(),
            scope_field: str(val(row, '商城分类' if scope_field == 'shop' else '区域') or '').strip(),
        })

    # 内存建图，物化路径与一级大类（带环检测）
    by_id = {d['category_id']: d for d in data}
    dangling = 0
    for d in data:
        pid = d['parent_id_raw']
        if pid and pid not in by_id:
            dangling += 1
        chain = []
        seen = set()
        cur = d
        while cur and cur['category_id'] not in seen:
            seen.add(cur['category_id'])
            chain.append(cur['category_id'])
            parent_id = cur['parent_id_raw']
            cur = by_id.get(parent_id) if parent_id else None
        chain.reverse()
        d['path'] = '/' + '/'.join(chain) + '/'
        root = by_id.get(chain[0]) if chain else None
        d['root_name'] = root['name'] if root and root['level'] == 1 else (d['name'] if d['level'] == 1 else '')

    if dry_run:
        existing = set(model.objects.filter(
            category_id__in=[d['category_id'] for d in data]
        ).values_list('category_id', flat=True))
        created = sum(1 for d in data if d['category_id'] not in existing)
        return created, len(data) - created, skipped, dangling

    created = updated = 0
    objs = {}
    for d in data:
        fields = {k: v for k, v in d.items() if k not in ('parent_id_raw',)}
        obj, was_created = model.objects.get_or_create(category_id=d['category_id'], defaults=fields)
        if was_created:
            created += 1
        else:
            changed = []
            for key, value in fields.items():
                if getattr(obj, key) != value:
                    setattr(obj, key, value)
                    changed.append(key)
            if changed:
                obj.save(update_fields=changed)
                updated += 1
        objs[d['category_id']] = obj

    # 第二遍：父子 FK + path/root_name
    for d in data:
        obj = objs[d['category_id']]
        parent = objs.get(d['parent_id_raw']) if d['parent_id_raw'] else None
        changed = []
        if obj.parent_id != (parent.pk if parent else None):
            obj.parent = parent
            changed.append('parent')
        if obj.path != d['path']:
            obj.path = d['path']
            changed.append('path')
        if obj.root_name != d['root_name']:
            obj.root_name = d['root_name']
            changed.append('root_name')
        if changed:
            obj.save(update_fields=changed)
    return created, updated, skipped, dangling
