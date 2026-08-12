# Rename Journalist.articles → articles_text (avoids clash with Article.journalist reverse accessor).
# Postgres column stays "articles" (legacy SQLite column name).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0002_reference_tables"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.RenameField(
                    model_name="journalist",
                    old_name="articles",
                    new_name="articles_text",
                ),
                migrations.AlterField(
                    model_name="journalist",
                    name="articles_text",
                    field=models.TextField(blank=True, db_column="articles", default=""),
                ),
            ],
            database_operations=[],
        ),
    ]
