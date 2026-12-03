from django.db import migrations
from django.db.models import F

COPIES = [
    ('IntegrationSync', 'updated_at', 'last_attempt_at'),
    ('IntegrationRequestLog', 'created_at', 'timestamp'),
]


def copy_existing_audit_values(apps, schema_editor):
    for model_name, target, source in COPIES:
        model = apps.get_model('integrations', model_name)
        if target.endswith('_by'):
            target, source = f'{target}_id', f'{source}_id'
        model.objects.filter(**{f'{target}__isnull': True}).update(**{target: F(source)})


class Migration(migrations.Migration):

    dependencies = [
        ('integrations', '0008_customaction_created_by_customaction_updated_at_and_more'),
    ]

    operations = [
        migrations.RunPython(copy_existing_audit_values, migrations.RunPython.noop),
    ]
