from django.db import migrations
from django.db.models import F

COPIES = [
    ('TaskType', 'created_at', 'created_date'),
    ('WorkItem', 'created_at', 'created_date'),
    ('WorkItem', 'updated_at', 'updated_date'),
    ('Task', 'created_at', 'created_date'),
    ('WorkItemPause', 'created_at', 'since'),
    ('StageTransition', 'created_at', 'at'),
    ('StageTransition', 'created_by', 'by_user'),
]


def copy_existing_audit_values(apps, schema_editor):
    for model_name, target, source in COPIES:
        model = apps.get_model('tasks', model_name)
        if target.endswith('_by'):
            target, source = f'{target}_id', f'{source}_id'
        model.objects.filter(**{f'{target}__isnull': True}).update(**{target: F(source)})


class Migration(migrations.Migration):

    dependencies = [
        ('tasks', '0057_checkpointfield_created_at_and_more'),
    ]

    operations = [
        migrations.RunPython(copy_existing_audit_values, migrations.RunPython.noop),
    ]
