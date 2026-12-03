from django.db import migrations
from django.db.models import F

COPIES = [
    ('InventoryTransaction', 'created_at', 'transaction_date'),
]


def copy_existing_audit_values(apps, schema_editor):
    for model_name, target, source in COPIES:
        model = apps.get_model('inventory', model_name)
        if target.endswith('_by'):
            target, source = f'{target}_id', f'{source}_id'
        model.objects.filter(**{f'{target}__isnull': True}).update(**{target: F(source)})


class Migration(migrations.Migration):

    dependencies = [
        ('inventory', '0027_category_created_at_category_created_by_and_more'),
    ]

    operations = [
        migrations.RunPython(copy_existing_audit_values, migrations.RunPython.noop),
    ]
