# Slice 2 — Journalist, Tone, Category + Article.journalist FK

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Journalist",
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
                ("full_name", models.TextField(unique=True)),
                ("first_name", models.TextField(blank=True, default="")),
                ("last_name", models.TextField(blank=True, default="")),
                ("bio", models.TextField(blank=True, default="")),
                ("articles", models.TextField(blank=True, default="")),
                ("description", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "db_table": "journalists",
                "ordering": ["full_name"],
            },
        ),
        migrations.CreateModel(
            name="Tone",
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
                ("name", models.TextField(unique=True)),
                ("created_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "db_table": "tones",
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="Category",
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
                ("name", models.TextField(unique=True)),
                ("created_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "db_table": "categories",
                "ordering": ["name"],
            },
        ),
        migrations.RemoveField(
            model_name="article",
            name="journalist_id",
        ),
        migrations.AddField(
            model_name="article",
            name="journalist",
            field=models.ForeignKey(
                blank=True,
                db_column="journalist_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="articles",
                to="api.journalist",
            ),
        ),
    ]
