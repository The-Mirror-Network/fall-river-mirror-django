from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0017_article_embedding"),
    ]

    operations = [
        migrations.AddField(
            model_name="article",
            name="comic_meta",
            field=models.JSONField(blank=True, null=True),
        ),
    ]
