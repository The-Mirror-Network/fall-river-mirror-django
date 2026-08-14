# Rename committee → category; committees table → content_categories.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0010_audit_logs_and_art"),
    ]

    operations = [
        migrations.RenameField(
            model_name="article",
            old_name="committee",
            new_name="category",
        ),
        migrations.RenameField(
            model_name="transcript",
            old_name="committee",
            new_name="category",
        ),
        migrations.RenameModel(
            old_name="Committee",
            new_name="Category",
        ),
        migrations.AlterModelTable(
            name="category",
            table="content_categories",
        ),
    ]
