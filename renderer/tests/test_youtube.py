"""Publishing against a fake Google API on localhost, so the real urllib requests are what gets checked."""

import json
import os
import tempfile
import threading
import unittest
import urllib.parse
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from app import youtube
from app.plans import Meta
from app.store import ApiError

ENV = {"YOUTUBE_CLIENT_ID": "client", "YOUTUBE_CLIENT_SECRET": "secret", "YOUTUBE_REFRESH_TOKEN": "refresh"}
META = Meta(title="Як швидше засинати", description="Три звички.", tags=["сон", "звички"], thumbnail_text="Спи швидше")


class Google(BaseHTTPRequestHandler):
    """Answers each (method, path) with the next queued (status, body, headers) and records every request."""

    def handle_one(self):
        length = int(self.headers.get("Content-Length") or 0)
        url = urllib.parse.urlsplit(self.path)
        self.server.requests.append({
            "method": self.command, "path": url.path, "query": dict(urllib.parse.parse_qsl(url.query)),
            "headers": dict(self.headers), "body": self.rfile.read(length),
        })
        status, body, headers = self.server.answers[(self.command, url.path)].pop(0)
        raw = json.dumps(body).encode()
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    do_GET = do_POST = do_PUT = handle_one

    def log_message(self, *args):
        return


