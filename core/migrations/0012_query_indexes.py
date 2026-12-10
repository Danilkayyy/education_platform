from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0011_aijob'),
    ]

    operations = [
        migrations.AddIndex(
            model_name='equipment',
            index=models.Index(
                fields=['is_active', 'name'],
                name='equip_active_name_idx',
            ),
        ),
        migrations.AddIndex(
            model_name='news',
            index=models.Index(
                fields=['is_published', '-created_at'],
                name='news_pub_created_idx',
            ),
        ),
    ]
