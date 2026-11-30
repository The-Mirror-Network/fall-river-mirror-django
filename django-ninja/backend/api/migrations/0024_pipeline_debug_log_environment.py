# Generated manually for DJANGO_ENVIRONMENT tagging on pipeline debug logs.

import app.django_environment
from django.conf import settings
from django.db import migrations, models


def _backfill_environment(apps, schema_editor):
    """Stamp existing rows with the migrating stack's DJANGO_ENVIRONMENT."""
    env = getattr(settings, "DJANGO_ENVIRONMENT", None)
    if not env or not str(env).strip():
        env = "unknown"
    else:
        env = str(env).strip().lower()
    PipelineDebugLog = apps.get_model("api", "PipelineDebugLog")
    PipelineDebugLogArchive = apps.get_model("api", "PipelineDebugLogArchive")
    PipelineDebugLog.objects.all().update(environment=env)
    PipelineDebugLogArchive.objects.all().update(environment=env)


def _noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0023_pipeline_debug_log"),
    ]

    operations = [
        migrations.AddField(
            model_name="pipelinedebuglog",
            name="environment",
            field=models.CharField(
                db_index=True,
                default=app.django_environment.default_pipeline_environment,
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="pipelinedebuglogarchive",
            name="environment",
            field=models.CharField(
                db_index=True,
                default=app.django_environment.default_pipeline_environment,
                max_length=16,
            ),
        ),
        migrations.RunPython(_backfill_environment, _noop_reverse),
        migrations.RemoveConstraint(
            model_name="pipelinedebuglog",
            name="pipeline_debug_log_one_metrics_per_youtube",
        ),
        migrations.RemoveConstraint(
            model_name="pipelinedebuglog",
            name="pipeline_debug_log_unique_call_payload_sha",
        ),
        migrations.AddConstraint(
            model_name="pipelinedebuglog",
            constraint=models.UniqueConstraint(
                condition=models.Q(("kind", "metrics")),
                fields=("environment", "youtube_id"),
                name="pipeline_debug_log_one_metrics_per_env_youtube",
            ),
        ),
        migrations.AddConstraint(
            model_name="pipelinedebuglog",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    ("kind__in", ["extract", "article"]),
                    models.Q(("payload_sha256", ""), _negated=True),
                ),
                fields=("environment", "youtube_id", "kind", "payload_sha256"),
                name="pipeline_debug_log_unique_env_call_payload_sha",
            ),
        ),
    ]
