# Link anchors → transcripts via youtube_id (natural key FK, not transcript.id).

import django.db.models.deletion
from django.db import migrations, models


def assert_unique_transcript_youtube_ids(apps, schema_editor):
    Transcript = apps.get_model("api", "Transcript")
    seen: dict[str, int] = {}
    for row in Transcript.objects.values("id", "youtube_id"):
        yid = row["youtube_id"] or ""
        if yid in seen:
            raise RuntimeError(
                f"Duplicate transcript youtube_id={yid!r} (ids {seen[yid]} and {row['id']}). "
                "Resolve duplicates before applying this migration."
            )
        seen[yid] = row["id"]


def link_anchors_to_transcripts(apps, schema_editor):
    Anchor = apps.get_model("api", "Anchor")
    Transcript = apps.get_model("api", "Transcript")

    valid_youtube_ids = {
        row["youtube_id"]
        for row in Transcript.objects.exclude(youtube_id="").values("youtube_id")
    }

    for anchor in Anchor.objects.all().iterator():
        legacy_youtube_id = anchor.youtube_id_legacy or ""
        if legacy_youtube_id not in valid_youtube_ids:
            continue
        Anchor.objects.filter(pk=anchor.pk).update(transcript_id=legacy_youtube_id)


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0008_anchors"),
    ]

    operations = [
        migrations.RunPython(
            assert_unique_transcript_youtube_ids,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="transcript",
            name="youtube_id",
            field=models.TextField(blank=True, db_index=True, default="", unique=True),
        ),
        migrations.RemoveIndex(
            model_name="anchor",
            name="anchors_youtube_id_run_id_idx",
        ),
        migrations.RenameField(
            model_name="anchor",
            old_name="youtube_id",
            new_name="youtube_id_legacy",
        ),
        migrations.AddField(
            model_name="anchor",
            name="transcript",
            field=models.ForeignKey(
                blank=True,
                db_column="youtube_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="anchors",
                to="api.transcript",
                to_field="youtube_id",
            ),
        ),
        migrations.RunPython(link_anchors_to_transcripts, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="anchor",
            name="youtube_id_legacy",
        ),
        migrations.AddIndex(
            model_name="anchor",
            index=models.Index(
                fields=["transcript", "run_id"],
                name="anchors_youtube_id_run_id_idx",
            ),
        ),
    ]
