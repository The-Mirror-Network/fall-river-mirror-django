# Generated manually for cache-busting versioned image URLs
#
# Archived and not run: the backfill walked Art.objects.all(), which loads
# every image_data blob into memory. AddField is enough. Django's auto_now
# default sets existing rows to the current time in the database.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("api", "0021_anchor_embedding_model_default"),
    ]

    operations = [
        migrations.AddField(
            model_name="art",
            name="updated_at",
            field=models.DateTimeField(auto_now=True),
        ),
    ]


# Archived backfill. Not included in operations.
#
# def set_initial_updated_at(apps, schema_editor):
#     """Set updated_at to created_at for existing rows, or now() if null."""
#     Art = apps.get_model("api", "Art")
#     now = timezone.now()
#     for art in Art.objects.all():
#         art.updated_at = art.created_at or now
#         art.save(update_fields=["updated_at"])
