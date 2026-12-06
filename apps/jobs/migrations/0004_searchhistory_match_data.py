from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0003_searchhistory_resume_text'),
    ]

    operations = [
        migrations.AddField(
            model_name='searchhistory',
            name='match_data',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