class PublishTest(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Google)
        self.server.requests, self.server.answers = [], {}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        base = f"http://127.0.0.1:{self.server.server_port}"
        for patch in (
            mock.patch.multiple(youtube, TOKEN_URL=base + "/token", UPLOAD_URL=base + "/upload/videos",
                                VIDEOS_URL=base + "/videos", THUMBNAIL_URL=base + "/thumbnails/set",
                                PROCESSING_POLL=0),
            mock.patch.dict(os.environ, ENV),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        folder = Path(tempfile.mkdtemp())
        self.video, self.cover = folder / "final.mp4", folder / "cover.jpg"
        self.video.write_bytes(b"mp4" * 1000)
        self.cover.write_bytes(b"jpeg")
        self.session = base + "/upload/session"
        self.uploaded = []

    def answer(self, method, path, *answers):
        self.server.answers[(method, path)] = list(answers)

    def requests(self, method, path):
        return [r for r in self.server.requests if (r["method"], r["path"]) == (method, path)]

    def answer_upload(self):
        self.answer("POST", "/token", (200, {"access_token": "access"}, {}))
        self.answer("POST", "/upload/videos", (200, {}, {"Location": self.session}))
        self.answer("PUT", "/upload/session", (200, {"id": "abc123"}, {}))

    def publish(self, privacy="public", publish_at=None):
        return youtube.publish(self.video, self.cover, META, "uk", privacy, publish_at, self.uploaded.append)

    def test_uploads_waits_for_processing_and_sets_cover(self):
        self.answer_upload()
        self.answer("GET", "/videos",
                    (200, {"items": [{"processingDetails": {"processingStatus": "processing"}}]}, {}),
                    (200, {"items": [{"processingDetails": {"processingStatus": "succeeded"}}]}, {}))
        self.answer("POST", "/thumbnails/set", (200, {}, {}))

        self.assertIsNone(self.publish())

        self.assertEqual(self.uploaded, ["abc123"])
        token = urllib.parse.parse_qs(self.requests("POST", "/token")[0]["body"].decode())
        self.assertEqual(token["grant_type"], ["refresh_token"])
        self.assertEqual(token["refresh_token"], ["refresh"])
        start = self.requests("POST", "/upload/videos")[0]
        self.assertEqual(start["headers"]["Authorization"], "Bearer access")
        self.assertEqual(start["query"]["uploadType"], "resumable")
        self.assertEqual(start["query"]["part"], "snippet,status,paidProductPlacementDetails")
        self.assertEqual(start["headers"]["X-Upload-Content-Length"], str(self.video.stat().st_size))
        body = json.loads(start["body"])
        self.assertEqual(body["snippet"]["title"], META.title)
        self.assertEqual(body["snippet"]["tags"], META.tags)
        self.assertEqual(body["snippet"]["defaultAudioLanguage"], "uk")
        self.assertEqual(body["status"]["privacyStatus"], "public")
        self.assertFalse(body["status"]["selfDeclaredMadeForKids"])
        self.assertNotIn("publishAt", body["status"])
        self.assertEqual(body["paidProductPlacementDetails"], {"hasPaidProductPlacement": False})
        self.assertEqual(self.requests("PUT", "/upload/session")[0]["body"], self.video.read_bytes())
        self.assertEqual(len(self.requests("GET", "/videos")), 2)
        thumbnail = self.requests("POST", "/thumbnails/set")[0]
        self.assertEqual(thumbnail["query"], {"videoId": "abc123"})
        self.assertEqual(thumbnail["body"], b"jpeg")

    def test_scheduled_video_is_private_with_publish_time(self):
        self.answer_upload()
        self.answer("GET", "/videos", (200, {"items": [{"processingDetails": {"processingStatus": "succeeded"}}]}, {}))
        self.answer("POST", "/thumbnails/set", (200, {}, {}))

        self.publish("private", "2027-01-10T16:00:00Z")

        status = json.loads(self.requests("POST", "/upload/videos")[0]["body"])["status"]
        self.assertEqual((status["privacyStatus"], status["publishAt"]), ("private", "2027-01-10T16:00:00Z"))

    def test_revoked_refresh_token_tells_to_run_auth_script(self):
        self.answer("POST", "/token", (400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."}, {}))

        with self.assertRaises(ApiError) as caught:
            self.publish()

        self.assertEqual(caught.exception.status, 409)
        self.assertIn("youtube_auth.py", caught.exception.detail)
        self.assertEqual(self.requests("POST", "/upload/videos"), [])

    def test_missing_env_sends_nothing(self):
        with mock.patch.dict(os.environ, {"YOUTUBE_REFRESH_TOKEN": ""}), self.assertRaises(ApiError) as caught:
            self.publish()

        self.assertEqual(caught.exception.status, 409)
        self.assertIn("YOUTUBE_REFRESH_TOKEN", caught.exception.detail)
        self.assertEqual(self.server.requests, [])

    def test_rejected_upload_shows_google_message_and_records_nothing(self):
        self.answer("POST", "/token", (200, {"access_token": "access"}, {}))
        self.answer("POST", "/upload/videos",
                    (403, {"error": {"code": 403, "message": "The user has exceeded the number of videos they may upload."}}, {}))

        with self.assertRaises(ApiError) as caught:
            self.publish()

        self.assertEqual(caught.exception.status, 502)
        self.assertIn("exceeded the number of videos", caught.exception.detail)
        self.assertEqual(self.uploaded, [])

    def test_refused_cover_keeps_video_recorded(self):
        self.answer_upload()
        self.answer("GET", "/videos", (200, {"items": [{"processingDetails": {"processingStatus": "succeeded"}}]}, {}))
        self.answer("POST", "/thumbnails/set",
                    (403, {"error": {"code": 403, "message": "The authenticated user doesn't have permissions to upload and set custom video thumbnails."}}, {}))

        problem = self.publish()

        self.assertEqual(self.uploaded, ["abc123"])
        self.assertIn("custom video thumbnails", problem)

    def test_failed_processing_skips_cover(self):
        self.answer_upload()
        self.answer("GET", "/videos", (200, {"items": [{"processingDetails": {"processingStatus": "failed"}}]}, {}))

        problem = self.publish()

        self.assertEqual(self.uploaded, ["abc123"])
        self.assertIn("failed", problem)
        self.assertEqual(self.requests("POST", "/thumbnails/set"), [])


class ScheduleTimeTest(unittest.TestCase):
    def test_kyiv_time_becomes_utc(self):
        self.assertEqual(youtube.schedule_time("2099-01-10 18:00"), "2099-01-10T16:00:00Z")
        self.assertEqual(youtube.schedule_time(" 2099-07-10 18:00 "), "2099-07-10T15:00:00Z")

    def test_too_soon_or_malformed_is_refused(self):
        soon = (datetime.now(youtube.KYIV) + timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M")
        for text in (soon, "2020-01-01 10:00", "10.01.2099 18:00", "завтра"):
            with self.subTest(text=text), self.assertRaises(ApiError) as caught:
                youtube.schedule_time(text)
            self.assertEqual(caught.exception.status, 422)


if __name__ == "__main__":
    unittest.main()
