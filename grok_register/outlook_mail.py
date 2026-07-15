"""Outlook / Hotmail mailbox support for Grok registration.

Account file format (one per line, matching grok-register-web):
    email----password----client_id----refresh_token

Flow:
1. Load main mailboxes from the accounts file.
2. Allocate plus-address aliases (user@domain, user+1@domain, ...).
3. Refresh OAuth tokens and read xAI verification codes via:
   - Microsoft Graph / legacy Outlook REST (Mail.Read tokens)
   - IMAP XOAUTH2 (common seller O2 IMAP tokens — IMAP/POP only)
"""

from __future__ import annotations

import email as email_lib
import html as html_module
import imaplib
import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from email.header import decode_header
from pathlib import Path
from typing import Any, Callable

import requests

TOKEN_URL_LIVE = "https://login.live.com/oauth20_token.srf"
TOKEN_URL_MSA = "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
GRAPH_SCOPES = (
    "offline_access "
    "https://graph.microsoft.com/Mail.Read "
    "https://graph.microsoft.com/User.Read"
)
# Common consumer OAuth2 IMAP tokens sold for registration inboxes.
IMAP_SCOPES = "https://outlook.office.com/IMAP.AccessAsUser.All offline_access"
IMAP_HOSTS = (
    "outlook.office365.com",
    "imap-mail.outlook.com",
)

LogFn = Callable[[str], None] | None
CancelFn = Callable[[], bool] | None


class OutlookMailError(Exception):
    """Recoverable mailbox / API error."""


class OutlookPermissionError(OutlookMailError):
    """Token cannot read mail; retrying the same account will not help."""


def _log(log_callback: LogFn, message: str) -> None:
    if log_callback:
        log_callback(message)


def _cancelled(cancel_callback: CancelFn) -> bool:
    try:
        return bool(cancel_callback and cancel_callback())
    except Exception:
        return False


def _sleep(seconds: float, cancel_callback: CancelFn = None) -> None:
    end = time.time() + max(0.0, seconds)
    while time.time() < end:
        if _cancelled(cancel_callback):
            raise OutlookMailError("cancelled while waiting for mail")
        time.sleep(min(0.25, end - time.time()))


def parse_account_line(line: str) -> dict[str, str] | None:
    text = (line or "").strip()
    if not text or text.startswith("#"):
        return None
    parts = text.split("----")
    if len(parts) < 4:
        return None
    email, password, client_id, refresh_token = (
        parts[0].strip(),
        parts[1].strip(),
        parts[2].strip(),
        parts[3].strip(),
    )
    if not email or not client_id or not refresh_token:
        return None
    if "@" not in email:
        return None
    return {
        "email": email,
        "password": password,
        "client_id": client_id,
        "refresh_token": refresh_token,
    }


def load_accounts_file(path: str | Path) -> list[dict[str, str]]:
    p = Path(path)
    if not p.is_file():
        raise OutlookMailError(f"Outlook 账号文件不存在: {p}")
    accounts: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in p.read_text(encoding="utf-8-sig").splitlines():
        item = parse_account_line(raw)
        if not item:
            continue
        key = item["email"].lower()
        if key in seen:
            continue
        seen.add(key)
        accounts.append(item)
    if not accounts:
        raise OutlookMailError(f"Outlook 账号文件无有效行: {p}")
    return accounts


def make_alias_email(main_email: str, alias_index: int) -> str:
    main_email = (main_email or "").strip()
    if alias_index <= 0:
        return main_email
    at = main_email.find("@")
    if at <= 0:
        raise OutlookMailError(f"非法主邮箱: {main_email}")
    return f"{main_email[:at]}+{alias_index}{main_email[at:]}"


def is_xai_mail_signal(subject: str = "", sender: str = "", body: str = "") -> bool:
    """True when the message is likely an xAI/Grok verification mail.

    Seller IMAP inboxes often contain unrelated OpenAI/other codes; do not treat
    every message with the word "code" as an xAI verification mail.
    """
    combined = f"{subject} {sender} {body}".lower()
    strong = (
        "x.ai",
        "xai",
        "grok",
        "noreply@x.ai",
        "accounts.x.ai",
        "mail.x.ai",
    )
    if any(token in combined for token in strong):
        return True
    # Subject forms like "ABC-DEF xAI"
    if re.search(r"\b[A-Z0-9]{3}-[A-Z0-9]{3}\b\s*xai", subject or "", re.I):
        return True
    return False


