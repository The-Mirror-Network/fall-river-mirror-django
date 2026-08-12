# Slice 4a — RAG anchor rows (keyed by youtube_id + run_id).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0007_video_queue"),
    ]

    operations = [
        migrations.CreateModel(
            name="Anchor",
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
                ("youtube_id", models.TextField(db_index=True)),
                ("run_id", models.TextField(db_index=True)),
                ("doc_type", models.TextField()),
                ("timestamp_string", models.TextField(blank=True, default="")),
                ("timestamp_seconds", models.IntegerField(blank=True, null=True)),
                ("anchor_headline", models.TextField(blank=True, default="")),
                ("anchor_text", models.TextField()),
                ("has_official_vote", models.BooleanField(default=False)),
                ("has_official_roll_call", models.BooleanField(default=False)),
                ("has_voting_roll_call", models.BooleanField(default=False)),
                ("has_attendance_roll_call", models.BooleanField(default=False)),
                ("roll_call_type", models.TextField(default="none")),
                ("fact_check_note", models.TextField(blank=True, default="")),
                ("text_to_embed", models.TextField()),
                ("extractor_name", models.TextField()),
                ("model", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField()),
                ("embedded_at", models.DateTimeField(blank=True, null=True)),
                ("embedding_id", models.TextField(blank=True, default="")),
            ],
            options={
                "db_table": "anchors",
                "ordering": ["-id"],
                "indexes": [
                    models.Index(
                        fields=["youtube_id", "run_id"],
                        name="anchors_youtube_id_run_id_idx",
                    ),
                ],
            },
        ),
    ]
