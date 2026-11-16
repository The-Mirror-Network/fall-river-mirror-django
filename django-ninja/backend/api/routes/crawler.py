"""YouTube crawler endpoint."""

from typing import Any, Dict


from app.dependencies import AppDependencies


def yt_crawler_endpoint(
    video_id: str,
    *,
    deps: AppDependencies,
) -> Dict[str, Any]:
    """YouTube crawler endpoint that crawls the archive video page and records information about each video."""
    # Placeholder: integrate YouTubeCrawler when needed
    return {"message": "youtube_crawler.crawl_video(video_id)", "video_id": video_id}
