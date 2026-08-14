"""Point articles.youtube_id at transcripts.youtube_id (same column, now an FK).

The integer ``transcript_id`` FK is unchanged. ``youtube_id`` stays the column
name; unmatched or empty strings become NULL (SET_NULL on transcript delete).
"""

import django.db.models.deletion
from django.db import migrations, models


def link_articles_youtube_id(apps, schema_editor):
    Article = apps.get_model("api", "Article")
    Transcript = apps.get_model("api", "Transcript")

    valid = {
        row["youtube_id"]
        for row in Transcript.objects.exclude(youtube_id="").values("youtube_id")
    }
    pk_to_yid = {
        row["id"]: row["youtube_id"]
        for row in Transcript.objects.exclude(youtube_id="").values("id", "youtube_id")
    }

    for article in Article.objects.all().iterator():
        yid = ""
        if article.transcript_id:
            yid = pk_to_yid.get(article.transcript_id) or ""
        if not yid:
            yid = article.youtube_id_legacy or ""
        if yid not in valid:
            continue
        Article.objects.filter(pk=article.pk).update(youtube_id=yid)


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0013_article_transcript_category_fk"),
    ]

    operations = [
        migrations.RenameField(
            model_name="article",
            old_name="youtube_id",
            new_name="youtube_id_legacy",
        ),
        migrations.AddField(
            model_name="article",
            name="youtube",
            field=models.ForeignKey(
                blank=True,
                db_column="youtube_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="api.transcript",
                to_field="youtube_id",
            ),
        ),
        migrations.RunPython(link_articles_youtube_id, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="article",
            name="youtube_id_legacy",
        ),
    ]
