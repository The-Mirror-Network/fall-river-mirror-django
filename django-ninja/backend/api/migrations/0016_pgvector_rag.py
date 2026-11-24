import django.db.models.deletion
from django.db import migrations, models
from pgvector.django import HnswIndex, VectorExtension, VectorField


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0015_article_transcript_protect"),
    ]

    operations = [
        VectorExtension(),
        migrations.AddField(
            model_name="anchor",
            name="embedding",
            field=VectorField(blank=True, dimensions=1536, null=True),
        ),
        migrations.AddField(
            model_name="anchor",
            name="embedding_model",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.CreateModel(
            name="TranscriptChunk",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("chunk_index", models.IntegerField()),
                ("text", models.TextField()),
                ("start_char", models.IntegerField(blank=True, null=True)),
                ("end_char", models.IntegerField(blank=True, null=True)),
                ("start_seconds", models.FloatField(blank=True, null=True)),
                ("end_seconds", models.FloatField(blank=True, null=True)),
                ("meeting_date", models.TextField(blank=True, default="")),
                (
                    "embedding",
                    VectorField(blank=True, dimensions=1536, null=True),
                ),
                ("embedded_at", models.DateTimeField(blank=True, null=True)),
                ("embedding_model", models.TextField(blank=True, default="")),
                (
                    "committee",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="transcript_chunks",
                        to="api.category",
                    ),
                ),
                (
                    "transcript",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="chunks",
                        to="api.transcript",
                    ),
                ),
            ],
            options={
                "db_table": "transcript_chunks",
                "ordering": ["transcript_id", "chunk_index"],
            },
        ),
        migrations.CreateModel(
            name="MeetingMinuteChunk",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("source_path", models.TextField()),
                ("meeting_date", models.TextField(blank=True, default="")),
                ("page_number", models.IntegerField(blank=True, null=True)),
                ("chunk_index", models.IntegerField()),
                ("text", models.TextField()),
                (
                    "embedding",
                    VectorField(blank=True, dimensions=1536, null=True),
                ),
                ("embedded_at", models.DateTimeField(blank=True, null=True)),
                ("embedding_model", models.TextField(blank=True, default="")),
                (
                    "committee",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="meeting_minute_chunks",
                        to="api.category",
                    ),
                ),
            ],
            options={
                "db_table": "meeting_minute_chunks",
                "ordering": ["source_path", "chunk_index"],
            },
        ),
        migrations.CreateModel(
            name="AgendaChunk",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("source_path", models.TextField()),
                ("meeting_date", models.TextField(blank=True, default="")),
                ("page_number", models.IntegerField(blank=True, null=True)),
                ("chunk_index", models.IntegerField()),
                ("text", models.TextField()),
                (
                    "embedding",
                    VectorField(blank=True, dimensions=1536, null=True),
                ),
                ("embedded_at", models.DateTimeField(blank=True, null=True)),
                ("embedding_model", models.TextField(blank=True, default="")),
                (
                    "committee",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="agenda_chunks",
                        to="api.category",
                    ),
                ),
            ],
            options={
                "db_table": "agenda_chunks",
                "ordering": ["source_path", "chunk_index"],
            },
        ),
        migrations.AddConstraint(
            model_name="transcriptchunk",
            constraint=models.UniqueConstraint(
                fields=("transcript", "chunk_index"),
                name="transcript_chunks_transcript_chunk_index_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="meetingminutechunk",
            constraint=models.UniqueConstraint(
                fields=("source_path", "chunk_index"),
                name="meeting_minute_chunks_source_chunk_index_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="agendachunk",
            constraint=models.UniqueConstraint(
                fields=("source_path", "chunk_index"),
                name="agenda_chunks_source_chunk_index_uniq",
            ),
        ),
        migrations.AddIndex(
            model_name="anchor",
            index=HnswIndex(
                ef_construction=64,
                fields=["embedding"],
                m=16,
                name="anchors_embedding_hnsw",
                opclasses=["vector_cosine_ops"],
            ),
        ),
        migrations.AddIndex(
            model_name="transcriptchunk",
            index=HnswIndex(
                ef_construction=64,
                fields=["embedding"],
                m=16,
                name="transcript_embedding_hnsw",
                opclasses=["vector_cosine_ops"],
            ),
        ),
        migrations.AddIndex(
            model_name="meetingminutechunk",
            index=HnswIndex(
                ef_construction=64,
                fields=["embedding"],
                m=16,
                name="meeting_minute_embedding_hnsw",
                opclasses=["vector_cosine_ops"],
            ),
        ),
        migrations.AddIndex(
            model_name="agendachunk",
            index=HnswIndex(
                ef_construction=64,
                fields=["embedding"],
                m=16,
                name="agenda_embedding_hnsw",
                opclasses=["vector_cosine_ops"],
            ),
        ),
    ]
