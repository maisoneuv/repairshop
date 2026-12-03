from django.db import migrations
from django.db.models import F

COPIES = [
    ('User', 'created_at', 'date_joined'),
    ('APIKey', 'created_at', 'created_on'),
    ('APIKey', 'updated_at', 'modified_on'),
    ('PicklistValue', 'created_at', 'created_date'),
    ('Setting', 'created_at', 'created_on'),
    ('Setting', 'updated_at', 'modified_on'),
    ('Note', 'created_by', 'author'),
    ('EmailMessage', 'created_by', 'author'),
    ('Photo', 'created_by', 'uploaded_by'),
]


def copy_existing_audit_values(apps, schema_editor):
    for model_name, target, source in COPIES:
        model = apps.get_model('core', model_name)
        if target.endswith('_by'):
            target, source = f'{target}_id', f'{source}_id'
        model.objects.filter(**{f'{target}__isnull': True}).update(**{target: F(source)})


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0036_address_created_at_address_created_by_and_more'),
    ]

    operations = [
        migrations.RunPython(copy_existing_audit_values, migrations.RunPython.noop),
    ]
