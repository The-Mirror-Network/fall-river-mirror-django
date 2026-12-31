from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0027_storyline_desk"),
    ]

    operations = [
        migrations.AddField(
            model_name="userprofile",
            name="mailing_asked",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="userprofile",
            name="confirm_token",
            field=models.CharField(blank=True, max_length=64, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="userprofile",
            name="unsubscribe_token",
            field=models.CharField(blank=True, max_length=64, null=True, unique=True),
        ),
    ]
