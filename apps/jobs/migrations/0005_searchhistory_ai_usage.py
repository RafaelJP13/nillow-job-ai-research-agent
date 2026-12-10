from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("jobs", "0004_searchhistory_match_data"),
    ]

    operations = [
        migrations.AddField(
            model_name="searchhistory",
            name="ai_usage",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
