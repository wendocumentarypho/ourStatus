import secrets
import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import COOKIE, create_app, digest


class AppTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db_path = Path(directory) / "test.db"
        self.passwords = {name: secrets.token_urlsafe(24) for name in ("Story", "Luna")}
        app = create_app(self.db_path, self.passwords, secure_cookie=False)
        self.story = self.enterContext(TestClient(app))
        self.luna = self.enterContext(TestClient(app))

    def login(self, client, username):
        return client.post("/api/login", json={
            "username": username,
            "password": self.passwords[username],
        })

    def test_startup_requires_distinct_long_passwords(self):
        cases = (
            {},
            {**self.passwords, "Story": "too-short"},
            dict.fromkeys(self.passwords, self.passwords["Story"]),
        )
        for index, passwords in enumerate(cases):
            with self.subTest(case=index):
                with (
                    patch.dict("os.environ", {"STORY_PASSWORD": "", "LUNA_PASSWORD": ""}),
                    self.assertRaises(RuntimeError),
                    TestClient(create_app(self.db_path.with_name(f"invalid-{index}.db"), passwords)),
                ):
                    pass

    def test_health_and_authentication(self):
        self.assertEqual(self.story.get("/health").json(), {"ok": True})
        self.assertEqual(self.story.get("/api/status").status_code, 401)
        self.assertEqual(self.story.put("/api/status/me", json={"kind": "busy"}).status_code, 401)
        wrong = self.story.post("/api/login", json={
            "username": "Story", "password": self.passwords["Luna"],
        })
        self.assertEqual(wrong.status_code, 401)

        login = self.login(self.story, "Story")
        self.assertEqual(login.status_code, 200)
        cookie = login.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertEqual(login.headers["cache-control"], "no-store")
        self.assertEqual(login.json()["me"]["username"], "Story")
        initial = login.json()["partner"]
        self.assertEqual(initial["username"], "Luna")
        self.assertEqual(initial["kind"], "unknown")
        self.assertIsNone(initial["updated_at"])

        with (
            patch.dict("os.environ", {"SECURE_COOKIE": "1"}),
            TestClient(create_app(self.db_path), base_url="https://testserver") as https,
        ):
            self.assertIn("secure", self.login(https, "Luna").headers["set-cookie"].lower())
            self.assertEqual(https.get("/api/status").status_code, 200)

    def test_login_rate_limit(self):
        for _ in range(5):
            response = self.story.post("/api/login", json={"username": "Story", "password": "invalid"})
            self.assertEqual(response.status_code, 401)
        self.assertEqual(self.login(self.story, "Story").status_code, 429)
        self.assertEqual(self.login(self.luna, "Luna").status_code, 200)

    def test_two_way_updates_and_ownership(self):
        self.login(self.story, "Story").raise_for_status()
        self.login(self.luna, "Luna").raise_for_status()
        for writer, reader, kind, note in (
            (self.story, self.luna, "studying", "读书"),
            (self.luna, self.story, "chat", "聊一会儿"),
        ):
            saved = writer.put("/api/status/me", json={"kind": kind, "note": f" {note} "})
            saved.raise_for_status()
            self.assertEqual(saved.json()["me"]["kind"], kind)
            self.assertEqual(saved.json()["me"]["note"], note)
            self.assertEqual(reader.get("/api/status").json()["partner"], saved.json()["me"])

        impersonation = self.story.put("/api/status/me", json={"kind": "available", "username": "Luna"})
        self.assertEqual(impersonation.status_code, 422)
        self.assertEqual(self.story.put("/api/status/luna", json={"kind": "available"}).status_code, 404)
        self.assertEqual(self.luna.get("/api/status").json()["me"]["kind"], "chat")
        self.assertEqual(self.story.get("/api/status").json()["me"]["kind"], "studying")

    def test_status_validation(self):
        self.login(self.story, "Story").raise_for_status()
        for fields in (
            {"kind": "invalid"},
            {"note": "字" * 81},
            {"expires_at": "2030-01-01T00:00:00"},
            {"expires_at": "2000-01-01T00:00:00Z"},
        ):
            with self.subTest(field=next(iter(fields))):
                response = self.story.put("/api/status/me", json={"kind": "busy", **fields})
                self.assertEqual(response.status_code, 422)
        response = self.story.put("/api/status/me", content='{"kind":"busy"}',
                                  headers={"Content-Type": "text/plain"})
        # FastAPI rejects the text body during model validation before the handler.
        self.assertEqual(response.status_code, 422)
        response = self.story.put("/api/status/me", json={"kind": "busy"},
                                  headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.story.get("/api/status").json()["me"]["kind"], "unknown")

    def test_expiry_preserves_original_status(self):
        self.login(self.story, "Story").raise_for_status()
        self.login(self.luna, "Luna").raise_for_status()
        start = datetime(2030, 1, 1, tzinfo=timezone.utc)
        deadline = start + timedelta(minutes=30)
        with patch("app.now", return_value=start):
            saved = self.story.put("/api/status/me", json={
                "kind": "studying", "expires_at": "2030-01-01T08:30:00+08:00", "note": "读书",
            })
        saved.raise_for_status()
        original = saved.json()["me"]
        self.assertEqual(original["expires_at"], deadline.isoformat())
        self.assertEqual(original["updated_at"], start.isoformat())
        self.assertFalse(original["is_expired"])
        with patch("app.now", return_value=deadline):
            expired = self.luna.get("/api/status").json()["partner"]
        self.assertEqual(expired, {**original, "is_expired": True})

    def test_persistence_and_account_initialization(self):
        self.login(self.story, "Story").raise_for_status()
        saved = self.story.put("/api/status/me", json={"kind": "resting", "note": "晚点聊"})
        saved.raise_for_status()
        self.story.close()
        replacements = {name: secrets.token_urlsafe(24) for name in self.passwords}
        with TestClient(create_app(self.db_path, replacements, secure_cookie=False)) as fresh:
            rejected = fresh.post("/api/login", json={
                "username": "Story", "password": replacements["Story"],
            })
            self.assertEqual(rejected.status_code, 401)
            valid = self.login(fresh, "Story")
            valid.raise_for_status()
            self.assertEqual(valid.json()["me"], saved.json()["me"])

    def test_logout_revokes_only_current_session_and_expired_session_is_rejected(self):
        self.login(self.story, "Story").raise_for_status()
        self.login(self.luna, "Story").raise_for_status()
        revoked_token = self.story.cookies.get(COOKIE)
        self.story.post("/api/logout", json={}).raise_for_status()
        self.assertIsNone(self.story.cookies.get(COOKIE))
        self.story.cookies.set(COOKIE, revoked_token)
        self.assertEqual(self.story.get("/api/status").status_code, 401)
        self.assertEqual(self.luna.get("/api/status").status_code, 200)
        with closing(sqlite3.connect(self.db_path)) as connection, connection:
            unchanged_session = digest(self.luna.cookies.get(COOKIE))
            result = connection.execute(
                "UPDATE sessions SET expires_at = 0 WHERE token_hash = ?", (unchanged_session,),
            )
            self.assertEqual(result.rowcount, 1)
        self.assertEqual(self.luna.get("/api/status").status_code, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
