# Slice 4b/4c — fact_check_removals, spelling_corrections, art (incl. image BLOBs).

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0009_anchor_transcript_youtube_id_fk"),
    ]

    operations = [
        migrations.CreateModel(
            name="FactCheckRemoval",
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
                ("run_id", models.TextField(db_index=True)),
                ("kind", models.TextField(default="removed")),
                ("original_timestamp_string", models.TextField(blank=True, default="")),
                ("original_anchor_headline", models.TextField(blank=True, default="")),
                ("original_anchor_text", models.TextField(blank=True, default="")),
                ("audit_note", models.TextField(blank=True, default="")),
                ("extractor_name", models.TextField()),
                ("model", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField()),
                (
                    "anchor",
                    models.ForeignKey(
                        blank=True,
                        db_column="anchor_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="fact_check_removals",
                        to="api.anchor",
                    ),
                ),
                (
                    "transcript",
                    models.ForeignKey(
                        blank=True,
                        db_column="youtube_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="fact_check_removals",
                        to="api.transcript",
                        to_field="youtube_id",
                    ),
                ),
            ],
            options={
                "db_table": "fact_check_removals",
                "ordering": ["-id"],
            },
        ),
        migrations.CreateModel(
            name="SpellingCorrection",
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
                ("run_id", models.TextField(db_index=True)),
                ("target_kind", models.TextField(default="factual_anchor")),
                ("original_term", models.TextField()),
                ("corrected_term", models.TextField()),
                ("audit_note", models.TextField(blank=True, default="")),
                ("extractor_name", models.TextField()),
                ("model", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField()),
                (
                    "anchor",
                    models.ForeignKey(
                        db_column="anchor_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="spelling_corrections",
                        to="api.anchor",
                    ),
                ),
                (
                    "transcript",
                    models.ForeignKey(
                        blank=True,
                        db_column="youtube_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="spelling_corrections",
                        to="api.transcript",
                        to_field="youtube_id",
                    ),
                ),
            ],
            options={
                "db_table": "spelling_corrections",
                "ordering": ["-id"],
            },
        ),
        migrations.CreateModel(
            name="Art",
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
                ("artist_name", models.TextField(blank=True, default="")),
                ("title", models.TextField(blank=True, default="")),
                ("prompt", models.TextField(blank=True, default="")),
                ("medium", models.TextField(blank=True, default="")),
                ("aesthetic", models.TextField(blank=True, default="")),
                ("image_url", models.TextField(blank=True, default="")),
                ("image_data", models.BinaryField(blank=True, null=True)),
                ("snippet", models.TextField(blank=True, default="")),
                ("model", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(blank=True, null=True)),
                (
                    "article",
                    models.ForeignKey(
                        blank=True,
                        db_column="article_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="artworks",
                        to="api.article",
                    ),
                ),
                (
                    "transcript",
                    models.ForeignKey(
                        blank=True,
                        db_column="transcript_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="artworks",
                        to="api.transcript",
                    ),
                ),
            ],
            options={
                "verbose_name": "artwork",
                "verbose_name_plural": "artwork",
                "db_table": "art",
                "ordering": ["-id"],
            },
        ),
    ]
