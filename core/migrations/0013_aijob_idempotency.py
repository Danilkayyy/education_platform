from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0012_query_indexes'),
    ]

    operations = [
        migrations.AddField(
            model_name='aijob',
            name='request_key',
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='aijob',
            name='request_fingerprint',
            field=models.CharField(blank=True, default='', max_length=64),
        ),
        migrations.AddConstraint(
            model_name='aijob',
            constraint=models.UniqueConstraint(
                fields=('user', 'request_key'),
                name='core_aijob_user_request_key',
            ),
        ),
    ]
