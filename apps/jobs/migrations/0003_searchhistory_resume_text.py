from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0002_searchhistory_result_job_ids'),
    ]

    operations = [
        migrations.AddField(
            model_name='searchhistory',
            name='resume_text',
            field=models.TextField(blank=True),
        ),
    ]
