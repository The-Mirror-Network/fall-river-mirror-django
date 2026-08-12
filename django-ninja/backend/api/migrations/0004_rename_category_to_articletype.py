# SQLite table "categories" holds article types (news, summary, …), not committees.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0003_rename_journalist_articles_field"),
    ]

    operations = [
        migrations.RenameModel(
            old_name="Category",
            new_name="ArticleType",
        ),
    ]
