import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from grok_register import outlook_mail
from grok_register.outlook_mail import (
    OutlookAccountPool,
    OutlookPermissionError,
    OutlookTokenClient,
    encode_outlook_token,
    extract_code_from_email,
    is_outlook_token,
    load_accounts_file,
    make_alias_email,
    parse_account_line,
    reset_pools,
)


class ParseAndAliasTests(unittest.TestCase):
    def test_parse_account_line(self):
        row = parse_account_line(
            "user@hotmail.com----pass----client-id----refresh-token"
        )
        self.assertEqual(row["email"], "user@hotmail.com")
        self.assertEqual(row["client_id"], "client-id")
        self.assertEqual(row["refresh_token"], "refresh-token")

    def test_parse_skips_comments_and_bad_lines(self):
        self.assertIsNone(parse_account_line("# comment"))
        self.assertIsNone(parse_account_line("only-one-field"))
        self.assertIsNone(parse_account_line("not-an-email----p----c----r"))

    def test_make_alias_email(self):
        self.assertEqual(make_alias_email("a@hotmail.com", 0), "a@hotmail.com")
        self.assertEqual(make_alias_email("a@hotmail.com", 1), "a+1@hotmail.com")
        self.assertEqual(make_alias_email("a@hotmail.com", 3), "a+3@hotmail.com")

    def test_extract_code_patterns(self):
        self.assertEqual(
            extract_code_from_email("Your confirmation code is ABC-123", "ABC-123 xAI"),
            "ABC-123",
        )
        self.assertEqual(
            extract_code_from_email("xAI verification code: 123456", "hello from xAI"),
            "123456",
        )
        # Shared seller inboxes contain OpenAI codes — must not false-positive.
        self.assertIsNone(
            extract_code_from_email(
                "Your temporary ChatGPT login code is 386875",
                "Your temporary ChatGPT login code",
            )
        )
        body = "Use the code below to validate\n  XY9-ZZ1 \nThanks"
        self.assertEqual(extract_code_from_email(body), "XY9-ZZ1")


class TokenCodecTests(unittest.TestCase):
    def test_encode_decode_roundtrip(self):
        payload = {
            "provider": "outlook",
            "main_email": "a@hotmail.com",
            "alias_email": "a+1@hotmail.com",
            "client_id": "cid",
            "refresh_token": "rt",
        }
        token = encode_outlook_token(payload)
        self.assertTrue(token.startswith("outlook:"))
        self.assertTrue(is_outlook_token(token))
        self.assertFalse(is_outlook_token("plain-jwt"))


class AccountPoolTests(unittest.TestCase):
    def setUp(self):
        reset_pools()
        self.tmp = tempfile.TemporaryDirectory()
        self.accounts = Path(self.tmp.name) / "accounts.txt"
        self.state = Path(self.tmp.name) / "state.json"
        self.accounts.write_text(
            "\n".join(
                [
                    "one@hotmail.com----p1----cid1----rt1",
                    "two@outlook.com----p2----cid2----rt2",
                    "# comment",
                    "bad-line",
                ]
            ),
            encoding="utf-8",
        )

    def tearDown(self):
        reset_pools()
        self.tmp.cleanup()

    def test_load_accounts_file(self):
        rows = load_accounts_file(self.accounts)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["email"], "one@hotmail.com")

    def test_claim_alias_plus_addressing_and_capacity(self):
        pool = OutlookAccountPool(
            self.accounts,
            self.state,
            max_aliases_per_account=2,
        )
        c1 = pool.claim_alias()
        self.assertEqual(c1["alias_email"], "one@hotmail.com")
        self.assertEqual(c1["alias_index"], 0)
        self.assertTrue(is_outlook_token(c1["token"]))

        # One processing alias per main mailbox: next claim uses another account.
        c2 = pool.claim_alias()
        self.assertEqual(c2["main_email"], "two@outlook.com")
        self.assertEqual(c2["alias_email"], "two@outlook.com")

        with self.assertRaises(outlook_mail.OutlookMailError):
            pool.claim_alias()

        self.assertTrue(pool.mark_used(c1["alias_email"]))
        # After releasing account one, its +1 alias becomes available.
        c3 = pool.claim_alias()
        self.assertEqual(c3["alias_email"], "one+1@hotmail.com")

        pool.mark_failed(c2["alias_email"], reason="timeout")
        c4 = pool.claim_alias()
        self.assertEqual(c4["alias_email"], "two@outlook.com")

        pool.mark_used(c3["alias_email"])
        pool.mark_used(c4["alias_email"])
        # second alias on account two
        c5 = pool.claim_alias()
        self.assertEqual(c5["alias_email"], "two+1@outlook.com")
        pool.mark_used(c5["alias_email"])

        with self.assertRaises(outlook_mail.OutlookMailError):
            pool.claim_alias()

    def test_state_persists_refresh_token_update(self):
        pool = OutlookAccountPool(self.accounts, self.state, max_aliases_per_account=1)
        claimed = pool.claim_alias()
        pool.update_refresh_token(claimed["main_email"], "rt-new")
        pool2 = OutlookAccountPool(self.accounts, self.state, max_aliases_per_account=1)
        payload = pool2.resolve_payload(claimed["token"])
        self.assertEqual(payload["refresh_token"], "rt-new")