def extract_code_from_email(body: str, subject: str = "") -> str | None:
    """Extract xAI-style verification codes from subject/body text."""
    text = f"{subject}\n{body or ''}"

    match = re.search(
        r"^([A-Z0-9]{3}-[A-Z0-9]{3})\s+xAI",
        subject or "",
        re.IGNORECASE,
    )
    if match:
        return match.group(1).upper()

    match = re.search(
        r"\b([A-Z0-9]{3}-[A-Z0-9]{3})\b.*confirmation\s*code",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if match:
        return match.group(1).upper()

    # Classic xAI dashed codes (ABC-DEF) — high confidence.
    dashed_patterns = [
        r"code\s+below\s+to\s+validate.*?\n\s*([A-Z0-9]{3}-[A-Z0-9]{3})\s*\n",
        r"\b([A-Z0-9]{3}-[A-Z0-9]{3})\b",
    ]
    for pattern in dashed_patterns:
        match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
        if match:
            return match.group(1).upper()

    # Numeric codes only for mails already identified as xAI/Grok.
    # Avoid pulling ChatGPT / other 6-digit codes from shared seller inboxes.
    if is_xai_mail_signal(subject=subject, body=body):
        digit_patterns = [
            r"(?:verification\s*code|code\s+)[:\s]+(\d{6})",
            r"(?:验证码|代码|确认码)[:\s为]+(\d{6})",
            r"(?:code|验证码)[:\s]+(\d{6})",
            r"\b(\d{6})\b",
        ]
        for pattern in digit_patterns:
            match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
            if match:
                return match.group(1)
    return None


def _mail_api_error(response: requests.Response) -> tuple[str, str]:
    try:
        error = response.json().get("error") or {}
    except (AttributeError, ValueError, TypeError):
        error = {}
    if not isinstance(error, dict):
        error = {}
    code = str(error.get("code") or "").strip()
    message = str(error.get("message") or "").strip()
    if not code and not message:
        message = str(getattr(response, "text", "") or "")[:200].strip()
    return code, message


def _html_to_text(raw_body: str) -> str:
    return re.sub(
        r"\s+",
        " ",
        re.sub(r"<[^>]+>", " ", html_module.unescape(raw_body or "")),
    ).strip()


def _decode_mime_header(value: str | None) -> str:
    if not value:
        return ""
    parts = []
    for chunk, charset in decode_header(value):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(charset or "utf-8", "replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts)


def _extract_email_body(message: email_lib.message.Message) -> str:
    texts: list[str] = []
    if message.is_multipart():
        for part in message.walk():
            ctype = (part.get_content_type() or "").lower()
            disp = str(part.get("Content-Disposition") or "").lower()
            if "attachment" in disp:
                continue
            if ctype not in ("text/plain", "text/html"):
                continue
            try:
                payload = part.get_payload(decode=True) or b""
            except Exception:
                payload = b""
            charset = part.get_content_charset() or "utf-8"
            text = payload.decode(charset, "replace")
            if ctype == "text/html":
                text = _html_to_text(text)
            if text.strip():
                texts.append(text)
    else:
        try:
            payload = message.get_payload(decode=True) or b""
        except Exception:
            payload = b""
        charset = message.get_content_charset() or "utf-8"
        text = payload.decode(charset, "replace")
        if (message.get_content_type() or "").lower() == "text/html":
            text = _html_to_text(text)
        if text.strip():
            texts.append(text)
    return "\n".join(texts)


class OutlookTokenClient:
    """Refresh Microsoft consumer tokens and read verification mail."""

    def __init__(self, session: requests.Session | None = None, proxies: dict | None = None):
        self.session = session or requests.Session()
        self.proxies = proxies or {}

    def refresh_token(
        self,
        client_id: str,
        refresh_token: str,
        *,
        mailbox_email: str | None = None,
    ) -> tuple[str, str, str]:
        """Return (new_refresh_token, access_token, mail_api).

        mail_api is ``graph``, ``outlook``, or ``imap``.
        """
        # Prefer no-scope / IMAP first: seller O2 IMAP tokens commonly only
        # reissue IMAP/POP scopes and reject Graph Mail.Read upgrades.
        endpoints = [
            (TOKEN_URL_LIVE, {}),
            (TOKEN_URL_MSA, {}),
            (TOKEN_URL_LIVE, {"scope": IMAP_SCOPES}),
            (TOKEN_URL_MSA, {"scope": IMAP_SCOPES}),
            (TOKEN_URL_MSA, {"scope": GRAPH_SCOPES}),
            (TOKEN_URL_LIVE, {"scope": GRAPH_SCOPES}),
        ]
        errors: list[str] = []
        current_refresh = refresh_token
        for url, extra in endpoints:
            try:
                data = {
                    "client_id": client_id,
                    "refresh_token": current_refresh,
                    "grant_type": "refresh_token",
                    **extra,
                }
                response = self.session.post(
                    url,
                    data=data,
                    timeout=30,
                    proxies=self.proxies or None,
                )
                try:
                    token_data = response.json()
                except ValueError:
                    token_data = {}
                access_token = token_data.get("access_token")
                if access_token:
                    new_refresh = token_data.get("refresh_token") or current_refresh
                    current_refresh = new_refresh
                    granted_scope = str(token_data.get("scope") or "")
                    mail_api, probe_error = self.detect_mail_api(
                        access_token,
                        mailbox_email=mailbox_email,
                        granted_scope=granted_scope,
                    )
                    if mail_api:
                        return new_refresh, access_token, mail_api
                    if probe_error:
                        errors.append(probe_error)
                    continue

                description = str(
                    token_data.get("error_description")
                    or token_data.get("error")
                    or response.text
                    or "no access token"
                ).strip()
                errors.append(f"HTTP {response.status_code}: {description[:160]}")
            except Exception as exc:
                errors.append(str(exc)[:160])

        detail = " | ".join(errors)
        raise OutlookPermissionError(
            "Microsoft mailbox token refresh failed or access check failed"
            + (f": {detail}" if detail else "")
        )

    def detect_mail_api(
        self,
        access_token: str,
        *,
        mailbox_email: str | None = None,
        granted_scope: str = "",
    ) -> tuple[str | None, str]:
        errors: list[str] = []
        scope_l = (granted_scope or "").lower()
        # IMAP-only tokens never work on Graph/REST; probe IMAP first.
        prefer_imap = "imap.accessasuser.all" in scope_l and "graph.microsoft.com" not in scope_l

        if prefer_imap and mailbox_email:
            ok, err = self._imap_probe(mailbox_email, access_token)
            if ok:
                return "imap", ""
            if err:
                errors.append(err)

        probes = (
            (
                "graph",
                "https://graph.microsoft.com/v1.0/me/messages?$top=1&$select=id",
            ),
            (
                "outlook",
                "https://outlook.office.com/api/v2.0/me/messages?$top=1&$select=Id",
            ),
        )
        for name, url in probes:
            try:
                response = self.session.get(
                    url,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Accept": "application/json",
                    },
                    timeout=30,
                    proxies=self.proxies or None,
                )
            except Exception as exc:
                errors.append(f"{name} probe: {exc}")
                continue
            if response.status_code == 200:
                return name, ""
            code, message = _mail_api_error(response)
            detail = ": ".join(part for part in (code, message) if part)
            errors.append(
                f"{name} probe HTTP {response.status_code}"
                + (f" ({detail})" if detail else "")
            )

        if mailbox_email and not prefer_imap:
            ok, err = self._imap_probe(mailbox_email, access_token)
            if ok:
                return "imap", ""
            if err:
                errors.append(err)

        return None, "; ".join(errors)

    def _imap_probe(self, mailbox_email: str, access_token: str) -> tuple[bool, str]:
        try:
            client = self._imap_connect(mailbox_email, access_token)
            try:
                typ, _ = client.select("INBOX", readonly=True)
                if typ != "OK":
                    return False, f"imap probe SELECT failed: {typ}"
                return True, ""
            finally:
                try:
                    client.logout()
                except Exception:
                    pass
        except Exception as exc:
            return False, f"imap probe: {exc}"

    @staticmethod
    def _xoauth2_auth_string(user: str, access_token: str) -> str:
        # imaplib.authenticate() base64-encodes the callback return value.
        return f"user={user}\x01auth=Bearer {access_token}\x01\x01"

    def _imap_connect(self, mailbox_email: str, access_token: str) -> imaplib.IMAP4_SSL:
        last_error: Exception | None = None
        for host in IMAP_HOSTS:
            try:
                client = imaplib.IMAP4_SSL(host, 993, timeout=40)
                auth = self._xoauth2_auth_string(mailbox_email, access_token)
                typ, _data = client.authenticate("XOAUTH2", lambda _chal, a=auth: a)
                if typ != "OK":
                    raise OutlookMailError(f"IMAP AUTH failed on {host}: {typ}")
                return client
            except Exception as exc:
                last_error = exc
                continue
        raise OutlookMailError(f"IMAP XOAUTH2 connect failed: {last_error}")

    def get_verification_code(
        self,
        access_token: str,
        mail_api: str,
        *,
        recipient: str | None = None,
        mailbox_email: str | None = None,
        lookback_minutes: int = 10,
    ) -> str | None:
        if mail_api == "graph":
            return self._graph_get_code(
                access_token,
                recipient=recipient,
                lookback_minutes=lookback_minutes,
            )
        if mail_api == "imap":
            return self._imap_get_code(
                access_token,
                mailbox_email=mailbox_email or recipient or "",
                lookback_minutes=lookback_minutes,
            )
        return self._outlook_get_code(
            access_token,
            recipient=recipient,
            lookback_minutes=lookback_minutes,
        )

    def _imap_get_code(
        self,
        access_token: str,
        *,
        mailbox_email: str,
        lookback_minutes: int = 10,
    ) -> str | None:
        if not mailbox_email:
            raise OutlookMailError("IMAP requires mailbox email")
        try:
            client = self._imap_connect(mailbox_email, access_token)
        except OutlookMailError:
            raise
        except Exception as exc:
            raise OutlookMailError(f"IMAP connect failed: {exc}") from exc

        try:
            typ, _ = client.select("INBOX", readonly=True)
            if typ != "OK":
                raise OutlookMailError(f"IMAP SELECT INBOX failed: {typ}")

            # Pull recent UIDs; seller inboxes may already contain unrelated mail.
            candidates: list[bytes] = []
            since_day = (
                datetime.now(timezone.utc) - timedelta(minutes=max(lookback_minutes, 30))
            ).strftime("%d-%b-%Y")
            for criteria in (
                f'(SINCE {since_day})',
                "ALL",
            ):
                typ, data = client.search(None, criteria)
                if typ == "OK" and data and data[0]:
                    ids = data[0].split()
                    if ids:
                        candidates = ids[-40:]
                        break

            # Newest first
            for mid in reversed(candidates):
                try:
                    typ, msg_data = client.fetch(mid, "(BODY.PEEK[])")
                except Exception:
                    try:
                        typ, msg_data = client.fetch(mid, "(RFC822)")
                    except Exception:
                        continue
                if typ != "OK" or not msg_data:
                    continue
                raw = b""
                for item in msg_data:
                    if isinstance(item, tuple) and len(item) >= 2 and item[1]:
                        raw = item[1]
                        break
                if not raw:
                    continue
                try:
                    message = email_lib.message_from_bytes(raw)
                except Exception:
                    text = raw.decode("utf-8", "replace")
                    if not is_xai_mail_signal(body=text):
                        continue
                    code = extract_code_from_email(text)
                    if code:
                        return code
                    continue

                subject = _decode_mime_header(message.get("Subject", ""))
                sender = _decode_mime_header(message.get("From", ""))
                body = _extract_email_body(message)
                if not is_xai_mail_signal(subject=subject, sender=sender, body=body):
                    continue
                code = extract_code_from_email(f"{subject}\n{body}", subject)
                if code:
                    return code
            return None
        except OutlookMailError:
            raise
        except Exception as exc:
            raise OutlookMailError(f"IMAP read failed: {exc}") from exc
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def _graph_get_code(
        self,
        access_token: str,
        *,
        recipient: str | None = None,
        lookback_minutes: int = 10,
    ) -> str | None:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=max(1, lookback_minutes))
        url = (
            "https://graph.microsoft.com/v1.0/me/messages"
            "?$top=25"
            "&$select=subject,from,toRecipients,receivedDateTime,bodyPreview,body"
            "&$orderby=receivedDateTime desc"
        )
        response = self.session.get(
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
            timeout=30,
            proxies=self.proxies or None,
        )
        if response.status_code != 200:
            code, message = _mail_api_error(response)
            detail = ": ".join(part for part in (code, message) if part)
            error = (
                f"Microsoft Graph mail failed: HTTP {response.status_code}"
                + (f" ({detail})" if detail else "")
            )
            if response.status_code in (401, 403):
                raise OutlookPermissionError(error)
            raise OutlookMailError(error)

        try:
            messages = response.json().get("value", [])
        except (AttributeError, ValueError, TypeError) as exc:
            raise OutlookMailError(f"Microsoft Graph returned invalid JSON: {exc}") from exc

        want = (recipient or "").strip().lower()
        for message in messages:
            received = message.get("receivedDateTime") or ""
            try:
                received_at = datetime.fromisoformat(received.replace("Z", "+00:00"))
                if received_at < cutoff:
                    continue
            except (TypeError, ValueError):
                pass

            subject = message.get("subject") or ""
            sender_data = message.get("from") or {}
            email_address = (
                sender_data.get("emailAddress") or {}
                if isinstance(sender_data, dict)
                else {}
            )
            sender = (
                f"{email_address.get('name', '')} "
                f"{email_address.get('address', '')}"
            )
            preview = message.get("bodyPreview") or ""
            body_data = message.get("body") or {}
            if not isinstance(body_data, dict):
                body_data = {}
            raw_body = body_data.get("content") or ""
            if (body_data.get("contentType") or "").upper() == "HTML":
                body = _html_to_text(raw_body)
            else:
                body = raw_body

            if want:
                recipients = []
                for item in message.get("toRecipients") or []:
                    addr = ((item or {}).get("emailAddress") or {}).get("address") or ""
                    if addr:
                        recipients.append(str(addr).lower())
                # Plus aliases still land in the main mailbox; match loosely.
                if recipients and want not in recipients and not any(
                    want.split("@")[0].split("+")[0] in r for r in recipients
                ):
                    # Keep scanning: Graph sometimes omits exact alias recipient.
                    pass

            if not is_xai_mail_signal(subject=subject, sender=sender, body=f"{preview}\n{body}"):
                continue
            code = extract_code_from_email(f"{subject}\n{preview}\n{body}", subject)
            if code:
                return code
        return None

    def _outlook_get_code(
        self,
        access_token: str,
        *,
        recipient: str | None = None,
        lookback_minutes: int = 10,
    ) -> str | None:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=max(1, lookback_minutes))
        url = (
            "https://outlook.office.com/api/v2.0/me/messages"
            "?$top=25"
            "&$select=Subject,From,ToRecipients,ReceivedDateTime,BodyPreview,Body"
            "&$orderby=ReceivedDateTime desc"
        )
        response = self.session.get(
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
            timeout=30,
            proxies=self.proxies or None,
        )
        if response.status_code != 200:
            code, message = _mail_api_error(response)
            detail = ": ".join(part for part in (code, message) if part)
            error = (
                f"Outlook REST mail failed: HTTP {response.status_code}"
                + (f" ({detail})" if detail else "")
            )
            if response.status_code in (401, 403):
                raise OutlookPermissionError(error)
            raise OutlookMailError(error)

        try:
            messages = response.json().get("value", [])
        except (AttributeError, ValueError, TypeError) as exc:
            raise OutlookMailError(f"Outlook REST returned invalid JSON: {exc}") from exc

        for message in messages:
            received = message.get("ReceivedDateTime") or ""
            try:
                received_at = datetime.fromisoformat(received.replace("Z", "+00:00"))
                if received_at < cutoff:
                    continue
            except (TypeError, ValueError):
                pass

            subject = message.get("Subject") or ""
            sender_data = message.get("From") or {}
            email_address = (
                sender_data.get("EmailAddress") or {}
                if isinstance(sender_data, dict)
                else {}
            )
            sender = (
                f"{email_address.get('Name', '')} "
                f"{email_address.get('Address', '')}"
            )
            preview = message.get("BodyPreview") or ""
            body_data = message.get("Body") or {}
            if not isinstance(body_data, dict):
                body_data = {}
            raw_body = body_data.get("Content") or ""
            if (body_data.get("ContentType") or "").upper() == "HTML":
                body = _html_to_text(raw_body)
            else:
                body = raw_body

            if not is_xai_mail_signal(subject=subject, sender=sender, body=f"{preview}\n{body}"):
                continue
            code = extract_code_from_email(f"{subject}\n{preview}\n{body}", subject)
            if code:
                return code
        return None


