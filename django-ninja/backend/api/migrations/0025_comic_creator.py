# Comic creator HITL tables + Rats and Chickens seed.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def seed_rats_and_chickens(apps, schema_editor):
    ComicSeries = apps.get_model("api", "ComicSeries")
    ComicSeries.objects.update_or_create(
        slug="rats-and-chickens",
        defaults={
            "name": "Rats and Chickens",
            "creator_name": "Walt Medeiros",
            "artist_name": "Walt Medeiros",
            "panel_count": 4,
            "is_active": True,
        },
    )


def unseed_rats_and_chickens(apps, schema_editor):
    ComicSeries = apps.get_model("api", "ComicSeries")
    ComicSeries.objects.filter(slug="rats-and-chickens").delete()


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("api", "0024_pipeline_debug_log_environment"),
    ]

    operations = [
        migrations.CreateModel(
            name="ComicSeries",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("slug", models.SlugField(max_length=64, unique=True)),
                ("name", models.CharField(max_length=128)),
                ("creator_name", models.CharField(blank=True, default="", max_length=128)),
                ("artist_name", models.CharField(blank=True, default="", max_length=128)),
                ("panel_count", models.PositiveSmallIntegerField(default=4)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "verbose_name": "comic series",
                "verbose_name_plural": "comic series",
                "db_table": "comic_series",
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="ComicRun",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("draft", "Draft"),
                            ("in_review", "In review"),
                            ("approved", "Approved"),
                            ("published", "Published"),
                            ("rejected", "Rejected"),
                        ],
                        db_index=True,
                        default="draft",
                        max_length=16,
                    ),
                ),
                (
                    "source",
                    models.CharField(
                        choices=[("anchors", "Anchors"), ("article", "Article")],
                        default="anchors",
                        max_length=16,
                    ),
                ),
                ("source_meta", models.JSONField(blank=True, default=dict)),
                ("storyline", models.JSONField(blank=True, null=True)),
                ("script", models.JSONField(blank=True, null=True)),
                ("revision", models.PositiveIntegerField(default=0)),
                ("feedback_log", models.JSONField(blank=True, default=list)),
                ("preview_token_hash", models.CharField(blank=True, default="", max_length=64)),
                ("error", models.TextField(blank=True, default="")),
                ("approved_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("published_at", models.DateTimeField(blank=True, null=True)),
                (
                    "approved_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="approved_comic_runs",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "article",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="comic_runs",
                        to="api.article",
                    ),
                ),
                (
                    "series",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="runs",
                        to="api.comicseries",
                    ),
                ),
            ],
            options={
                "verbose_name": "comic run",
                "verbose_name_plural": "comic runs",
                "db_table": "comic_runs",
                "ordering": ["-created_at"],
            },
        ),
        migrations.CreateModel(
            name="ComicRunPanel",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("panel_index", models.PositiveSmallIntegerField()),
                ("revision", models.PositiveIntegerField(default=0)),
                ("is_selected", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "art",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="comic_run_panels",
                        to="api.art",
                    ),
                ),
                (
                    "run",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="panels",
                        to="api.comicrun",
                    ),
                ),
            ],
            options={
                "verbose_name": "comic run panel",
                "verbose_name_plural": "comic run panels",
                "db_table": "comic_run_panels",
                "ordering": ["run_id", "panel_index", "-revision"],
            },
        ),
        migrations.AddIndex(
            model_name="comicrunpanel",
            index=models.Index(
                fields=["run", "panel_index", "is_selected"],
                name="comic_run_p_run_id_7f8a2c_idx",
            ),
        ),
        migrations.RunPython(seed_rats_and_chickens, unseed_rats_and_chickens),
    ]
