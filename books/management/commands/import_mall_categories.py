"""导入商城分类（层级+父类目Id 树，店铺=0 全局）。"""
from django.core.management.base import BaseCommand

from books.imports.category_import import import_categories
from books.models import MallCategory


class Command(BaseCommand):
    help = '导入商城分类管理 Excel'

    def add_arguments(self, parser):
        parser.add_argument('--file', required=True, help='商城分类 xlsx')
        parser.add_argument('--dry-run', action='store_true', help='仅预览，不写库')

    def handle(self, *args, **options):
        created, updated, skipped, dangling = import_categories(
            MallCategory, options['file'], 'shop', options['dry_run'])
        self.stdout.write(self.style.SUCCESS(
            f'商城分类导入：新增 {created}，更新 {updated}，跳过 {skipped}，悬空父类 {dangling}'
            + ('（dry-run，未写库）' if options['dry_run'] else '')))
