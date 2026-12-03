from django.db import migrations
from django.db.models import F

COPIES = [
    ('FormDocument', 'created_at', 'generated_at'),
    ('FormDocument', 'created_by', 'generated_by'),
]


def copy_existing_audit_values(apps, schema_editor):
    for model_name, target, source in COPIES:
        model = apps.get_model('documents', model_name)
        if target.endswith('_by'):
            target, source = f'{target}_id', f'{source}_id'
        model.objects.filter(**{f'{target}__isnull': True}).update(**{target: F(source)})


class Migration(migrations.Migration):

    dependencies = [
        ('documents', '0003_formdocument_created_at_formdocument_created_by_and_more'),
    ]

    operations = [
        migrations.RunPython(copy_existing_audit_values, migrations.RunPython.noop),
    ]
