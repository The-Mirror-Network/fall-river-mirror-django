# Slice 3 — pipeline video queue (discovered YouTube IDs).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0006_article_tone_and_type_fks"),
    ]

    operations = [
        migrations.CreateModel(
            name="VideoQueue",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("youtube_id", models.TextField(unique=True)),
                ("transcript_available", models.BooleanField(default=False)),
            ],
            options={
                "verbose_name": "video queue entry",
                "verbose_name_plural": "video queue",
                "db_table": "video_queue",
                "ordering": ["id"],
            },
        ),
    ]
