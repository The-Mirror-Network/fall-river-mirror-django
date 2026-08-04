from django.db import models


class Transcript(models.Model):
    committee = models.TextField(blank=True, default="")
    youtube_id = models.TextField(blank=True, default="", unique=True, db_index=True)
    content = models.TextField(blank=True, default="")
    meeting_date = models.TextField(blank=True, default="")
    yt_published_date = models.DateTimeField(null=True, blank=True)
    fetch_date = models.DateTimeField(null=True, blank=True)
    model = models.TextField(blank=True, default="")
    video_title = models.TextField(blank=True, default="")
    video_duration_seconds = models.IntegerField(null=True, blank=True)
    video_duration_formatted = models.TextField(blank=True, default="")
    video_channel = models.TextField(blank=True, default="")
    view_count = models.IntegerField(null=True, blank=True)
    like_count = models.IntegerField(null=True, blank=True)
    comment_count = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = "transcripts"
        ordering = ["-id"]

    def __str__(self) -> str:
        label = self.video_title or self.youtube_id or str(self.pk)
        return f"Transcript {self.pk}: {label[:60]}"
