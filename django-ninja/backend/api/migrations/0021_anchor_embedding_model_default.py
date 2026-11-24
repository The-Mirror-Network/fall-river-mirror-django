from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0020_social_identity"),
    ]

    operations = [
        migrations.RunSQL(
            sql="ALTER TABLE anchors ALTER COLUMN embedding_model SET DEFAULT '';",
            reverse_sql="ALTER TABLE anchors ALTER COLUMN embedding_model DROP DEFAULT;",
        ),
    ]
