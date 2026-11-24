from pgvector.django import HnswIndex, VectorField

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0016_pgvector_rag"),
    ]

    operations = [
        migrations.AddField(
            model_name="article",
            name="embedded_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="article",
            name="embedding_model",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="article",
            name="embedding",
            field=VectorField(blank=True, dimensions=1536, null=True),
        ),
        migrations.AddIndex(
            model_name="article",
            index=HnswIndex(
                ef_construction=64,
                fields=["embedding"],
                m=16,
                name="articles_embedding_hnsw",
                opclasses=["vector_cosine_ops"],
            ),
        ),
    ]
