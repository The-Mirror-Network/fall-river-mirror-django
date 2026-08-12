from django.db import models


class VideoQueue(models.Model):
    """Discovered YouTube videos awaiting transcript fetch (pipeline queue)."""

    youtube_id = models.TextField(unique=True)
    transcript_available = models.BooleanField(default=False)

    class Meta:
        db_table = "video_queue"
        ordering = ["id"]
        verbose_name = "video queue entry"
        verbose_name_plural = "video queue"

    def __str__(self) -> str:
        status = "transcript ready" if self.transcript_available else "pending"
        return f"{self.youtube_id} ({status})"
