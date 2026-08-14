from datetime import datetime
import os
import re
import logging
import json
from typing import Optional, Dict, Any, List
from http.cookiejar import MozillaCookieJar
from requests import Session
from fastapi.responses import JSONResponse
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api.proxies import WebshareProxyConfig
from youtube_transcript_api._errors import (
    TranscriptsDisabled,
    NoTranscriptFound,
    VideoUnavailable,
    CouldNotRetrieveTranscript,
    IpBlocked,
)
from .enum_classes import AIAgent
from .create_database import Database
from .youtube_metadata_fetcher import YouTubeMetadataFetcher
from ..agent_kit.utility_classes.whisper_processor import (
    WhisperProcessor,
)


logger = logging.getLogger(__name__)


class TranscriptManager:
    """
    Manages YouTube transcript operations including fetching, caching, and database operations.

    Uses YouTube Transcript API (youtube-transcript-api library) with cookies or proxy support.
    Falls back to OpenAI Whisper if transcript is unavailable.

    Public Methods:
    ---------------
    get_transcript(youtube_id: str) -> Dict[str, Any] | JSONResponse
        Fetches a YouTube video transcript, checking database cache first. If not cached,
        fetches from YouTube Transcript API. Falls back to OpenAI Whisper if transcript
        is unavailable. Automatically caches new transcripts to database.

        Args:
            youtube_id: YouTube video ID (e.g., "VjaU4DAxP6s")

        Returns:
            Dict containing transcript content, video metadata, and database info
            or JSONResponse with error details if fetch fails

    Usage Example:
    --------------
    >>> manager = TranscriptManager(database=db)
    >>> result = manager.get_transcript("VjaU4DAxP6s")
    >>> print(result['transcript'])
    """

    def __init__(self, database=None):
        self.database = database
        self.category = AIAgent.GROK
        self.cookies_path = os.getenv("YOUTUBE_COOKIES_PATH", None)
        self.proxy_username = os.getenv("WEBSHARE_PROXY_USERNAME", None)
        self.proxy_password = os.getenv("WEBSHARE_PROXY_PASSWORD", None)

        # Debug: Log what we got from env vars
        logger.debug(
            f"Loaded proxy_username from env: {self.proxy_username[:5] + '...' if self.proxy_username else 'None'}"
        )
        logger.debug(
            f"Loaded proxy_password from env: {'***set***' if self.proxy_password else 'None'}"
        )

    # =============================================================================
    # PUBLIC API METHODS
    # =============================================================================

    def get_transcript(
        self,
        youtube_id: str,
        allow_whisper_fallback: bool = True,
    ) -> Dict[str, Any] | JSONResponse:
        """
        Fetch YouTube video transcript using youtube-transcript-api library (with cookies/proxy support).
        First checks if transcript exists in database, if not fetches from YouTube and stores it.

        Args:
            youtube_id (str): YouTube video ID (e.g., "VjaU4DAxP6s")
            allow_whisper_fallback (bool): When False, skip the internal Whisper fallback if
                the YouTube Transcript API fails and raise immediately instead.

        Returns:
            Dict containing transcript data with source information, or error response
        """

        try:
            # Check if transcript already exists in database
            if self._is_transcript_cached(youtube_id):
                return self._get_cached_transcript(youtube_id)

            # If not in database, fetch from YouTube
            logger.info(
                f"Transcript for video {youtube_id} not found in database, fetching from YouTube..."
            )

            # Fetch rich data object with transcript and video metadata
            rich_data = self._fetch_from_youtube(youtube_id, allow_whisper_fallback=allow_whisper_fallback)
            transcript = rich_data["transcript"]  # Extract transcript string
            video_metadata = rich_data["video_metadata"]  # Extract metadata
            source = rich_data.get("source", "youtube_transcript_api")  # Extract source
            model = rich_data.get("model", self.category)  # Grok or Whisper from fetch path

            # Store transcript in database if available (use model from fetch, not instance state)
            if self._can_cache():
                logger.info(
                    f"Caching transcript for video {youtube_id} with model {getattr(model, 'value', model)}"
                )
                cache_id = self._cache_transcript(youtube_id, transcript, video_metadata, model=model)
                if cache_id == -1:
                    raise Exception(
                        f"Failed to save transcript for {youtube_id} to database (cache returned -1)"
                    )
            else:
                logger.warning(
                    "Transcript fetched but not cached (database unavailable or not writable). Failing so pipeline keeps video in queue."
                )
                raise Exception(
                    "Transcript could not be cached; database unavailable or not writable. Check logs and DB permissions."
                )

            return self._formatted_youtube_response(
                youtube_id, transcript, video_metadata, source=source, model=model
            )

        except Exception as e:
            e_message = (
                f"Failed to get transcript from YouTube: {youtube_id} and {str(e)}"
            )
            logger.error(e_message)
            return JSONResponse(
                status_code=500,
                content={"error": e_message},
            )

    def get_transcript_via_whisper(self, youtube_id: str) -> Dict[str, Any] | JSONResponse:
        """
        Fetch transcript using OpenAI Whisper only (skip YouTube captions).
        Use for queue items where transcript_available=0 (no captions on YouTube).
        Checks cache first; if missing, downloads video and transcribes with Whisper, then caches.
        """
        try:
            if self._is_transcript_cached(youtube_id):
                return self._get_cached_transcript(youtube_id)
            logger.info(
                "Transcript for video %s not in cache; fetching via Whisper (no captions on YouTube).",
                youtube_id,
            )
            self.category = AIAgent.WHISPER
            whisper_transcript = self._fetch_via_whisper(youtube_id)
            video_metadata = None
            try:
                api_key = os.getenv("YOUTUBE_API_KEY")
                if api_key:
                    youtube_api = YouTubeMetadataFetcher(api_key)
                    video_metadata = youtube_api.get_video_published_date(youtube_id)
            except Exception as e:
                logger.warning("Could not fetch video metadata for Whisper transcript: %s", e)
            if self._can_cache():
                cache_id = self._cache_transcript(
                    youtube_id, whisper_transcript, video_metadata or {}, model=AIAgent.WHISPER
                )
                if cache_id == -1:
                    raise Exception("Failed to save Whisper transcript to database")
            else:
                raise Exception(
                    "Transcript could not be cached; database unavailable or not writable."
                )
            return self._formatted_youtube_response(
                youtube_id,
                whisper_transcript,
                video_metadata,
                source="openai_whisper",
                model=AIAgent.WHISPER,
            )
        except Exception as e:
            logger.error("get_transcript_via_whisper failed for %s: %s", youtube_id, e, exc_info=True)
            return JSONResponse(
                status_code=500,
                content={"error": str(e)},
            )

    # =============================================================================
    # DATABASE CACHE METHODS
    # =============================================================================

    def _get_cached_transcript(self, video_id: str) -> Dict[str, Any]:
        """Retrieve transcript from database cache."""
        logger.info(f"Transcript for video {video_id} found in database cache")
        transcript_data = self.database.get_transcript_by_youtube_id(video_id)

        if not transcript_data:
            raise Exception("Transcript data not found in database")

        # Return the transcript content from the database
        # Tuple indices: 0=id, 1=committee, 2=youtube_id, 3=content, 4=meeting_date, 5=yt_published_date, 6=fetch_date, 7=model
        content = transcript_data[3]
        logger.info(
            f"Successfully retrieved transcript for video {video_id} from database"
        )

        all_transcripts = self._get_all_transcripts_info()
        cached_model = transcript_data[7] if len(transcript_data) > 7 else None  # model column

        return {
            "status": "healthy",
            "message": "Transcript retrieved from database cache",
            "source": "database_cache",
            "model": cached_model,
            "youtube_id": video_id,
            "transcript_id": transcript_data[0],
            "content": content,
            "transcript": content,
            "cached_at": transcript_data[6],  # fetch_date is at index 6
            "database_path": self.database.db_path,
            "database_contents": {
                "total_transcripts": len(all_transcripts),
                "all_transcripts": all_transcripts,
            },
        }

    def _cache_transcript(
        self,
        youtube_id: str,
        content: str,
        video_metadata: Dict[str, Any],
        committee: Optional[str] = None,
        model: Optional[Any] = None,
    ) -> int:
        """
        Add a YouTube transcript to the database.

        Args:
            youtube_id: YouTube video ID
            content: Full transcript content
            committee: Committee name (default: "YouTube")
            model: AIAgent (Grok/Whisper) used for this transcript; defaults to self.category if omitted

        Returns:
            int: The ID of the newly created transcript
        """
        model_to_store = model if model is not None else self.category
        video_metadata = video_metadata or {}
        operation_details = {
            "youtube_id": youtube_id,
            "committee": committee,
            "model": getattr(model_to_store, "value", model_to_store),
            "content_length": len(content),
        }
        logger.info(f"add_youtube_transcript: {operation_details}")

        try:
            youtube_id = youtube_id
            fetch_date = datetime.now().isoformat()

            # Debug: Log the database path and operation details
            logger.info(f"Adding transcript to database: {self.database.db_path}")
            logger.info(f"youtube_id: {youtube_id}")
            logger.info(f"Content length: {len(content)}")
            logger.info(f"fetch_Date: {fetch_date}")

            # Use the existing database connection (now thread-safe)
            fresh_conn = self.database.conn
            fresh_cursor = self.database.cursor

            # Postgres is migrated already. sqlite_master is SQLite-only and
            # would abort the Django transaction if sent to Postgres.
            if not getattr(self.database, "tables_created", False):
                fresh_cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='transcripts'"
                )
                table_exists = fresh_cursor.fetchone()
                logger.info(f"Transcripts table exists: {table_exists is not None}")

                if not table_exists:
                    logger.error("Transcripts table does not exist!")
                    logger.info("Creating transcripts table using Database class...")

                    if self.database:
                        temp_db = Database(self.database.db_path)
                        temp_db._create_all_tables()
                        temp_db.close()
                        logger.info(
                            "Transcripts table created successfully via Database class"
                        )
                    else:
                        logger.error("No database instance available for table creation")
                        return -1

            model_value = getattr(model_to_store, "value", model_to_store)
            if not isinstance(model_value, str):
                model_value = str(model_value)
            logger.info(f"Storing transcript with model: {model_value}")
            # Now insert the transcript
            logger.info(
                f"Inserting transcript into database: {committee}, {youtube_id}, content_length: {len(content)}, {fetch_date}, {model_value}"
            )

            yt_published_date = video_metadata.get("published_at")
            video_title = video_metadata.get("title")
            committee = video_metadata.get("committee")
            video_duration_seconds = video_metadata.get("duration_seconds")
            video_duration_formatted = video_metadata.get("duration_formatted", "")
            video_channel = video_metadata.get("channel_title")
            meeting_date = video_metadata.get("meeting_date")
            view_count = video_metadata.get("view_count")
            like_count = video_metadata.get("like_count")
            comment_count = video_metadata.get("comment_count")

            try:
                fresh_cursor.execute(
                    """INSERT INTO transcripts 
                    (committee, youtube_id, content, meeting_date, yt_published_date, fetch_date, model,
                     video_title, video_duration_seconds, video_duration_formatted, 
                     video_channel, view_count, like_count, comment_count) 
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        committee,
                        youtube_id,
                        content,
                        meeting_date,
                        yt_published_date,
                        fetch_date,
                        model_value,
                        video_title,
                        video_duration_seconds,
                        video_duration_formatted,
                        video_channel,
                        view_count,
                        like_count,
                        comment_count,
                    ),
                )
                fresh_conn.commit()

                # Log successful insertion with video metadata
                logger.info(
                    f"Successfully inserted transcript with video metadata: "
                    f"title='{video_title}', duration={video_duration_formatted}, "
                    f"channel='{video_channel}', published={yt_published_date}, view_count={view_count}, like_count={like_count}, comment_count={comment_count} for youtube_id={youtube_id}"
                )

                # Verify the insert worked
                fresh_cursor.execute(
                    "SELECT COUNT(*) FROM transcripts WHERE youtube_id = ?",
                    (youtube_id,),
                )
                count = fresh_cursor.fetchone()[0]
                logger.info(f"Transcripts in database after insert: {count}")

                transcript_id = fresh_cursor.lastrowid
                logger.info(
                    f"Added YouTube transcript for video '{youtube_id}' (ID: {transcript_id})"
                )
                return transcript_id

            except Exception as e:
                logger.error(f"Failed to insert transcript into database: {str(e)}")
                logger.error(f"Full error traceback:", exc_info=True)
                return -1

        except Exception as e:
            logger.error(
                f"add_youtube_transcript error: {e}, details: {operation_details}"
            )
            logger.error(f"Full error traceback:", exc_info=True)
            return -1  # Return error code instead of raising

    # =============================================================================
    # YOUTUBE API METHODS
    # =============================================================================

    def _fetch_from_youtube(self, youtube_id: str, allow_whisper_fallback: bool = True) -> Dict[str, Any]:
        """
        Fetch transcript and video metadata from YouTube APIs.

        Returns a rich data object containing both transcript and video metadata.
        First attempts to get transcript via YouTube Transcript API.
        If that fails and allow_whisper_fallback is True, downloads the video and
        uses OpenAI Whisper API. If allow_whisper_fallback is False, raises immediately
        instead of calling Whisper.

        Returns:
            Dict containing transcript, video metadata (title, duration, date, etc.)
        """
        # Start with Grok; switch to Whisper only when we take the fallback path
        self.category = AIAgent.GROK

        # First try YouTube Transcript API
        try:
            # Configure YouTubeTranscriptApi with proxy or cookies
            logger.debug(f"Proxy username configured: {bool(self.proxy_username)}")
            logger.debug(f"Proxy password configured: {bool(self.proxy_password)}")

            if self.proxy_username and self.proxy_password:
                # Use Webshare proxy
                logger.info("Using Webshare proxy for transcript fetch")
                proxy_config = WebshareProxyConfig(
                    proxy_username=self.proxy_username,
                    proxy_password=self.proxy_password,
                )
                ytt_api = YouTubeTranscriptApi(proxy_config=proxy_config)
            else:
                # Use cookies if available (no proxy)
                http_client = Session()

                if self.cookies_path and os.path.exists(self.cookies_path):
                    logger.info(
                        f"Using cookies from {self.cookies_path} to fetch transcript"
                    )
                    try:
                        cookie_jar = MozillaCookieJar(self.cookies_path)
                        cookie_jar.load(ignore_discard=True, ignore_expires=True)
                        http_client.cookies = cookie_jar
                        logger.info(f"Successfully loaded {len(cookie_jar)} cookies")
                    except Exception as e:
                        logger.error(f"Failed to load cookies: {str(e)}")
                        logger.warning("Continuing without cookies")
                else:
                    logger.debug(
                        "No cookies or proxy configured, attempting without authentication"
                    )

                ytt_api = YouTubeTranscriptApi(http_client=http_client)

            transcript_list_obj = ytt_api.list(youtube_id)

            # Find the first available transcript (prefer manually created, then generated)
            transcript = None
            try:
                # Try to get manually created transcript first
                transcript = transcript_list_obj.find_manually_created_transcript(
                    ["en"]
                )
            except:
                # Fall back to any generated transcript
                transcript = transcript_list_obj.find_generated_transcript(["en"])

            # Fetch the actual transcript data
            fetched = transcript.fetch()
            # Convert snippet objects to dicts
            transcript_list = [
                {"text": s.text, "start": s.start, "duration": s.duration}
                for s in fetched.snippets
            ]

            logger.info(f"Successfully fetched transcript for video: {youtube_id}")

            # get_transcript returns a list of dicts with 'text', 'start', 'duration'
            transcript_dict = {
                "snippets": transcript_list,
                "video_id": youtube_id,
                "language": "en",  # Default, since get_transcript doesn't provide this
                "language_code": "en",
                "is_generated": False,  # get_transcript doesn't provide this info
            }

            # Fetch video metadata (title, duration, published date, etc.)
            video_metadata = None
            try:
                api_key = os.getenv("YOUTUBE_API_KEY")
                if api_key:
                    youtube_api = YouTubeMetadataFetcher(api_key)
                    video_metadata = youtube_api.get_video_published_date(youtube_id)
                    logger.info(
                        f"Retrieved video metadata for {youtube_id}: {video_metadata['title']}"
                    )
            except Exception as e:
                logger.warning(f"Could not fetch video metadata: {str(e)}")
                video_metadata = None

            # Return rich data object (model = Grok for YouTube API path)
            return {
                "transcript": json.dumps(transcript_dict),
                "video_metadata": video_metadata,
                "source": "youtube_transcript_api",
                "model": AIAgent.GROK,
            }

        except IpBlocked as e:
            # IP blocked should NOT fall back to Whisper - re-raise to show the library's error message
            logger.error(
                f"YouTube Transcript API IP blocked for video {youtube_id}: {str(e)}"
            )
            raise  # Re-raise the original exception to prevent Whisper fallback

        except (
            TranscriptsDisabled,
            NoTranscriptFound,
            VideoUnavailable,
            CouldNotRetrieveTranscript,
        ) as e:
            logger.warning(
                f"YouTube Transcript API failed for video {youtube_id}: {str(e)}"
            )
            if not allow_whisper_fallback:
                logger.info(
                    f"Whisper fallback disabled for video {youtube_id}; raising without retry"
                )
                raise

            logger.info(
                f"Attempting fallback to OpenAI Whisper for video: {youtube_id}"
            )

            # Switch category to Whisper so cache and response use correct model
            self.category = AIAgent.WHISPER
            logger.info("Switched category to Whisper for fallback transcription")

            # Fallback to OpenAI Whisper
            whisper_transcript = self._fetch_via_whisper(youtube_id)

            # Fetch video metadata for Whisper transcript
            video_metadata = None
            try:
                api_key = os.getenv("YOUTUBE_API_KEY")
                if api_key:
                    youtube_api = YouTubeMetadataFetcher(api_key)
                    video_metadata = youtube_api.get_video_published_date(youtube_id)
                    logger.info(
                        f"Retrieved video metadata for {youtube_id}: {video_metadata['title']}"
                    )
            except Exception as e:
                logger.warning(f"Could not fetch video metadata: {str(e)}")
                video_metadata = None

            # Return in same format as YouTube API response (model = Whisper for fallback)
            return {
                "transcript": whisper_transcript,  # Plain text string from Whisper
                "video_metadata": video_metadata,
                "source": "openai_whisper",
                "model": AIAgent.WHISPER,
            }

    # =============================================================================
    # OPENAI WHISPER API METHODS
    # =============================================================================

    def _fetch_via_whisper(self, video_id: str) -> str:
        """
        Download video and transcribe using OpenAI Whisper API.
        Caller must set self.category = AIAgent.WHISPER before calling when using Whisper fallback.
        """
        whisper_processor = WhisperProcessor(video_id=video_id)
        logger.info(
            f"Transcribing video {video_id} with Whisper (category: {self.category.value})"
        )
        return whisper_processor.transcribe_youtube_video(video_id)

    # =============================================================================
    # UTILITY METHODS
    # =============================================================================

    def cleanup_queue(self) -> Dict[str, Any]:
        """
        Remove videos from video_queue if they already have transcripts in the transcripts table.

        Returns:
            Dict containing cleanup results
        """
        if not self.database:
            logger.error("Cannot cleanup queue - no database connection")
            return {"success": False, "error": "No database connection"}

        try:
            cursor = self.database.cursor

            # Find youtube_ids that exist in both tables
            cursor.execute(
                """
                SELECT Q.youtube_id 
                FROM video_queue Q
                JOIN transcripts T ON Q.youtube_id = T.youtube_id
            """
            )
            duplicates = cursor.fetchall()
            duplicate_ids = [row[0] for row in duplicates]

            if not duplicate_ids:
                logger.info("No duplicates found - queue is clean")
                return {
                    "success": True,
                    "message": "No duplicates found",
                    "removed_count": 0,
                    "removed_ids": [],
                }

            # Delete duplicates from video_queue
            placeholders = ",".join(["?"] * len(duplicate_ids))
            cursor.execute(
                f"DELETE FROM video_queue WHERE youtube_id IN ({placeholders})",
                duplicate_ids,
            )
            self.database.conn.commit()

            logger.info(f"Cleaned up {len(duplicate_ids)} videos from queue")

            return {
                "success": True,
                "message": f"Removed {len(duplicate_ids)} videos from queue",
                "removed_count": len(duplicate_ids),
                "removed_ids": duplicate_ids,
            }

        except Exception as e:
            logger.error(f"Failed to cleanup queue: {str(e)}")
            return {"success": False, "error": str(e), "removed_count": 0}

    def _can_cache(self) -> bool:
        """Check if database is available for caching."""
        if not self.database or not self.database.is_connected:
            logger.warning("Database not available for caching")
            return False

        # Test if database is writable
        if not self.database.test_write_permissions():
            logger.error("Database is not writable - caching disabled")
            return False

        return True

    def _is_transcript_cached(self, video_id: str) -> bool:
        """Check if transcript exists in database cache."""
        if not self._can_cache():
            logger.warning("Database not available, skipping cache check")
            return False

        return self.database.transcript_exists_by_youtube_id(video_id)

    def _get_all_transcripts_info(self) -> list:
        """Get information about all transcripts in the database."""
        all_transcripts = []
        try:
            if not self.database:
                return all_transcripts

            fresh_cursor = self.database.cursor
            fresh_cursor.execute(
                "SELECT id, youtube_id, fetch_date, LENGTH(content) as content_length FROM transcripts ORDER BY id"
            )
            all_transcripts = [
                {
                    "id": row[0],
                    "youtube_id": row[1],
                    "fetch_date": row[2],
                    "content_length": row[3],
                }
                for row in fresh_cursor.fetchall()
            ]
        except Exception as e:
            logger.warning(f"Could not fetch all transcripts: {str(e)}")

        return all_transcripts

    def _formatted_youtube_response(
        self,
        youtube_id: str,
        transcript: str,
        video_metadata: Dict[str, Any] = None,
        source: str = "youtube_transcript_api",
        model: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Format response for transcript fetched from YouTube with video metadata."""
        all_transcripts = self._get_all_transcripts_info()

        # Map internal source names to user-friendly display names
        source_display_map = {
            "youtube_transcript_api": "YouTube Transcript API",
            "openai_whisper": "OpenAI Whisper",
            "database_cache": "Database Cache",
        }
        source_display = source_display_map.get(source, source)
        model_display = getattr(model, "value", model) if model is not None else self.category.value

        response = {
            "message": "Transcript fetched from YouTube",
            "model": model_display,
            "source": source_display,
            "youtube_id": youtube_id,
            "transcript": transcript,
            "database_path": self.database.db_path if self.database else "No database",
            "database_contents": {
                "total_transcripts": len(all_transcripts),
            },
        }

        # Add video metadata if available
        if video_metadata:
            response["video"] = {
                "title": video_metadata.get("title", "Unknown"),
                "duration": video_metadata.get("duration_formatted", "Unknown"),
                "duration_seconds": video_metadata.get("duration_seconds", 0),
                "published_date": video_metadata.get("published_at", "Unknown"),
                "channel": video_metadata.get("channel_title", "Unknown"),
                "youtube_id": video_metadata.get("youtube_id", youtube_id),
            }

        return response
