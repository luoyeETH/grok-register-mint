import unittest
from unittest.mock import patch

from grok_register import app


class DummyResponse:
    def __init__(self, payload=None, status_code=200, reason="", text="", headers=None):
        self._payload = payload if payload is not None else {}
        self.status_code = status_code
        self.reason = reason
        if text:
            self.text = text
        elif payload is not None:
            try:
                import json as _json
                self.text = _json.dumps(payload)
            except Exception:
                self.text = str(payload)
        else:
            self.text = ""
        self.headers = headers or {"content-type": "application/json"}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP Error {self.status_code}: {self.reason}")

    def json(self):
        return self._payload


class Grok2ApiRemotePoolTests(unittest.TestCase):
    def setUp(self):
        self.original_config = app.config.copy()
        with app._GROK2API_ADMIN_AUTH_LOCK:
            app._GROK2API_ADMIN_AUTH_CACHE.update(
                {
                    "base": "",
                    "username": "",
                    "password": "",
                    "access_token": "",
                    "expires_at": 0.0,
                }
            )

    def tearDown(self):
        app.config = self.original_config

    def test_remote_pool_prefers_new_admin_web_import(self):
        app.config.update({
            "grok2api_remote_base": "https://grok.example.com",
            "grok2api_remote_app_key": "app-secret",
            "grok2api_remote_username": "admin",
            "grok2api_pool_name": "ssoBasic",
        })
        login_calls = []
        upload_calls = []

        def fake_http_post(url, **kwargs):
            login_calls.append((url, kwargs))
            if url.endswith("/api/admin/v1/auth/login"):
                return DummyResponse({
                    "data": {
                        "admin": {"id": "1", "username": "admin"},
                        "tokens": {
                            "accessToken": "jwt-access",
                            "accessTokenExpiresAt": "2099-01-01T00:00:00Z",
                        },
                    }
                })
            return DummyResponse(status_code=404, text="404 page not found")

        def fake_std_post(url, **kwargs):
            upload_calls.append((url, kwargs))
            sse = (
                "event: progress\n"
                'data: {"completed":0,"total":1,"phase":"importing"}\n\n'
                "event: complete\n"
                'data: {"created":1,"updated":0,"synced":1,"syncFailed":0}\n\n'
            )
            return DummyResponse(status_code=200, text=sse, headers={"content-type": "text/event-stream"})

        with patch.object(app, "http_post", side_effect=fake_http_post), \
                patch.object(app.std_requests, "post", side_effect=fake_std_post):
            ok = app.add_token_to_grok2api_remote_pool("sso=abc123", email="a@example.com")

        self.assertTrue(ok)
        self.assertEqual(login_calls[0][0], "https://grok.example.com/api/admin/v1/auth/login")
        self.assertEqual(login_calls[0][1]["json"], {"username": "admin", "password": "app-secret"})
        self.assertEqual(upload_calls[0][0], "https://grok.example.com/api/admin/v1/accounts/web/import")
        self.assertEqual(upload_calls[0][1]["headers"]["Authorization"], "Bearer jwt-access")
        self.assertIn("file", upload_calls[0][1]["files"])

    def test_remote_pool_falls_back_to_legacy_tokens_add_when_v2_login_fails(self):
        app.config.update({
            "grok2api_remote_base": "https://grok.example.com",
            "grok2api_remote_app_key": "app-secret",
            "grok2api_pool_name": "ssoBasic",
        })
        calls = []

        def fake_post(url, **kwargs):
            calls.append((url, kwargs))
            if url.endswith("/api/admin/v1/auth/login"):
                return DummyResponse(status_code=404, text="404 page not found")
            if url == "https://grok.example.com/tokens/add":
                return DummyResponse(status_code=404, text="404 page not found")
            if url == "https://grok.example.com/admin/api/tokens/add":
                return DummyResponse({"status": "success", "count": 1})
            return DummyResponse(status_code=404, text="404 page not found")

        with patch.object(app, "http_post", side_effect=fake_post):
            ok = app.add_token_to_grok2api_remote_pool("sso=abc123", email="a@example.com")

        self.assertTrue(ok)
        self.assertEqual([url for url, _ in calls], [
            "https://grok.example.com/api/admin/v1/auth/login",
            "https://grok.example.com/tokens/add",
            "https://grok.example.com/admin/api/tokens/add",
        ])
        self.assertEqual(calls[-1][1]["params"], {"app_key": "app-secret"})
        self.assertEqual(calls[-1][1]["json"], {
            "tokens": ["abc123"],
            "pool": "basic",
            "tags": ["auto-register"],
        })

    def test_remote_pool_does_not_duplicate_admin_api_prefix_when_base_already_points_to_admin_api(self):
        app.config.update({
            "grok2api_remote_base": "https://grok.example.com/admin/api",
            "grok2api_remote_app_key": "app-secret",
            "grok2api_pool_name": "ssoSuper",
        })
        calls = []

        def fake_post(url, **kwargs):
            calls.append((url, kwargs))
            if url.endswith("/api/admin/v1/auth/login"):
                return DummyResponse(status_code=404, text="404")
            return DummyResponse({"status": "success", "count": 1})

        with patch.object(app, "http_post", side_effect=fake_post):
            ok = app.add_token_to_grok2api_remote_pool("sso=super123", email="a@example.com")

        self.assertTrue(ok)
        self.assertIn("https://grok.example.com/admin/api/tokens/add", [url for url, _ in calls])
        legacy = [kwargs for url, kwargs in calls if url.endswith("/tokens/add")][-1]
        self.assertEqual(legacy["json"]["pool"], "super")

    def test_remote_pool_full_save_fallback_tries_admin_api_tokens_path(self):
        app.config.update({
            "grok2api_remote_base": "https://grok.example.com",
            "grok2api_remote_app_key": "app-secret",
            "grok2api_pool_name": "ssoBasic",
        })
        get_calls = []
        post_calls = []

        def fake_post(url, **kwargs):
            post_calls.append((url, kwargs))
            if url.endswith("/api/admin/v1/auth/login"):
                return DummyResponse(status_code=404, text="404")
            if url.endswith("/tokens/add"):
                return DummyResponse(status_code=404, text="404")
            if url == "https://grok.example.com/admin/api/tokens":
                return DummyResponse({"status": "success"})
            return DummyResponse(status_code=404, text="404")

        def fake_get(url, **kwargs):
            get_calls.append((url, kwargs))
            if url == "https://grok.example.com/admin/api/tokens":
                return DummyResponse(
                    {"tokens": {"ssoBasic": []}},
                    headers={"content-type": "application/json"},
                )
            return DummyResponse(status_code=404, text="404")

        with patch.object(app, "http_post", side_effect=fake_post), \
                patch.object(app, "http_get", side_effect=fake_get):
            ok = app.add_token_to_grok2api_remote_pool("sso=fallback123", email="a@example.com")

        self.assertTrue(ok)
        self.assertEqual([url for url, _ in get_calls], [
            "https://grok.example.com/tokens",
            "https://grok.example.com/admin/api/tokens",
        ])
        self.assertEqual(post_calls[-1][0], "https://grok.example.com/admin/api/tokens")
        self.assertEqual(post_calls[-1][1]["json"], {
            "ssoBasic": [{"token": "fallback123", "tags": ["auto-register"], "note": "a@example.com"}],
        })


if __name__ == "__main__":
    unittest.main()
