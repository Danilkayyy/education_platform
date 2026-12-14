from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ('core', '0013_aijob_idempotency'),
    ]

    operations = [
        AddIndexConcurrently(
            model_name='aijob',
            index=models.Index(
                fields=['updated_at'],
                name='core_aijob_running_updated',
                condition=Q(status='running'),
            ),
        ),
        AddIndexConcurrently(
            model_name='aijob',
            index=models.Index(
                fields=['created_at'],
                name='core_aijob_queued_created',
                condition=Q(status='queued'),
            ),
        ),
    ]
