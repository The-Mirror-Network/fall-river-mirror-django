"""Block deleting a transcript while an article still points at it."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0014_article_youtube_id_fk"),
    ]

    operations = [
        migrations.AlterField(
            model_name="article",
            name="youtube",
            field=models.ForeignKey(
                blank=True,
                db_column="youtube_id",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="api.transcript",
                to_field="youtube_id",
            ),
        ),
        migrations.AlterField(
            model_name="article",
            name="transcript",
            field=models.ForeignKey(
                blank=True,
                db_column="transcript_id",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="articles",
                to="api.transcript",
            ),
        ),
    ]
