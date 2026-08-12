"""Convert Article.tone and Article.article_type from text to foreign keys.

Background
----------
SQLite (and our early Postgres import) stored tone and article type as plain
strings on each article row, e.g. ``tone="formal"``, ``article_type="news"``.
Separate lookup tables (``tones``, ``categories`` / ``ArticleType``) already
exist with one row per allowed value.

Goal: store **pointers** (integer FK columns) instead of duplicated strings,
matching what we did for ``Article.journalist`` in ``0002_reference_tables``.

Why not a one-step RenameField?
-------------------------------
Django cannot have two model fields named ``tone`` at once. We already had
``tone = TextField(...)``. The FK also wants to be called ``tone`` in Python.
So we use temporary names (``tone_fk``), copy data, drop the text columns,
then rename — same pattern as avoiding the ``committee`` / ``committee_label``
naming collision discussed elsewhere.

Postgres column layout after this migration
-------------------------------------------
- ``articles.tone_id``       → ``api_tone.id``       (nullable FK)
- ``articles.article_type_id`` → ``api_articletype.id`` (nullable FK)
- Old text columns ``tone`` and ``article_type`` are **dropped**.

Operation order (must stay in this sequence)
-------------------------------------------
1. **AddField** ``tone_fk`` / ``article_type_fk`` — creates ``tone_id`` and
   ``article_type_id`` integer columns; leaves legacy text columns untouched.
2. **RunPython** — reads each article's text value, looks up the matching
   reference row by ``name``, writes the FK id. Unmatched strings → NULL.
3. **RemoveField** — drops the old text columns (data already copied to FKs).
4. **RenameField** — ``tone_fk`` → ``tone`` so the model matches ``article.py``.
5. **AlterField** — sets ``related_name="articles"`` on the reverse relation
   (temporary ``related_name="+"`` during AddField disables the reverse accessor
   while two FKs to the same model exist).

Import command note
-------------------
``migrate_sqlite_to_postgres`` resolves SQLite text → FK on import using the
same name lookup, so re-imports stay consistent with this schema.

See also: ``0002_reference_tables.py`` (journalist FK), ``0003`` (journalist
``articles`` text field rename to avoid reverse-accessor clash).
"""

import django.db.models.deletion
from django.db import migrations, models


def backfill_tone_and_article_type(apps, schema_editor):
    """Copy legacy text values into the new FK columns before text is dropped.

    Uses ``apps.get_model`` (historical models), not live ``Article`` imports —
    required inside migrations so Django applies the schema state *at this step*
    in the chain, not whatever ``models.py`` looks like today.

    At this point in the migration, each Article row has **both**:
    - ``tone`` / ``article_type``  (TextField — legacy strings)
    - ``tone_fk`` / ``article_type_fk``  (ForeignKey — empty until we fill them)
    """
    Article = apps.get_model("api", "Article")
    Tone = apps.get_model("api", "Tone")
    ArticleType = apps.get_model("api", "ArticleType")

    # Build name → pk maps once; avoids N+1 queries inside the article loop.
    tone_by_name = {row.name: row.pk for row in Tone.objects.all()}
    type_by_name = {row.name: row.pk for row in ArticleType.objects.all()}

    for article in Article.objects.all().iterator():
        tone_name = (article.tone or "").strip()
        type_name = (article.article_type or "").strip()
        tone_id = tone_by_name.get(tone_name) if tone_name else None
        type_id = type_by_name.get(type_name) if type_name else None
        if tone_id is not None or type_id is not None:
            # .update() on a queryset — faster than article.save() per row.
            Article.objects.filter(pk=article.pk).update(
                tone_fk_id=tone_id,
                article_type_fk_id=type_id,
            )


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0005_committees"),
    ]

    operations = [
        # Step 1: add nullable FK columns (tone_id, article_type_id in Postgres).
        # related_name="+" = no reverse accessor from Tone/ArticleType yet.
        migrations.AddField(
            model_name="article",
            name="tone_fk",
            field=models.ForeignKey(
                blank=True,
                db_column="tone_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="api.tone",
            ),
        ),
        migrations.AddField(
            model_name="article",
            name="article_type_fk",
            field=models.ForeignKey(
                blank=True,
                db_column="article_type_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="api.articletype",
            ),
        ),
        # Step 2: populate FKs from legacy text while text columns still exist.
        # Reverse migration is noop — rolled-back DB would need a manual re-import.
        migrations.RunPython(backfill_tone_and_article_type, migrations.RunPython.noop),
        # Step 3: drop legacy text columns (tone, article_type).
        migrations.RemoveField(
            model_name="article",
            name="tone",
        ),
        migrations.RemoveField(
            model_name="article",
            name="article_type",
        ),
        # Step 4: rename temp fields so Python names match models.py (tone, article_type).
        migrations.RenameField(
            model_name="article",
            old_name="tone_fk",
            new_name="tone",
        ),
        migrations.RenameField(
            model_name="article",
            old_name="article_type_fk",
            new_name="article_type",
        ),
        # Step 5: enable reverse relations (tone.articles, article_type.articles).
        migrations.AlterField(
            model_name="article",
            name="tone",
            field=models.ForeignKey(
                blank=True,
                db_column="tone_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="articles",
                to="api.tone",
            ),
        ),
        migrations.AlterField(
            model_name="article",
            name="article_type",
            field=models.ForeignKey(
                blank=True,
                db_column="article_type_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="articles",
                to="api.articletype",
            ),
        ),
    ]
