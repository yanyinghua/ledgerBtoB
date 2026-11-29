"""修复「金额→实收金额」映射正则：兼容千分位逗号（实收￥10,891.71）。"""
from django.db import migrations

OLD_PATTERN = r'实收[￥¥]([\d.]+)'
NEW_PATTERN = r'实收[￥¥]([\d,.]+)'


def forwards(apps, schema_editor):
    MappingStep = apps.get_model('books', 'MappingStep')
    qs = MappingStep.objects.filter(op__key='regex_extract', params__pattern=OLD_PATTERN)
    for step in qs.iterator():
        params = dict(step.params or {})
        params['pattern'] = NEW_PATTERN
        step.params = params
        step.save(update_fields=['params'])


def backwards(apps, schema_editor):
    MappingStep = apps.get_model('books', 'MappingStep')
    qs = MappingStep.objects.filter(op__key='regex_extract', params__pattern=NEW_PATTERN)
    for step in qs.iterator():
        params = dict(step.params or {})
        params['pattern'] = OLD_PATTERN
        step.params = params
        step.save(update_fields=['params'])


class Migration(migrations.Migration):

    dependencies = [
        ('books', '0030_alter_shopbusinessregistry_options_and_more'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