class OutlookAccountPool:
    """Thread-safe plus-alias allocator backed by a local state JSON file."""

    def __init__(
        self,
        accounts_file: str | Path,
        state_file: str | Path | None = None,
        *,
        max_aliases_per_account: int = 5,
        proxies: dict | None = None,
    ):
        self.accounts_file = Path(accounts_file)
        self.state_file = Path(state_file) if state_file else self.accounts_file.with_suffix(
            self.accounts_file.suffix + ".state.json"
        )
        self.max_aliases_per_account = max(1, int(max_aliases_per_account or 5))
        self.proxies = proxies or {}
        self._lock = threading.RLock()
        self._client = OutlookTokenClient(proxies=self.proxies)
        self._accounts: list[dict[str, str]] = []
        self._state: dict[str, Any] = {"accounts": {}, "version": 1}
        self.reload()

    def reload(self) -> None:
        with self._lock:
            self._accounts = load_accounts_file(self.accounts_file)
            self._state = self._load_state()
            # Seed / merge refresh tokens from the accounts file.
            for acc in self._accounts:
                key = acc["email"].lower()
                entry = self._state["accounts"].setdefault(
                    key,
                    {
                        "email": acc["email"],
                        "password": acc.get("password", ""),
                        "client_id": acc["client_id"],
                        "refresh_token": acc["refresh_token"],
                        "aliases": {},
                        "disabled": False,
                        "disable_reason": "",
                    },
                )
                entry["email"] = acc["email"]
                entry["password"] = acc.get("password", "") or entry.get("password", "")
                entry["client_id"] = acc["client_id"] or entry.get("client_id", "")
                # Prefer file refresh token only when state has none.
                if not entry.get("refresh_token"):
                    entry["refresh_token"] = acc["refresh_token"]
                entry.setdefault("aliases", {})
                entry.setdefault("disabled", False)
                entry.setdefault("disable_reason", "")
            self._save_state_unlocked()

    def _load_state(self) -> dict[str, Any]:
        if not self.state_file.is_file():
            return {"accounts": {}, "version": 1}
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                return {"accounts": {}, "version": 1}
            data.setdefault("accounts", {})
            data.setdefault("version", 1)
            if not isinstance(data["accounts"], dict):
                data["accounts"] = {}
            return data
        except Exception:
            return {"accounts": {}, "version": 1}

    def _save_state_unlocked(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(self.state_file.suffix + ".tmp")
        tmp.write_text(
            json.dumps(self._state, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(self.state_file)

    def stats(self) -> dict[str, int]:
        with self._lock:
            total = len(self._accounts)
            disabled = 0
            used_aliases = 0
            ready_capacity = 0
            for acc in self._accounts:
                entry = self._state["accounts"].get(acc["email"].lower(), {})
                if entry.get("disabled"):
                    disabled += 1
                    continue
                aliases = entry.get("aliases") or {}
                used = sum(1 for a in aliases.values() if a.get("status") == "used")
                used_aliases += used
                ready_capacity += max(0, self.max_aliases_per_account - used)
            return {
                "accounts": total,
                "disabled": disabled,
                "used_aliases": used_aliases,
                "ready_capacity": ready_capacity,
                "max_aliases_per_account": self.max_aliases_per_account,
            }

    def _recover_stale_processing_unlocked(self, max_age_sec: int = 900) -> int:
        """Release processing aliases stuck longer than max_age_sec (worker crash safety)."""
        recovered = 0
        now = datetime.now(timezone.utc)
        for entry in self._state.get("accounts", {}).values():
            aliases = entry.get("aliases") or {}
            for idx, meta in list(aliases.items()):
                if meta.get("status") != "processing":
                    continue
                claimed_at = meta.get("claimed_at") or ""
                try:
                    claimed_dt = datetime.fromisoformat(claimed_at)
                    if claimed_dt.tzinfo is None:
                        claimed_dt = claimed_dt.replace(tzinfo=timezone.utc)
                    age = (now - claimed_dt).total_seconds()
                except Exception:
                    age = max_age_sec + 1
                if age >= max_age_sec:
                    meta["status"] = "ready"
                    meta["error"] = "stale processing claim recovered"
                    aliases[idx] = meta
                    recovered += 1
        if recovered:
            self._save_state_unlocked()
        return recovered

    def claim_alias(self) -> dict[str, Any]:
        """Allocate next free plus-address alias.

        Returns dict with alias_email / main_email / client_id / refresh_token / token_payload.
        """
        with self._lock:
            self._recover_stale_processing_unlocked()
            for acc in self._accounts:
                key = acc["email"].lower()
                entry = self._state["accounts"].get(key)
                if not entry or entry.get("disabled"):
                    continue
                aliases = entry.setdefault("aliases", {})
                # Only one concurrent registration per main mailbox — codes share inbox.
                if any(
                    meta.get("status") == "processing"
                    for meta in aliases.values()
                ):
                    continue
                used = {
                    int(idx)
                    for idx, meta in aliases.items()
                    if str(idx).isdigit() and meta.get("status") in ("used", "processing")
                }
                # Prefer reusing ready/failed aliases that are not permanently used.
                reusable = sorted(
                    int(idx)
                    for idx, meta in aliases.items()
                    if str(idx).isdigit()
                    and meta.get("status") in ("ready", "failed")
                    and int(idx) < self.max_aliases_per_account
                )
                chosen_index = None
                if reusable:
                    chosen_index = reusable[0]
                else:
                    for idx in range(self.max_aliases_per_account):
                        if idx not in used:
                            chosen_index = idx
                            break
                if chosen_index is None:
                    continue

                alias_email = make_alias_email(entry["email"], chosen_index)
                aliases[str(chosen_index)] = {
                    "alias_email": alias_email,
                    "status": "processing",
                    "claimed_at": datetime.now(timezone.utc).isoformat(),
                    "error": "",
                }
                self._save_state_unlocked()
                payload = {
                    "provider": "outlook",
                    "main_email": entry["email"],
                    "alias_email": alias_email,
                    "alias_index": chosen_index,
                    "client_id": entry["client_id"],
                    "refresh_token": entry["refresh_token"],
                    "password": entry.get("password", ""),
                }
                return {
                    "alias_email": alias_email,
                    "main_email": entry["email"],
                    "alias_index": chosen_index,
                    "client_id": entry["client_id"],
                    "refresh_token": entry["refresh_token"],
                    "password": entry.get("password", ""),
                    "token_payload": payload,
                    "token": encode_outlook_token(payload),
                }
            raise OutlookMailError(
                "没有可用的 Outlook/Hotmail 别名容量（全部 used/disabled 或达 max_aliases）"
            )

    def _find_alias_entry(self, email: str) -> tuple[str, str, dict] | None:
        want = (email or "").strip().lower()
        if not want:
            return None
        for key, entry in self._state.get("accounts", {}).items():
            aliases = entry.get("aliases") or {}
            for idx, meta in aliases.items():
                if str(meta.get("alias_email", "")).lower() == want:
                    return key, str(idx), meta
            if str(entry.get("email", "")).lower() == want:
                # Bare main email maps to index 0 if present.
                if "0" in aliases:
                    return key, "0", aliases["0"]
        return None

    def mark_used(self, email: str) -> bool:
        with self._lock:
            found = self._find_alias_entry(email)
            if not found:
                return False
            key, idx, meta = found
            meta["status"] = "used"
            meta["used_at"] = datetime.now(timezone.utc).isoformat()
            meta["error"] = ""
            self._state["accounts"][key]["aliases"][idx] = meta
            self._save_state_unlocked()
            return True

    def mark_failed(self, email: str, reason: str = "") -> bool:
        with self._lock:
            found = self._find_alias_entry(email)
            if not found:
                return False
            key, idx, meta = found
            # Keep capacity: failed aliases become ready again for a later try.
            meta["status"] = "ready"
            meta["error"] = (reason or "")[:200]
            meta["failed_at"] = datetime.now(timezone.utc).isoformat()
            self._state["accounts"][key]["aliases"][idx] = meta
            self._save_state_unlocked()
            return True

    def release(self, email: str) -> bool:
        """Release a processing claim without consuming capacity."""
        return self.mark_failed(email, reason="released")

    def update_refresh_token(self, main_email: str, new_refresh_token: str) -> None:
        with self._lock:
            key = (main_email or "").strip().lower()
            entry = self._state["accounts"].get(key)
            if not entry:
                return
            if new_refresh_token and new_refresh_token != entry.get("refresh_token"):
                entry["refresh_token"] = new_refresh_token
                self._save_state_unlocked()

    def disable_account(self, main_email: str, reason: str = "") -> None:
        with self._lock:
            key = (main_email or "").strip().lower()
            entry = self._state["accounts"].get(key)
            if not entry:
                # Allow callers to pass an alias address.
                found = self._find_alias_entry(main_email)
                if found:
                    key = found[0]
                    entry = self._state["accounts"].get(key)
            if not entry:
                return
            entry["disabled"] = True
            entry["disable_reason"] = (reason or "")[:200]
            # Free any processing aliases on this mailbox.
            for idx, meta in list((entry.get("aliases") or {}).items()):
                if meta.get("status") == "processing":
                    meta["status"] = "ready"
                    meta["error"] = (reason or "")[:200]
                    entry["aliases"][idx] = meta
            self._save_state_unlocked()

    def resolve_payload(self, token_or_payload: Any) -> dict[str, Any]:
        payload = decode_outlook_token(token_or_payload)
        if not payload:
            raise OutlookMailError("无效的 Outlook token payload")
        # Always prefer the latest refresh_token from state.
        main = str(payload.get("main_email") or "").strip()
        with self._lock:
            entry = self._state["accounts"].get(main.lower())
            if entry:
                payload["refresh_token"] = entry.get("refresh_token") or payload.get(
                    "refresh_token"
                )
                payload["client_id"] = entry.get("client_id") or payload.get("client_id")
        return payload

    def poll_verification_code(
        self,
        token_or_payload: Any,
        *,
        timeout: float = 180,
        poll_interval: float = 3,
        initial_delay: float = 8,
        log_callback: LogFn = None,
        cancel_callback: CancelFn = None,
    ) -> str:
        payload = self.resolve_payload(token_or_payload)
        main_email = str(payload.get("main_email") or "")
        alias_email = str(payload.get("alias_email") or main_email)
        client_id = str(payload.get("client_id") or "")
        refresh_token = str(payload.get("refresh_token") or "")
        if not client_id or not refresh_token:
            raise OutlookMailError(f"Outlook 凭据不完整: {alias_email}")

        _log(log_callback, f"[*] Outlook 刷新邮箱 token: {main_email}")
        try:
            new_refresh, access_token, mail_api = self._client.refresh_token(
                client_id,
                refresh_token,
                mailbox_email=main_email,
            )
        except OutlookPermissionError as exc:
            self.disable_account(main_email, reason=str(exc))
            raise
        self.update_refresh_token(main_email, new_refresh)
        _log(log_callback, f"[*] Outlook 邮件 API: {mail_api} | 别名: {alias_email}")

        if initial_delay > 0:
            _sleep(initial_delay, cancel_callback)

        deadline = time.time() + max(15.0, float(timeout))
        last_error: Exception | None = None
        while time.time() < deadline:
            if _cancelled(cancel_callback):
                raise OutlookMailError("cancelled while polling outlook mail")
            try:
                code = self._client.get_verification_code(
                    access_token,
                    mail_api,
                    recipient=alias_email,
                    mailbox_email=main_email,
                )
                if code:
                    _log(log_callback, f"[*] 从 Outlook 邮件提取验证码: {code}")
                    return code
            except OutlookPermissionError:
                raise
            except OutlookMailError as exc:
                last_error = exc
                _log(log_callback, f"[Debug] Outlook 拉信失败: {exc}")
            _sleep(poll_interval, cancel_callback)

        detail = f"; last error: {last_error}" if last_error else ""
        raise OutlookMailError(
            f"在 {int(timeout)}s 内未收到 Outlook 验证码邮件 ({alias_email}){detail}"
        )


def encode_outlook_token(payload: dict[str, Any]) -> str:
    data = dict(payload or {})
    data["provider"] = "outlook"
    return "outlook:" + json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def decode_outlook_token(token_or_payload: Any) -> dict[str, Any] | None:
    if isinstance(token_or_payload, dict):
        if str(token_or_payload.get("provider") or "").lower() == "outlook":
            return dict(token_or_payload)
        return None
    text = str(token_or_payload or "").strip()
    if not text:
        return None
    if text.startswith("outlook:"):
        text = text[len("outlook:") :]
    try:
        data = json.loads(text)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    if str(data.get("provider") or "").lower() != "outlook":
        return None
    return data


def is_outlook_token(token_or_payload: Any) -> bool:
    return decode_outlook_token(token_or_payload) is not None


# Module-level pool cache keyed by (accounts_file, state_file, max_aliases)
_pool_lock = threading.Lock()
_pools: dict[tuple[str, str, int], OutlookAccountPool] = {}


def get_pool(
    accounts_file: str | Path,
    state_file: str | Path | None = None,
    *,
    max_aliases_per_account: int = 5,
    proxies: dict | None = None,
    force_reload: bool = False,
) -> OutlookAccountPool:
    accounts_path = str(Path(accounts_file).resolve())
    if state_file:
        state_path = str(Path(state_file).resolve())
    else:
        state_path = str(Path(accounts_path + ".state.json").resolve())
    key = (accounts_path, state_path, int(max_aliases_per_account or 5))
    with _pool_lock:
        pool = _pools.get(key)
        if pool is None:
            pool = OutlookAccountPool(
                accounts_path,
                state_path,
                max_aliases_per_account=max_aliases_per_account,
                proxies=proxies,
            )
            _pools[key] = pool
        else:
            if proxies is not None:
                pool.proxies = proxies
                pool._client.proxies = proxies
            if force_reload:
                pool.max_aliases_per_account = max(1, int(max_aliases_per_account or 5))
                pool.reload()
        return pool


def reset_pools() -> None:
    with _pool_lock:
        _pools.clear()
