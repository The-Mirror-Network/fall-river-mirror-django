# Generated manually for cache-busting versioned image URLs

from django.db import migrations, models
from django.utils import timezone


def set_initial_updated_at(apps, schema_editor):
    """Set updated_at to created_at for existing rows, or now() if null."""
    Art = apps.get_model("api", "Art")
    now = timezone.now()
    for art in Art.objects.all():
        art.updated_at = art.created_at or now
        art.save(update_fields=["updated_at"])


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
        migrations.RunPython(set_initial_updated_at, migrations.RunPython.noop),
    ]
