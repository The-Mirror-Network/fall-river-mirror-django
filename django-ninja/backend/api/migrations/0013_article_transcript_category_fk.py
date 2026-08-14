"""Convert Article.category and Transcript.category from text to foreign keys.

Same dance as ``0006_article_tone_and_type_fks``: add a temporary FK, copy
legacy strings by name, drop the text columns, rename the FK to ``category``.

Unmatched or empty strings become **Uncategorized**. Deleting a Category row
later also points children at Uncategorized (``on_delete=SET(get_uncategorized)``).
Uncategorized itself cannot be deleted (model ``delete()`` guard).
"""

import django.db.models.deletion
from django.db import migrations, models
from django.utils import timezone

from api.models.category import UNCATEGORIZED_NAME, get_uncategorized, get_uncategorized_id


def ensure_uncategorized(apps, schema_editor):
    Category = apps.get_model("api", "Category")
    Category.objects.get_or_create(
        name=UNCATEGORIZED_NAME,
        defaults={"created_at": timezone.now()},
    )


def backfill_category_fks(apps, schema_editor):
    Category = apps.get_model("api", "Category")
    Article = apps.get_model("api", "Article")
    Transcript = apps.get_model("api", "Transcript")

    uncat = Category.objects.get(name=UNCATEGORIZED_NAME)
    by_name = {row.name: row.pk for row in Category.objects.all()}
    by_lower = {name.lower(): pk for name, pk in by_name.items()}

    def resolve_id(text: str) -> int:
        name = (text or "").strip()
        if not name:
            return uncat.pk
        if name in by_name:
            return by_name[name]
        return by_lower.get(name.lower(), uncat.pk)

    for article in Article.objects.all().iterator():
        Article.objects.filter(pk=article.pk).update(
            category_fk_id=resolve_id(article.category)
        )
    for transcript in Transcript.objects.all().iterator():
        Transcript.objects.filter(pk=transcript.pk).update(
            category_fk_id=resolve_id(transcript.category)
        )


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0012_alter_articletype_options_and_anchor_index"),
    ]

    operations = [
        migrations.RunPython(ensure_uncategorized, migrations.RunPython.noop),
        migrations.AddField(
            model_name="article",
            name="category_fk",
            field=models.ForeignKey(
                blank=True,
                db_column="category_id",
                null=True,
                on_delete=django.db.models.deletion.SET(get_uncategorized),
                related_name="+",
                to="api.category",
            ),
        ),
        migrations.AddField(
            model_name="transcript",
            name="category_fk",
            field=models.ForeignKey(
                blank=True,
                db_column="category_id",
                null=True,
                on_delete=django.db.models.deletion.SET(get_uncategorized),
                related_name="+",
                to="api.category",
            ),
        ),
        migrations.RunPython(backfill_category_fks, migrations.RunPython.noop),
        migrations.RemoveField(model_name="article", name="category"),
        migrations.RemoveField(model_name="transcript", name="category"),
        migrations.RenameField(
            model_name="article",
            old_name="category_fk",
            new_name="category",
        ),
        migrations.RenameField(
            model_name="transcript",
            old_name="category_fk",
            new_name="category",
        ),
        migrations.AlterField(
            model_name="article",
            name="category",
            field=models.ForeignKey(
                db_column="category_id",
                default=get_uncategorized_id,
                on_delete=django.db.models.deletion.SET(get_uncategorized),
                related_name="articles",
                to="api.category",
            ),
        ),
        migrations.AlterField(
            model_name="transcript",
            name="category",
            field=models.ForeignKey(
                db_column="category_id",
                default=get_uncategorized_id,
                on_delete=django.db.models.deletion.SET(get_uncategorized),
                related_name="transcripts",
                to="api.category",
            ),
        ),
    ]
