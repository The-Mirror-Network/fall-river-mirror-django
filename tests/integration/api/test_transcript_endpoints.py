"""
Integration tests for transcript and health routes on the Django API.

The client fixture patches pipeline dependencies, so these tests do not call
YouTube or the production database.
"""


class TestHealthEndpoint:
    """Health check endpoint (GET /api/health)."""

    def test_health_check(self, client):
        """GET /api/health returns 200 with status ok."""
        response = client.get("/api/health")
        assert response.status_code == 200
        data = response.json()
        assert data.get("status") == "ok"


class TestTranscriptEndpoints:
    """
    Transcript fetch endpoint (GET /api/transcript/fetch/{youtube_id}).

    Behavior is driven by ``mock_transcript_manager``: set return_value for
    success or side_effect for errors. No real YouTube or DB transcript lookup.
    """

    def test_get_transcript_success(self, client, mock_transcript_manager):
        """When the mock returns transcript data, response is 200 and body contains transcript and video_id."""
        mock_transcript_manager.get_transcript.return_value = {
            "transcript": "Test transcript content",
            "source": "youtube",
            "video_id": "TEST123",
        }
        response = client.get("/api/transcript/fetch/TEST123")
        assert response.status_code == 200
        data = response.json()
        assert "transcript" in data
        assert data["video_id"] == "TEST123"

    def test_get_transcript_not_found(self, client, mock_transcript_manager):
        """When the mock raises, the client records a 500 instead of leaking the exception."""
        mock_transcript_manager.get_transcript.side_effect = Exception(
            "Video not found"
        )
        response = client.get("/api/transcript/fetch/INVALID123")
        assert response.status_code == 500

    def test_get_transcript_missing_path_param(self, client):
        """GET /api/transcript/fetch/ with no path segment returns 404."""
        response = client.get("/api/transcript/fetch/")
        assert response.status_code == 404
