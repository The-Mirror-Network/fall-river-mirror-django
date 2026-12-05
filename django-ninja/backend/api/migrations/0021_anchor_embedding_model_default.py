from django.db import migrations


def _set_default(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(
        "ALTER TABLE anchors ALTER COLUMN embedding_model SET DEFAULT '';"
    )


def _drop_default(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(
        "ALTER TABLE anchors ALTER COLUMN embedding_model DROP DEFAULT;"
    )


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0020_social_identity"),
    ]

    operations = [
        migrations.RunPython(_set_default, _drop_default),
    ]
