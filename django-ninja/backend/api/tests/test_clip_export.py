from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from api.clip_export import (
    ClipExportError,
    FfmpegMissing,
    concat_list_text,
    convert_to_facebook_mp4,
    convert_uploads_to_facebook_mp4,
    facebook_mp4_args,
    uploads_from_request,
)


class FacebookMp4ArgsTests(SimpleTestCase):
    def test_includes_facebook_flags(self):
        args = facebook_mp4_args(Path("in.webm"), Path("out.mp4"))
        self.assertIn("-c:v", args)
        self.assertEqual(args[args.index("-c:v") + 1], "libx264")
        self.assertEqual(args[args.index("-preset") + 1], "ultrafast")
        self.assertIn("scale='min(1280,iw)':-2", args)
        self.assertIn("yuv420p", args)
        self.assertIn("+faststart", args)
        self.assertIn("aac", args)
        self.assertIn("0:a?", args)

    def test_video_only_omits_audio_map(self):
        args = facebook_mp4_args(Path("in.webm"), Path("out.mp4"), audio=False)
        self.assertIn("-an", args)
        self.assertNotIn("0:a?", args)


class ConvertToFacebookMp4Tests(SimpleTestCase):
    def test_rejects_empty_upload(self):
        upload = SimpleUploadedFile("clip.webm", b"", content_type="video/webm")
        with self.assertRaises(ClipExportError):
            convert_to_facebook_mp4(upload)

    def test_rejects_oversize_declared_upload(self):
        upload = SimpleUploadedFile("clip.webm", b"webm", content_type="video/webm")
        upload.size = 80 * 1024 * 1024
        with self.assertRaises(ClipExportError):
            convert_to_facebook_mp4(upload)

    @patch("api.clip_export.shutil.which", return_value=None)
    def test_missing_ffmpeg(self, _which):
        upload = SimpleUploadedFile("clip.webm", b"RIFF", content_type="video/webm")
        with self.assertRaises(FfmpegMissing):
            convert_to_facebook_mp4(upload)


class ConcatListTests(SimpleTestCase):
    def test_writes_concat_demuxer_lines(self):
        self.assertEqual(
            concat_list_text(["mid0.mp4", "mid1.mp4"]),
            "file 'mid0.mp4'\nfile 'mid1.mp4'\n",
        )


class UploadsFromRequestTests(SimpleTestCase):
    def test_prefers_files_list(self):
        request = type(
            "Req",
            (),
            {
                "FILES": type(
                    "Files",
                    (),
                    {
                        "getlist": lambda self, name: (
                            [SimpleUploadedFile("a.webm", b"a")]
                            if name == "files"
                            else []
                        )
                    },
                )()
            },
        )()
        self.assertEqual(len(uploads_from_request(request)), 1)


class ConvertUploadsTests(SimpleTestCase):
    @patch("api.clip_export.convert_to_facebook_mp4", return_value=b"one")
    def test_single_upload_uses_plain_convert(self, mock_convert):
        upload = SimpleUploadedFile("clip.webm", b"RIFF", content_type="video/webm")
        self.assertEqual(convert_uploads_to_facebook_mp4([upload]), b"one")
        mock_convert.assert_called_once_with(upload)


class FacebookMp4ApiTests(SimpleTestCase):
    @patch("api.router.convert_uploads_to_facebook_mp4", return_value=b"ftypmp42")
    def test_returns_mp4(self, mock_convert):
        upload = SimpleUploadedFile("clip.webm", b"RIFF", content_type="video/webm")
        response = self.client.post("/api/clips/facebook-mp4", {"file": upload})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "video/mp4")
        self.assertEqual(response.content, b"ftypmp42")
        self.assertEqual(len(mock_convert.call_args[0][0]), 1)

    @patch("api.router.convert_uploads_to_facebook_mp4", return_value=b"joined")
    def test_accepts_files_field(self, mock_convert):
        first = SimpleUploadedFile("a.webm", b"one", content_type="video/webm")
        response = self.client.post("/api/clips/facebook-mp4", {"files": first})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"joined")
        mock_convert.assert_called_once()

    def test_requires_file(self):
        response = self.client.post("/api/clips/facebook-mp4")
        self.assertEqual(response.status_code, 422)