class OutlookTokenClientTests(unittest.TestCase):
    def setUp(self):
        self.client = OutlookTokenClient()

    @patch("grok_register.outlook_mail.requests.Session.post")
    def test_legacy_token_uses_outlook_api_without_scope_override(self, post):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "access_token": "opaque-outlook-token",
            "refresh_token": "new-rt",
        }
        response.text = ""
        post.return_value = response
        self.client.detect_mail_api = Mock(return_value=("outlook", ""))

        new_rt, access_token, mail_api = self.client.refresh_token("cid", "old-rt")
        self.assertEqual(new_rt, "new-rt")
        self.assertEqual(access_token, "opaque-outlook-token")
        self.assertEqual(mail_api, "outlook")
        # First successful attempt should be without scope override.
        first_data = post.call_args_list[0].kwargs.get("data") or post.call_args_list[0][1].get("data")
        if first_data is None:
            first_data = post.call_args_list[0].args[1] if len(post.call_args_list[0].args) > 1 else post.call_args.kwargs.get("data")
        # requests.post(url, data=data, ...)
        called_data = post.call_args_list[0].kwargs["data"]
        self.assertNotIn("scope", called_data)

    @patch("grok_register.outlook_mail.requests.Session.get")
    def test_reads_verification_code_from_graph(self, get):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "value": [
                {
                    "subject": "ABC-DEF xAI",
                    "from": {
                        "emailAddress": {
                            "name": "xAI",
                            "address": "noreply@x.ai",
                        }
                    },
                    "receivedDateTime": "2099-01-01T00:00:00Z",
                    "bodyPreview": "Your confirmation code",
                    "body": {
                        "contentType": "Text",
                        "content": "ABC-DEF is your confirmation code",
                    },
                }
            ]
        }
        get.return_value = response
        code = self.client._graph_get_code("token")
        self.assertEqual(code, "ABC-DEF")
        self.assertIn("graph.microsoft.com", get.call_args.args[0])

    @patch("grok_register.outlook_mail.requests.Session.get")
    def test_reads_verification_code_from_legacy_outlook(self, get):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "value": [
                {
                    "Subject": "xAI verification",
                    "From": {
                        "EmailAddress": {
                            "Name": "xAI",
                            "Address": "noreply@x.ai",
                        }
                    },
                    "ReceivedDateTime": "2099-01-01T00:00:00Z",
                    "BodyPreview": "xAI code",
                    "Body": {
                        "ContentType": "Text",
                        "Content": "Your xAI verification code: 654321",
                    },
                }
            ]
        }
        get.return_value = response
        code = self.client._outlook_get_code("opaque-outlook-token")
        self.assertEqual(code, "654321")
        self.assertIn("outlook.office.com/api/v2.0", get.call_args.args[0])

    @patch("grok_register.outlook_mail.requests.Session.get")
    def test_detects_legacy_outlook_token_audience(self, get):
        graph_denied = Mock(status_code=403, text="denied")
        graph_denied.json.return_value = {"error": {"code": "InvalidAudience", "message": "no"}}
        outlook_allowed = Mock(status_code=200, text="")
        outlook_allowed.json.return_value = {"value": []}
        get.side_effect = [graph_denied, outlook_allowed]

        mail_api, error = self.client.detect_mail_api("opaque-outlook-token")
        self.assertEqual(mail_api, "outlook")
        self.assertEqual(error, "")

    @patch("grok_register.outlook_mail.requests.Session.post")
    def test_permission_error_when_refresh_and_probe_fail(self, post):
        response = Mock()
        response.status_code = 400
        response.json.return_value = {
            "error": "invalid_grant",
            "error_description": "token expired",
        }
        response.text = "token expired"
        post.return_value = response
        with self.assertRaises(OutlookPermissionError):
            self.client.refresh_token("cid", "bad-rt")


class AppProviderWiringTests(unittest.TestCase):
    def setUp(self):
        from grok_register import app

        self.app = app
        self.original = app.config.copy()
        reset_pools()
        self.tmp = tempfile.TemporaryDirectory()
        self.accounts = Path(self.tmp.name) / "acc.txt"
        self.state = Path(self.tmp.name) / "state.json"
        self.accounts.write_text(
            "user@hotmail.com----pw----cid----rt\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.app.config = self.original
        reset_pools()
        self.tmp.cleanup()

    def test_get_email_and_token_outlook_provider(self):
        self.app.config.update(
            {
                "email_provider": "outlook",
                "outlook_accounts_file": str(self.accounts),
                "outlook_state_file": str(self.state),
                "outlook_max_aliases_per_account": 3,
            }
        )
        email, token = self.app.get_email_and_token()
        self.assertEqual(email, "user@hotmail.com")
        self.assertTrue(is_outlook_token(token))
        self.app.mark_used(email)
        email2, _ = self.app.get_email_and_token()
        self.assertEqual(email2, "user+1@hotmail.com")

    @patch.object(outlook_mail.OutlookAccountPool, "poll_verification_code", return_value="AB1-CD2")
    def test_get_oai_code_routes_to_outlook(self, poll):
        self.app.config.update(
            {
                "email_provider": "outlook",
                "outlook_accounts_file": str(self.accounts),
                "outlook_state_file": str(self.state),
            }
        )
        email, token = self.app.get_email_and_token()
        code = self.app.get_oai_code(token, email, timeout=30, poll_interval=1)
        self.assertEqual(code, "AB1-CD2")
        poll.assert_called_once()


if __name__ == "__main__":
    unittest.main()
