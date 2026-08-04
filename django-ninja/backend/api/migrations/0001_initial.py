# Generated manually for Slice 1 (Transcript + Article)

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Transcript",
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
                ("committee", models.TextField(blank=True, default="")),
                (
                    "youtube_id",
                    models.TextField(blank=True, db_index=True, default=""),
                ),
                ("content", models.TextField(blank=True, default="")),
                ("meeting_date", models.TextField(blank=True, default="")),
                ("yt_published_date", models.DateTimeField(blank=True, null=True)),
                ("fetch_date", models.DateTimeField(blank=True, null=True)),
                ("model", models.TextField(blank=True, default="")),
                ("video_title", models.TextField(blank=True, default="")),
                ("video_duration_seconds", models.IntegerField(blank=True, null=True)),
                ("video_duration_formatted", models.TextField(blank=True, default="")),
                ("video_channel", models.TextField(blank=True, default="")),
                ("view_count", models.IntegerField(blank=True, null=True)),
                ("like_count", models.IntegerField(blank=True, null=True)),
                ("comment_count", models.IntegerField(blank=True, null=True)),
            ],
            options={
                "db_table": "transcripts",
                "ordering": ["-id"],
            },
        ),
        migrations.CreateModel(
            name="Article",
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
                ("committee", models.TextField(blank=True, default="")),
                (
                    "youtube_id",
                    models.TextField(blank=True, db_index=True, default=""),
                ),
                ("journalist_id", models.IntegerField(blank=True, null=True)),
                ("title", models.TextField(blank=True, default="")),
                ("content", models.TextField(blank=True, default="")),
                ("published_at", models.DateTimeField(blank=True, db_index=True, null=True)),
                ("tone", models.TextField(blank=True, default="")),
                ("article_type", models.TextField(blank=True, default="")),
                ("bullet_points", models.TextField(blank=True, default="")),
                ("view_count", models.IntegerField(blank=True, null=True)),
                ("spell_checked", models.BooleanField(default=False)),
                ("slug", models.CharField(max_length=255, unique=True)),
                (
                    "transcript",
                    models.ForeignKey(
                        blank=True,
                        db_column="transcript_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="articles",
                        to="api.transcript",
                    ),
                ),
            ],
            options={
                "db_table": "articles",
                "ordering": ["-published_at", "-id"],
            },
        ),
    ]
