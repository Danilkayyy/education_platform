from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0014_aijob_cleanup_indexes')]

    operations = [
        migrations.AddIndex(
            model_name='aijob',
            index=models.Index(
                fields=['updated_at'],
                name='core_aijob_terminal_updated',
                condition=models.Q(status__in=['succeeded', 'failed']),
            ),
        ),
    ]
