#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Grok 注册机 - TTK GUI 版本
整合 DrissionPage_example.py, openai_register.py, batch_open_nsfw.py
"""

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import threading
import datetime
import time
import os
import sys
import gc
import queue
import secrets
import struct
import random
import re
import string
import json
import traceback
from pathlib import Path

os.environ.setdefault("TK_SILENCE_DEPRECATION", "1")

# Windows PowerShell / cmd may run Python with a legacy GBK stdout/stderr
# encoding.  The target pages sometimes contain private-use icon glyphs
# (for example "\ue1be") in button text.  If those strings are included in a
# debug log, a plain print() can raise:
#   UnicodeEncodeError: 'gbk' codec can't encode character ...
# Keep console logging non-fatal and prefer UTF-8 with replacement.
for _stream_name in ("stdout", "stderr"):
    _stream = getattr(sys, _stream_name, None)
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def safe_print(*args, **kwargs):
    """Print without letting terminal encoding errors abort registration."""
    try:
        print(*args, **kwargs)
    except UnicodeEncodeError:
        sep = kwargs.get("sep", " ")
        end = kwargs.get("end", "\n")
        text = sep.join(str(arg) for arg in args)
        stream = kwargs.get("file") or sys.stdout
        try:
            stream.write(text.encode("utf-8", "replace").decode("utf-8", "replace") + end)
            if kwargs.get("flush"):
                stream.flush()
        except Exception:
            # Last-resort ASCII fallback; logging must never break the flow.
            stream.write(text.encode("ascii", "replace").decode("ascii") + end)
            if kwargs.get("flush"):
                stream.flush()

from DrissionPage import Chromium, ChromiumOptions
from DrissionPage.errors import PageDisconnectedError
from curl_cffi import requests as curl_requests
import requests as std_requests


from grok_register.paths import PROJECT_ROOT, CONFIG_FILE as _CONFIG_PATH, CRASH_LOG_FILE as _CRASH_PATH, OUTPUT_DIR, TURNSTILE_DIR, TOKEN_JSON, ensure_output_dir
CONFIG_FILE = str(_CONFIG_PATH)
CRASH_LOG_FILE = str(_CRASH_PATH)


def write_crash_log(title, exc_type=None, exc_value=None, exc_tb=None):
    try:
        with open(CRASH_LOG_FILE, "a", encoding="utf-8") as f:
            f.write("\n" + "=" * 80 + "\n")
            f.write(f"{datetime.datetime.now().isoformat()} {title}\n")
            if exc_type is not None:
                traceback.print_exception(exc_type, exc_value, exc_tb, file=f)
    except Exception:
        pass


def _global_excepthook(exc_type, exc_value, exc_tb):
    write_crash_log("UNHANDLED", exc_type, exc_value, exc_tb)
    try:
        sys.__excepthook__(exc_type, exc_value, exc_tb)
    except Exception:
        pass


sys.excepthook = _global_excepthook
if hasattr(threading, "excepthook"):
    def _thread_excepthook(args):
        write_crash_log(f"THREAD {getattr(args.thread, 'name', '')}", args.exc_type, args.exc_value, args.exc_traceback)
    threading.excepthook = _thread_excepthook
MEMORY_CLEANUP_INTERVAL = 5

UI_BG = "#242424"
UI_PANEL_BG = "#2b2b2b"
UI_FG = "#f2f2f2"
UI_MUTED_FG = "#b8b8b8"
UI_ENTRY_BG = "#333333"
UI_BUTTON_BG = "#3a3a3a"
UI_ACTIVE_BG = "#4a6078"

DEFAULT_CONFIG = {
    "duckmail_api_key": "",
    "cloudflare_api_base": "",
    "cloudflare_api_key": "",
    "cloudflare_auth_mode": "none",
    "cloudflare_path_domains": "/api/domains",
    "cloudflare_path_accounts": "/api/new_address",
    "cloudflare_path_token": "/api/token",
    "cloudflare_path_messages": "/api/mails",
    "proxy": "http://127.0.0.1:7890",
    "enable_nsfw": True,
    "browser_age_gate": True,
    "age_gate_birth_year": 2000,
    "age_gate_message": "你好",
    "age_gate_timeout_sec": 45,
    "register_count": 1,
    "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36",
    "grok2api_auto_add_local": True,
    "grok2api_local_token_file": "",
    "grok2api_pool_name": "ssoBasic",
    "grok2api_auto_add_remote": False,
    "grok2api_remote_base": "",
    "grok2api_remote_app_key": "",
    "grok2api_remote_username": "admin",
    "yyds_preferred_domains": "",
    "yyds_blocked_domains": "",
    "yyds_domain_selection": "random",
    # duckmail | yyds | cloudflare | outlook
    "email_provider": "duckmail",
    # Outlook/Hotmail: email----password----client_id----refresh_token
    "outlook_accounts_file": "./output/outlook_accounts.txt",
    "outlook_state_file": "./output/outlook_accounts.state.json",
    "outlook_max_aliases_per_account": 5,
    "outlook_code_initial_delay_sec": 8,
    "email_local_part_mode": "random",
    "max_mail_retry": 3,
    "code_poll_timeout": 60,
    "code_poll_interval": 3,
    "register_threads": 1,
    "thread_start_interval": 0.8,
    "cpa_export_enabled": True,
    "api_reverse_tools": "",
    "cpa_auth_dir": "./output/cpa_auths",
    "cpa_copy_to_hotload": False,
    "cpa_hotload_dir": "",
    "cpa_base_url": "https://cli-chat-proxy.grok.com/v1",
    "cpa_proxy": "",
    "cpa_headless": False,
    "cpa_force_standalone": True,
    "cpa_mint_timeout_sec": 300,
    "cpa_mint_required": False,
    "cpa_probe_after_write": True,
    "cpa_probe_chat": False,
    "cpa_mint_cookie_inject": True,
    "cpa_mint_browser_reuse": True,
    "cpa_mint_browser_recycle_every": 15,
    "sub2api_export_enabled": True,
    "sub2api_export_dir": "./output/sub2api_exports",
    "sub2api_combined_file": "./output/sub2api_exports/sub2api-accounts.json",
    "cpa_cloud_upload_enabled": False,
    "cpa_cloud_api_base": "",
    "cpa_cloud_management_key": "",
    "cpa_cloud_upload_timeout": 30,
    "cpa_cloud_upload_retries": 3,
}

config = DEFAULT_CONFIG.copy()
_cf_domain_index = 0
_yyds_runtime_blocked_domains = set()


class RegistrationCancelled(Exception):
    pass


class AccountRetryNeeded(Exception):
    pass


class EmailDomainRejected(Exception):
    pass


def split_config_list(value):
    return [x.strip().lower() for x in str(value or "").replace(";", ",").split(",") if x.strip()]


def email_domain(address):
    text = str(address or "").strip().lower()
    return text.rsplit("@", 1)[-1] if "@" in text else ""


def config_int(name, default, minimum=None, maximum=None):
    try:
        value = int(config.get(name, default) or default)
    except Exception:
        value = int(default)
    if minimum is not None:
        value = max(int(minimum), value)
    if maximum is not None:
        value = min(int(maximum), value)
    return value


def get_max_mail_retry():
    return config_int("max_mail_retry", 3, minimum=1, maximum=20)


def get_code_poll_timeout():
    return config_int("code_poll_timeout", 60, minimum=15, maximum=300)


def get_code_poll_interval():
    return config_int("code_poll_interval", 3, minimum=1, maximum=30)


def load_config():
    global config
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8-sig") as f:
                loaded = json.load(f)
            config = {**DEFAULT_CONFIG, **loaded}
        except Exception as e:
            safe_print(f"[!] 读取配置失败，已回退默认配置: {e}")
            config = DEFAULT_CONFIG.copy()
    return config


def save_config():
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=4, ensure_ascii=False)
    except Exception as e:
        safe_print(f"保存配置失败: {e}")


def ensure_stable_python_runtime():
    if sys.version_info < (3, 14) or os.environ.get("DPE_REEXEC_DONE") == "1":
        return

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        os.path.join(local_app_data, "Programs", "Python", "Python312", "python.exe"),
        os.path.join(local_app_data, "Programs", "Python", "Python313", "python.exe"),
    ]

    current_python = os.path.normcase(os.path.abspath(sys.executable))
    for candidate in candidates:
        if not os.path.isfile(candidate):
            continue
        if os.path.normcase(os.path.abspath(candidate)) == current_python:
            return

        safe_print(
            f"[*] 检测到 Python {sys.version.split()[0]}，自动切换到更稳定的解释器: {candidate}"
        )
        env = os.environ.copy()
        env["DPE_REEXEC_DONE"] = "1"
        os.execve(candidate, [candidate, os.path.abspath(__file__), *sys.argv[1:]], env)


def warn_runtime_compatibility():
    if sys.version_info >= (3, 14):
        safe_print(
            "[提示] 当前 Python 为 3.14+；若出现 Mail.tm TLS 异常，建议改用 Python 3.12 或 3.13。"
        )


if __name__ == "__main__":
    ensure_stable_python_runtime()
    warn_runtime_compatibility()

load_config()

EXTENSION_PATH = os.path.abspath(
    str(TURNSTILE_DIR)
)


DUCKMAIL_API_BASE = "https://api.duckmail.sbs"


def get_configured_proxy():
    return str(config.get("proxy", "") or "").strip()


def get_proxies():
    proxy = get_configured_proxy()
    if proxy:
        return {"http": proxy, "https": proxy}
    return {}


def get_duckmail_api_key():
    return config.get("duckmail_api_key", "")


def get_cloudflare_api_base():
    return str(config.get("cloudflare_api_base", "") or "").rstrip("/")


def get_cloudflare_api_key():
    return config.get("cloudflare_api_key", "")


def get_cloudflare_auth_mode():
    return str(config.get("cloudflare_auth_mode", "none") or "none").lower()


def get_cloudflare_path(key, default_path):
    raw = str(config.get(key, default_path) or default_path).strip()
    if not raw.startswith("/"):
        raw = "/" + raw
    return raw


def cloudflare_build_headers(content_type=False):
    headers = {"Content-Type": "application/json"} if content_type else {}
    key = get_cloudflare_api_key()
    mode = get_cloudflare_auth_mode()
    if key:
        if mode == "x-api-key":
            headers["X-API-Key"] = key
        elif mode == "x-admin-auth":
            headers["x-admin-auth"] = key
        elif mode != "none":
            headers["Authorization"] = f"Bearer {key}"
    return headers


def cloudflare_apply_auth_params(params=None):
    merged = dict(params or {})
    key = get_cloudflare_api_key()
    mode = get_cloudflare_auth_mode()
    if key and mode == "query-key":
        merged["key"] = key
    return merged


def cloudflare_next_default_domain():
    """按配置轮换选择 Cloudflare 临时邮箱域名。"""
    global _cf_domain_index
    domains = [x.strip() for x in str(config.get("defaultDomains", "") or "").split(",") if x.strip()]
    if not domains:
        return ""
    domain = domains[_cf_domain_index % len(domains)]
    _cf_domain_index += 1
    return domain


def cloudflare_is_admin_create_path(path):
    """判断当前创建邮箱路径是否为 cloudflare_temp_email 管理员创建接口。"""
    return str(path or "").rstrip("/").lower() == "/admin/new_address"


def _pick_list_payload(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        if isinstance(data.get("results"), list):
            return data.get("results")
        if isinstance(data.get("hydra:member"), list):
            return data.get("hydra:member")
        if isinstance(data.get("data"), list):
            return data.get("data")
        if isinstance(data.get("messages"), list):
            return data.get("messages")
        if isinstance(data.get("data"), dict):
            nested = data.get("data")
            if isinstance(nested.get("messages"), list):
                return nested.get("messages")
    return []


def cloudflare_create_temp_address(api_base):
    """适配 cloudflare_temp_email 新建地址接口并兼容 admin 创建模式。"""
    path = get_cloudflare_path("cloudflare_path_accounts", "/api/new_address")
    url = f"{api_base}{path}"
    domain = cloudflare_next_default_domain()
    is_admin_create = cloudflare_is_admin_create_path(path)
    if is_admin_create:
        # Random local-part only — do not hardcode provider-looking suffixes (e.g. gmail).
        payload = {"name": generate_email_local_part(), "enablePrefix": False}
        if domain:
            payload["domain"] = domain
        headers = cloudflare_build_headers(content_type=True)
    else:
        payload = {}
        if domain:
            payload["domain"] = domain
        headers = {"Content-Type": "application/json"}
    resp = http_post(url, json=payload, headers=headers)
    resp.raise_for_status()
    try:
        data = resp.json()
    except Exception:
        raise Exception(f"Cloudflare {path} 返回非JSON: {resp.text[:300]}")
    address = data.get("address")
    jwt = data.get("jwt")
    if not address or not jwt:
        raise Exception(f"Cloudflare {path} 缺少 address/jwt: {data}")
    return address, jwt


def get_user_agent():
    return config.get(
        "user_agent",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36",
    )


def resolve_grok2api_local_token_file():
    configured = str(config.get("grok2api_local_token_file", "") or "").strip()
    if configured:
        return configured
    return str(TOKEN_JSON)


def _normalize_sso_token(raw_token):
    token = str(raw_token or "").strip()
    if token.startswith("sso="):
        token = token[4:]
    return token


def add_token_to_grok2api_local_pool(raw_token, email="", log_callback=None):
    token = _normalize_sso_token(raw_token)
    if not token:
        return False
    token_file = resolve_grok2api_local_token_file()
    pool_name = str(config.get("grok2api_pool_name", "ssoBasic") or "ssoBasic").strip()
    if not pool_name:
        pool_name = "ssoBasic"
    os.makedirs(os.path.dirname(token_file), exist_ok=True)
    data = {}
    if os.path.exists(token_file):
        try:
            with open(token_file, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
        except Exception:
            data = {}
    if not isinstance(data, dict):
        data = {}
    pool = data.get(pool_name)
    if not isinstance(pool, list):
        pool = []
    existing = set()
    for item in pool:
        if isinstance(item, str):
            existing.add(_normalize_sso_token(item))
        elif isinstance(item, dict):
            existing.add(_normalize_sso_token(item.get("token", "")))
    if token in existing:
        if log_callback:
            log_callback(f"[*] grok2api 本地池已存在 token: {pool_name}")
        return True
    entry = {"token": token, "tags": ["auto-register"], "note": email}
    pool.append(entry)
    data[pool_name] = pool
    with open(token_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    if log_callback:
        log_callback(f"[+] 已写入 grok2api 本地池: {pool_name} ({token_file})")
    return True


def get_grok2api_remote_api_bases(base):
    """生成 grok2api 旧版管理 API 候选根路径。

    参数:
      - base str: 用户配置的 grok2api 远端地址

    返回:
      - list[str]: 依次尝试的管理 API 根路径
    """
    normalized = str(base or "").strip().rstrip("/")
    if not normalized:
        return []
    lower = normalized.lower()
    candidates = [normalized]
    if lower.endswith("/admin/api"):
        return candidates
    if lower.endswith("/admin"):
        candidates.append(f"{normalized}/api")
    else:
        candidates.append(f"{normalized}/admin/api")
    seen = set()
    unique = []
    for item in candidates:
        if item not in seen:
            unique.append(item)
            seen.add(item)
    return unique


def _normalize_grok2api_site_base(base):
    """Normalize grok2api site root (strip trailing /admin[/api])."""
    normalized = str(base or "").strip().rstrip("/")
    if not normalized:
        return ""
    lower = normalized.lower()
    if lower.endswith("/admin/api"):
        return normalized[: -len("/admin/api")].rstrip("/")
    if lower.endswith("/admin"):
        return normalized[: -len("/admin")].rstrip("/")
    if lower.endswith("/api/admin/v1"):
        return normalized[: -len("/api/admin/v1")].rstrip("/")
    return normalized


def _parse_sse_json_events(text):
    """Parse text/event-stream body into [(event, data_obj_or_str), ...]."""
    events = []
    event_name = "message"
    data_lines = []
    for raw_line in str(text or "").splitlines():
        line = raw_line.rstrip("\r")
        if not line:
            if data_lines:
                payload = "\n".join(data_lines)
                try:
                    parsed = json.loads(payload)
                except Exception:
                    parsed = payload
                events.append((event_name or "message", parsed))
            event_name = "message"
            data_lines = []
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            event_name = line[6:].strip() or "message"
            continue
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
            continue
    if data_lines:
        payload = "\n".join(data_lines)
        try:
            parsed = json.loads(payload)
        except Exception:
            parsed = payload
        events.append((event_name or "message", parsed))
    return events


_GROK2API_ADMIN_AUTH_CACHE = {
    "base": "",
    "username": "",
    "password": "",
    "access_token": "",
    "expires_at": 0.0,
}
_GROK2API_ADMIN_AUTH_LOCK = threading.Lock()


def _grok2api_remote_username():
    return str(config.get("grok2api_remote_username", "admin") or "admin").strip() or "admin"


def login_grok2api_admin(base, username, password, *, force=False, log_callback=None):
    """Login new grok2api admin API and return access token."""
    site = _normalize_grok2api_site_base(base)
    user = str(username or "admin").strip() or "admin"
    pwd = str(password or "").strip()
    if not site or not pwd:
        raise RuntimeError("grok2api 远端 base/password 为空")

    now = time.time()
    with _GROK2API_ADMIN_AUTH_LOCK:
        cache = _GROK2API_ADMIN_AUTH_CACHE
        if (
            not force
            and cache.get("access_token")
            and cache.get("base") == site
            and cache.get("username") == user
            and cache.get("password") == pwd
            and float(cache.get("expires_at") or 0) > now + 30
        ):
            return cache["access_token"]

    endpoint = f"{site}/api/admin/v1/auth/login"
    resp = http_post(
        endpoint,
        headers={"Content-Type": "application/json"},
        json={"username": user, "password": pwd},
        timeout=20,
        proxies={},
    )
    if resp.status_code >= 400:
        preview = ""
        try:
            preview = resp.text[:200]
        except Exception:
            preview = ""
        raise RuntimeError(f"grok2api 管理登录失败 HTTP {resp.status_code}: {preview}")
    try:
        payload = resp.json()
    except Exception as exc:
        raise RuntimeError(f"grok2api 管理登录响应非 JSON: {exc}") from exc
    data = payload.get("data") if isinstance(payload, dict) else None
    tokens = data.get("tokens") if isinstance(data, dict) else None
    access = ""
    expires_at = now + 600
    if isinstance(tokens, dict):
        access = str(tokens.get("accessToken") or tokens.get("access_token") or "").strip()
        exp_raw = tokens.get("accessTokenExpiresAt") or tokens.get("expiresAt") or ""
        if exp_raw:
            try:
                # 2026-07-13T09:xx:xxZ / with fractional seconds
                exp_txt = str(exp_raw).replace("Z", "+00:00")
                expires_at = datetime.datetime.fromisoformat(exp_txt).timestamp()
            except Exception:
                expires_at = now + 600
    if not access and isinstance(data, dict):
        access = str(data.get("accessToken") or data.get("token") or "").strip()
    if not access:
        raise RuntimeError(f"grok2api 管理登录未返回 accessToken: {str(payload)[:200]}")

    with _GROK2API_ADMIN_AUTH_LOCK:
        _GROK2API_ADMIN_AUTH_CACHE.update(
            {
                "base": site,
                "username": user,
                "password": pwd,
                "access_token": access,
                "expires_at": float(expires_at or (now + 600)),
            }
        )
    if log_callback:
        log_callback(f"[*] grok2api 管理登录成功: {user}@{site}")
    return access


def add_token_to_grok2api_remote_pool_v2(raw_token, email="", log_callback=None):
    """New grok2api (Go/React): admin JWT + multipart /accounts/web/import."""
    token = _normalize_sso_token(raw_token)
    if not token:
        return False
    base = str(config.get("grok2api_remote_base", "") or "").strip()
    password = str(config.get("grok2api_remote_app_key", "") or "").strip()
    username = _grok2api_remote_username()
    site = _normalize_grok2api_site_base(base)
    if not site or not password:
        raise RuntimeError("grok2api 远端未配置 base/app_key")

    access = login_grok2api_admin(site, username, password, log_callback=log_callback)
    endpoint = f"{site}/api/admin/v1/accounts/web/import"
    filename = f"{(email or 'sso').replace('/', '_')}.txt"
    file_body = (token + "\n").encode("utf-8")

    def _do_import(access_token):
        headers = {"Authorization": f"Bearer {access_token}"}
        files = {"file": (filename, file_body, "text/plain")}
        return std_requests.post(endpoint, headers=headers, files=files, timeout=60)

    resp = _do_import(access)
    if resp.status_code in (401, 403):
        access = login_grok2api_admin(
            site, username, password, force=True, log_callback=log_callback
        )
        resp = _do_import(access)
    if resp.status_code >= 400:
        preview = ""
        try:
            preview = resp.text[:240]
        except Exception:
            preview = ""
        raise RuntimeError(f"web/import HTTP {resp.status_code}: {preview}")

    events = _parse_sse_json_events(resp.text)
    complete = None
    errors = []
    for event_name, data in events:
        if event_name == "error":
            if isinstance(data, dict):
                errors.append(str(data.get("message") or data.get("code") or data))
            else:
                errors.append(str(data))
        elif event_name == "complete":
            complete = data
    if errors:
        raise RuntimeError(f"web/import error: {'; '.join(errors)}")
    if complete is None:
        # Some gateways may return plain JSON success.
        try:
            payload = resp.json()
        except Exception:
            payload = None
        if isinstance(payload, dict) and (
            payload.get("created") is not None or payload.get("data") is not None
        ):
            complete = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        else:
            raise RuntimeError(f"web/import 未返回 complete 事件: {resp.text[:240]}")

    created = 0
    updated = 0
    if isinstance(complete, dict):
        try:
            created = int(complete.get("created") or 0)
        except Exception:
            created = 0
        try:
            updated = int(complete.get("updated") or 0)
        except Exception:
            updated = 0
    if log_callback:
        note = f" created={created} updated={updated}" if isinstance(complete, dict) else ""
        who = email or "sso"
        log_callback(f"[+] 已写入 grok2api 远端(新版 web): {who} ({endpoint}){note}")
    return True


def add_token_to_grok2api_remote_pool_legacy(raw_token, email="", log_callback=None):
    """Legacy Python grok2api: /tokens/add?app_key=... and full /tokens save."""
    token = _normalize_sso_token(raw_token)
    if not token:
        return False
    base = str(config.get("grok2api_remote_base", "") or "").strip().rstrip("/")
    app_key = str(config.get("grok2api_remote_app_key", "") or "").strip()
    pool_name = str(config.get("grok2api_pool_name", "ssoBasic") or "ssoBasic").strip() or "ssoBasic"
    if not base or not app_key:
        raise RuntimeError("grok2api 远端未配置 base/app_key")
    headers = {"Content-Type": "application/json"}
    query = {"app_key": app_key}
    pool_map = {"ssoBasic": "basic", "ssoSuper": "super"}
    remote_pool = pool_map.get(pool_name, "basic")
    api_bases = get_grok2api_remote_api_bases(base)
    add_errors = []
    add_payload = {"tokens": [token], "pool": remote_pool, "tags": ["auto-register"]}
    for api_base in api_bases:
        endpoint = f"{api_base}/tokens/add"
        try:
            resp_add = http_post(
                endpoint,
                headers=headers,
                params=query,
                json=add_payload,
                timeout=30,
                proxies={},
            )
            if resp_add.status_code >= 400:
                raise RuntimeError(f"HTTP Error {resp_add.status_code}: {getattr(resp_add, 'reason', '')}")
            # SPA HTML fallback pages often return 200; require non-HTML body.
            content_type = str(resp_add.headers.get("content-type") or "").lower()
            body_preview = ""
            try:
                body_preview = (resp_add.text or "")[:32].lstrip().lower()
            except Exception:
                body_preview = ""
            if "text/html" in content_type or body_preview.startswith("<!doctype") or body_preview.startswith("<html"):
                raise RuntimeError("unexpected HTML response")
            if log_callback:
                log_callback(f"[+] 已写入 grok2api 远端池: {pool_name} ({endpoint})")
            return True
        except Exception as add_exc:
            add_errors.append(f"{endpoint}: {add_exc}")
    if log_callback:
        log_callback(f"[*] 旧版 /tokens/add 失败，尝试 /tokens 全量模式: {'; '.join(add_errors)}")

    current = {}
    fallback_base = api_bases[0] if api_bases else base
    for api_base in api_bases or [base]:
        try:
            resp = http_get(f"{api_base}/tokens", headers=headers, params=query, timeout=20, proxies={})
            content_type = str(resp.headers.get("content-type") or "").lower()
            if resp.status_code == 200 and "json" in content_type:
                payload = resp.json()
                current = payload.get("tokens", {}) if isinstance(payload, dict) else {}
                fallback_base = api_base
                break
        except Exception:
            continue
    if not isinstance(current, dict):
        current = {}
    pool = current.get(pool_name)
    if not isinstance(pool, list):
        pool = []
    existing = set()
    for item in pool:
        if isinstance(item, str):
            existing.add(_normalize_sso_token(item))
        elif isinstance(item, dict):
            existing.add(_normalize_sso_token(item.get("token", "")))
    if token not in existing:
        pool.append({"token": token, "tags": ["auto-register"], "note": email})
    current[pool_name] = pool
    save_errors = []
    save_bases = []
    for item in [fallback_base, *(api_bases or [base])]:
        if item and item not in save_bases:
            save_bases.append(item)
    for api_base in save_bases:
        try:
            resp2 = http_post(
                f"{api_base}/tokens",
                headers=headers,
                params=query,
                json=current,
                timeout=30,
                proxies={},
            )
            if resp2.status_code >= 400:
                raise RuntimeError(f"HTTP Error {resp2.status_code}: {getattr(resp2, 'reason', '')}")
            content_type = str(resp2.headers.get("content-type") or "").lower()
            if "text/html" in content_type:
                raise RuntimeError("unexpected HTML response")
            if log_callback:
                log_callback(f"[+] 已写入 grok2api 远端池: {pool_name} ({api_base}/tokens)")
            return True
        except Exception as save_exc:
            save_errors.append(f"{api_base}/tokens: {save_exc}")
    raise RuntimeError(f"grok2api 旧版 /tokens 写入失败: {'; '.join(save_errors)}")


def add_token_to_grok2api_remote_pool(raw_token, email="", log_callback=None):
    token = _normalize_sso_token(raw_token)
    if not token:
        return False
    base = str(config.get("grok2api_remote_base", "") or "").strip().rstrip("/")
    app_key = str(config.get("grok2api_remote_app_key", "") or "").strip()
    if not base or not app_key:
        if log_callback:
            log_callback("[!] grok2api 远端未配置 base/app_key，跳过")
        return False

    errors = []
    # Prefer new admin API (Go rewrite): /api/admin/v1/auth/login + accounts/web/import
    try:
        return add_token_to_grok2api_remote_pool_v2(raw_token, email=email, log_callback=log_callback)
    except Exception as exc:
        errors.append(f"v2: {exc}")
        if log_callback:
            log_callback(f"[*] grok2api 新版导入失败，回退旧版接口: {exc}")

    try:
        return add_token_to_grok2api_remote_pool_legacy(raw_token, email=email, log_callback=log_callback)
    except Exception as exc:
        errors.append(f"legacy: {exc}")
    raise RuntimeError("；".join(errors))


def add_token_to_grok2api_pools(raw_token, email="", log_callback=None):
    """Write token to local/remote grok2api pools.

    Returns:
      dict: {
        "local": True|False|None,   # None=skipped
        "remote": True|False|None,  # None=skipped
      }
    """
    result = {"local": None, "remote": None}
    if config.get("grok2api_auto_add_local", True):
        try:
            result["local"] = bool(
                add_token_to_grok2api_local_pool(raw_token, email=email, log_callback=log_callback)
            )
        except Exception as exc:
            result["local"] = False
            if log_callback:
                log_callback(f"[!] 写入 grok2api 本地池失败: {exc}")
    if config.get("grok2api_auto_add_remote", False):
        try:
            result["remote"] = bool(
                add_token_to_grok2api_remote_pool(raw_token, email=email, log_callback=log_callback)
            )
        except Exception as exc:
            result["remote"] = False
            if log_callback:
                log_callback(f"[!] 写入 grok2api 远端池失败: {exc}")
    return result


CHROMIUM_SLIM_FLAGS = (
    "--disable-gpu",
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--mute-audio",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-background-networking",
    "--disable-features=Translate,MediaRouter",
    "--window-size=1280,900",
)


def prepare_browser_proxy(use_proxy=True, log_callback=None):
    """Resolve config proxy for Chromium; start local auth bridge when needed.

    Returns ``(chromium_proxy, bridge_or_None)``. Caller must stop the bridge
    when the browser is closed.
    """
    from grok_register.cpa_xai.proxyutil import (
        has_proxy_auth,
        prepare_chromium_proxy,
        proxy_log_label,
        strip_proxy_auth,
    )
    from urllib.parse import urlsplit

    proxy = get_configured_proxy()
    if not use_proxy or not proxy:
        return "", None
    raw = proxy if "://" in proxy else f"http://{proxy}"
    try:
        scheme = (urlsplit(raw).scheme or "http").lower()
    except Exception:
        scheme = "http"
    # Auth bridge only supports http/https upstream. For socks+auth, strip and warn.
    if has_proxy_auth(proxy) and scheme not in ("http", "https"):
        stripped = strip_proxy_auth(proxy)
        if log_callback:
            log_callback(
                "[!] Chromium 暂不直接支持该认证代理协议，已使用去认证代理地址，失败将回退直连"
            )
        return stripped, None

    def _logger(message: str) -> None:
        if not log_callback:
            return
        if "started authenticated proxy bridge" in message:
            log_callback(
                "[*] 已为 Chromium 启动本地认证代理桥: %s"
                % message.split(": ", 1)[-1]
            )
        else:
            log_callback(message)

    chrome_proxy, bridge = prepare_chromium_proxy(proxy, log=_logger)
    if log_callback and chrome_proxy and bridge is None:
        log_callback(f"[*] 浏览器代理: {proxy_log_label(proxy)}")
    return chrome_proxy, bridge


def create_browser_options(
    *,
    unique_profile: bool = False,
    profile_tag: str = "reg",
    browser_proxy: str = "",
):
    """Build ChromiumOptions for register / CPA mint.

    unique_profile=True: use an isolated temp user-data-dir (recommended for CPA
    mint after the register browser has just been closed).
    browser_proxy: already-prepared Chromium proxy endpoint (no user:pass).
    """
    from grok_register.cpa_xai.proxyutil import apply_browser_proxy_option

    options = ChromiumOptions()
    options.set_timeouts(base=2)
    for flag in CHROMIUM_SLIM_FLAGS:
        try:
            options.set_argument(flag)
        except Exception:
            pass
    if unique_profile:
        import tempfile
        import uuid

        profile_dir = os.path.join(
            tempfile.gettempdir(),
            "grok_reg_chrome",
            f"{profile_tag}_{os.getpid()}_{uuid.uuid4().hex[:10]}",
        )
        os.makedirs(profile_dir, exist_ok=True)
        try:
            options.set_user_data_path(profile_dir)
        except Exception:
            try:
                options.set_paths(user_data_path=profile_dir)
            except Exception:
                pass
        try:
            options.set_argument(f"--user-data-dir={profile_dir}")
        except Exception:
            pass
    apply_browser_proxy_option(options, browser_proxy)
    # auto_port MUST be last: set_user_data_path can clear address/port state.
    try:
        options.auto_port()
    except Exception:
        pass
    if os.path.exists(EXTENSION_PATH):
        try:
            options.add_extension(EXTENSION_PATH)
        except Exception:
            pass
    return options


def _build_request_kwargs(**kwargs):
    request_kwargs = dict(kwargs)
    proxies = request_kwargs.pop("proxies", None)
    if proxies is None:
        proxies = get_proxies()
    if proxies:
        request_kwargs["proxies"] = proxies
    request_kwargs.setdefault("timeout", 15)
    return request_kwargs


def _is_tls_backend_error(exc):
    err = str(exc).lower()
    return (
        "tls connect error" in err
        or "openssl_internal:invalid library" in err
        or "curl: (35)" in err
        or "invalid library (0)" in err
    )


def _to_std_request_kwargs(kwargs):
    std_kwargs = _build_request_kwargs(**kwargs)
    # curl_cffi accepts extra options that requests does not.
    for key in ("impersonate", "default_headers", "http_version"):
        std_kwargs.pop(key, None)
    return std_kwargs


def _should_retry_http_without_proxy(exc) -> bool:
    from grok_register.cpa_xai.proxyutil import is_proxy_connection_error

    err = str(exc)
    if "127.0.0.1 port 7890" in err or "Could not connect to server" in err:
        return True
    return is_proxy_connection_error(exc, get_configured_proxy())


def http_get(url, **kwargs):
    try:
        return curl_requests.get(url, **_build_request_kwargs(**kwargs))
    except Exception as exc:
        if _is_tls_backend_error(exc):
            return std_requests.get(url, **_to_std_request_kwargs(kwargs))
        # 代理不可用时自动回退为直连，避免整个流程直接失败
        if _should_retry_http_without_proxy(exc):
            retry_kwargs = dict(kwargs)
            retry_kwargs["proxies"] = {}
            try:
                return curl_requests.get(url, **_build_request_kwargs(**retry_kwargs))
            except Exception as retry_exc:
                if _is_tls_backend_error(retry_exc):
                    return std_requests.get(url, **_to_std_request_kwargs(retry_kwargs))
                raise
        raise


def http_post(url, **kwargs):
    try:
        return curl_requests.post(url, **_build_request_kwargs(**kwargs))
    except Exception as exc:
        if _is_tls_backend_error(exc):
            return std_requests.post(url, **_to_std_request_kwargs(kwargs))
        if _should_retry_http_without_proxy(exc):
            retry_kwargs = dict(kwargs)
            retry_kwargs["proxies"] = {}
            try:
                return curl_requests.post(url, **_build_request_kwargs(**retry_kwargs))
            except Exception as retry_exc:
                if _is_tls_backend_error(retry_exc):
                    return std_requests.post(url, **_to_std_request_kwargs(retry_kwargs))
                raise
        raise


def raise_if_cancelled(cancel_callback=None):
    if cancel_callback and cancel_callback():
        raise RegistrationCancelled("鐢ㄦ埛鍋滄娉ㄥ唽")


def sleep_with_cancel(seconds, cancel_callback=None):
    deadline = time.time() + max(seconds, 0)
    while True:
        raise_if_cancelled(cancel_callback)
        remaining = deadline - time.time()
        if remaining <= 0:
            return
        time.sleep(min(0.2, remaining))


def get_domains(api_key=None):
    headers = {}
    key = api_key or get_duckmail_api_key()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    resp = http_get(f"{DUCKMAIL_API_BASE}/domains", headers=headers)
    resp.raise_for_status()
    return resp.json().get("hydra:member", [])


def create_account(address, password, api_key=None, expires_in=0):
    headers = {"Content-Type": "application/json"}
    key = api_key or get_duckmail_api_key()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = {"address": address, "password": password, "expiresIn": expires_in}
    resp = http_post(f"{DUCKMAIL_API_BASE}/accounts", json=data, headers=headers)
    resp.raise_for_status()
    return resp.json()


def get_token(address, password):
    data = {"address": address, "password": password}
    resp = http_post(f"{DUCKMAIL_API_BASE}/token", json=data)
    resp.raise_for_status()
    return resp.json().get("token")


def get_messages(token):
    headers = {"Authorization": f"Bearer {token}"}
    resp = http_get(f"{DUCKMAIL_API_BASE}/messages", headers=headers)
    resp.raise_for_status()
    return resp.json().get("hydra:member", [])


def get_message_detail(token, message_id):
    headers = {"Authorization": f"Bearer {token}"}
    resp = http_get(f"{DUCKMAIL_API_BASE}/messages/{message_id}", headers=headers)
    resp.raise_for_status()
    return resp.json()


def cloudflare_get_domains(api_base, api_key=None):
    headers = cloudflare_build_headers(content_type=False)
    if api_key and "Authorization" in headers:
        headers["Authorization"] = f"Bearer {api_key}"
    if api_key and "X-API-Key" in headers:
        headers["X-API-Key"] = api_key
    path = get_cloudflare_path("cloudflare_path_domains", "/domains")
    params = cloudflare_apply_auth_params()
    resp = http_get(f"{api_base}{path}", headers=headers, params=params)
    resp.raise_for_status()
    return _pick_list_payload(resp.json())


def cloudflare_create_account(api_base, address, password, api_key=None, expires_in=0):
    headers = cloudflare_build_headers(content_type=True)
    if api_key and "Authorization" in headers:
        headers["Authorization"] = f"Bearer {api_key}"
    if api_key and "X-API-Key" in headers:
        headers["X-API-Key"] = api_key
    payload = {"address": address, "password": password, "expiresIn": expires_in}
    path = get_cloudflare_path("cloudflare_path_accounts", "/accounts")
    params = cloudflare_apply_auth_params()
    resp = http_post(f"{api_base}{path}", json=payload, headers=headers, params=params)
    resp.raise_for_status()
    return resp.json()


def cloudflare_get_token(api_base, address, password, api_key=None):
    headers = cloudflare_build_headers(content_type=True)
    if api_key and "Authorization" in headers:
        headers["Authorization"] = f"Bearer {api_key}"
    if api_key and "X-API-Key" in headers:
        headers["X-API-Key"] = api_key
    path = get_cloudflare_path("cloudflare_path_token", "/token")
    resp = http_post(
        f"{api_base}{path}",
        json={"address": address, "password": password},
        headers=headers,
        params=cloudflare_apply_auth_params(),
    )
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, dict):
        if data.get("token"):
            return data.get("token")
        if isinstance(data.get("data"), dict) and data["data"].get("token"):
            return data["data"].get("token")
    return None


def cloudflare_get_messages(api_base, token):
    headers = {"Authorization": f"Bearer {token}"}
    path = get_cloudflare_path("cloudflare_path_messages", "/messages")
    params = {"limit": 20, "offset": 0}
    params = cloudflare_apply_auth_params(params)
    resp = http_get(f"{api_base}{path}", headers=headers, params=params)
    resp.raise_for_status()
    try:
        data = resp.json()
    except Exception:
        raise Exception(f"Cloudflare messages 返回非JSON: {resp.text[:300]}")
    return _pick_list_payload(data)


def cloudflare_get_message_detail(api_base, token, message_id):
    headers = {"Authorization": f"Bearer {token}"}
    candidates = [
        f"{api_base}/api/mail/{message_id}",
        f"{api_base}{get_cloudflare_path('cloudflare_path_messages', '/messages')}/{message_id}",
    ]
    last_err = None
    for url in candidates:
        try:
            resp = http_get(
                url,
                headers=headers,
                params=cloudflare_apply_auth_params(),
            )
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, dict) and isinstance(data.get("data"), dict):
                return data["data"]
            return data
        except Exception as exc:
            last_err = exc
            continue
    raise Exception(f"Cloudflare 获取邮件详情失败: {last_err}")


YYDS_API_BASE = "https://maliapi.215.im/v1"


def get_yyds_api_key():
    return config.get("yyds_api_key", "")


def get_yyds_jwt():
    return config.get("yyds_jwt", "")


def yyds_get_domains(api_key=None, jwt=None):
    key = api_key or get_yyds_api_key()
    token = jwt or get_yyds_jwt()
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif key:
        headers["X-API-Key"] = key
    resp = http_get(f"{YYDS_API_BASE}/domains", headers=headers)
    resp.raise_for_status()
    data = resp.json()
    return data.get("data", []) if data.get("success") else []


def yyds_create_account(address=None, domain=None, api_key=None, jwt=None):
    key = api_key or get_yyds_api_key()
    token = jwt or get_yyds_jwt()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif key:
        headers["X-API-Key"] = key
    payload = {}
    if address:
        payload["address"] = address
    if domain:
        payload["domain"] = domain
    elif key or token:
        payload["autoDomainStrategy"] = "prefer_owned"
    resp = http_post(f"{YYDS_API_BASE}/accounts", json=payload, headers=headers)
    resp.raise_for_status()
    data = resp.json()
    if data.get("success"):
        return data.get("data", {})
    raise Exception(f"YYDS 鍒涘缓閭澶辫触: {data}")


def yyds_get_token(address, api_key=None, jwt=None):
    key = api_key or get_yyds_api_key()
    token = jwt or get_yyds_jwt()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif key:
        headers["X-API-Key"] = key
    resp = http_post(
        f"{YYDS_API_BASE}/token", json={"address": address}, headers=headers
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("success"):
        return data.get("data", {}).get("token")
    raise Exception(f"YYDS 鑾峰彇token澶辫触: {data}")


def yyds_get_messages(address, token=None, api_key=None, jwt=None):
    key = api_key or get_yyds_api_key()
    temp_token = token or jwt or get_yyds_jwt()
    headers = {}
    if temp_token:
        headers["Authorization"] = f"Bearer {temp_token}"
    elif key:
        headers["X-API-Key"] = key
    resp = http_get(
        f"{YYDS_API_BASE}/messages",
        params={"address": address},
        headers=headers,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("success"):
        return data.get("data", {}).get("messages", [])
    return []


def yyds_get_message_detail(message_id, token=None, api_key=None, jwt=None):
    key = api_key or get_yyds_api_key()
    temp_token = token or jwt or get_yyds_jwt()
    headers = {}
    if temp_token:
        headers["Authorization"] = f"Bearer {temp_token}"
    elif key:
        headers["X-API-Key"] = key
    resp = http_get(f"{YYDS_API_BASE}/messages/{message_id}", headers=headers)
    resp.raise_for_status()
    data = resp.json()
    if data.get("success"):
        return data.get("data", {})
    raise Exception(f"YYDS 鑾峰彇閭欢璇︽儏澶辫触: {data}")


def yyds_generate_username(length=10):
    chars = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(chars) for _ in range(length))


def yyds_pick_domain(api_key=None, jwt=None):
    global _yyds_runtime_blocked_domains
    domains = yyds_get_domains(api_key=api_key, jwt=jwt)
    if not domains:
        raise Exception("YYDS 娌℃湁杩斿洖浠讳綍鍙敤鍩熷悕")
    blocked = set(split_config_list(config.get("yyds_blocked_domains", "")))
    blocked.update(_yyds_runtime_blocked_domains)
    verified = [
        d for d in domains
        if d.get("isVerified") and str(d.get("domain", "")).strip().lower() not in blocked
    ]
    preferred = split_config_list(config.get("yyds_preferred_domains", ""))
    if preferred:
        domain_map = {str(d.get("domain", "")).strip().lower(): d for d in verified}
        for name in preferred:
            if name in domain_map:
                return domain_map[name]["domain"]
    private = [d for d in verified if not d.get("isPublic")]
    if private:
        random.shuffle(private)
        return private[0]["domain"]
    public = [d for d in verified if d.get("isPublic")]
    if public:
        if str(config.get("yyds_domain_selection", "random")).lower() == "random":
            random.shuffle(public)
        return public[0]["domain"]
    if verified:
        return verified[0]["domain"]
    raise Exception(f"YYDS 鏃犲凡楠岃瘉鍩熷悕鍙敤，已排除: {', '.join(sorted(blocked)) or 'none'}")


def yyds_get_email_and_token(api_key=None, jwt=None):
    key = api_key or get_yyds_api_key()
    token = jwt or get_yyds_jwt()
    if not token and not key:
        raise Exception("YYDS API Key 或 JWT 未配置")
    domain = yyds_pick_domain(api_key=key, jwt=token)
    username = yyds_generate_username(10)
    result = yyds_create_account(
        address=username, domain=domain, api_key=key, jwt=token
    )
    address = result.get("address") or f"{username}@{domain}"
    temp_token = result.get("token")
    if not temp_token:
        temp_token = yyds_get_token(address, api_key=key, jwt=token)
    if not temp_token:
        raise Exception("鑾峰彇 YYDS token 澶辫触")
    safe_print(f"[*] 宸插垱寤?YYDS 閭: {address}")
    return address, temp_token


def yyds_get_oai_code(
    token,
    address,
    timeout=180,
    poll_interval=3,
    log_callback=None,
    jwt=None,
    cancel_callback=None,
):
    deadline = time.time() + timeout
    seen_ids = set()
    last_wait_log = 0
    while time.time() < deadline:
        raise_if_cancelled(cancel_callback)
        now = time.time()
        if log_callback and now - last_wait_log >= 15:
            left = max(0, int(deadline - now))
            log_callback(f"[Debug] YYDS 等待验证码中，剩余 {left}s")
            last_wait_log = now
        try:
            messages = yyds_get_messages(address, token=token, jwt=jwt)
        except Exception as exc:
            if log_callback:
                log_callback(f"[Debug] YYDS 鎷夊彇閭欢鍒楄〃澶辫触: {exc}")
            sleep_with_cancel(poll_interval, cancel_callback)
            continue
        for msg in messages:
            msg_id = msg.get("id")
            if not msg_id or msg_id in seen_ids:
                continue
            seen_ids.add(msg_id)
            to_addrs = [t.get("address", "").lower() for t in (msg.get("to") or [])]
            if address.lower() not in to_addrs:
                continue
            try:
                detail = yyds_get_message_detail(msg_id, token=token, jwt=jwt)
            except Exception as exc:
                if log_callback:
                    log_callback(f"[Debug] YYDS 鑾峰彇閭欢璇︽儏澶辫触: {exc}")
                continue
            parts = []
            text_body = detail.get("text") or ""
            if text_body:
                parts.append(text_body)
            html_list = detail.get("html") or []
            for h in html_list:
                parts.append(re.sub(r"<[^>]+>", " ", h))
            combined = "\n".join(parts)
            subject = detail.get("subject", "")
            if log_callback:
                log_callback(f"[Debug] YYDS 鏀跺埌閭欢: {subject}")
            code = extract_verification_code(combined, subject)
            if code:
                if log_callback:
                    log_callback(f"[*] YYDS 浠庨偖浠朵腑鎻愬彇鍒伴獙璇佺爜: {code}")
                return code
        sleep_with_cancel(poll_interval, cancel_callback)
    raise Exception(f"YYDS 在 {timeout}s 内未收到验证码邮件")


def generate_username(length=10):
    chars = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(chars) for _ in range(length))



def resolve_email_local_part_mode(mode=None):
    raw = str(mode if mode is not None else config.get("email_local_part_mode", "random") or "random").strip().lower()
    if raw in ("gmail_prefix", "prefix", "gmail-prefix"):
        return "gmail_prefix"
    if raw in ("gmail_suffix", "suffix", "gmail-suffix"):
        return "gmail_suffix"
    return "random"


def generate_email_local_part(random_len=10, mode=None):
    """Build local-part for temp mail addresses.

    Modes:
      - gmail_prefix: gmail{random}
      - gmail_suffix: {random}gmail
      - random: pick one of the two styles
    """
    style = resolve_email_local_part_mode(mode)
    token = generate_username(length=int(random_len or 10))
    if style == "gmail_prefix":
        return f"gmail{token}"
    if style == "gmail_suffix":
        return f"{token}gmail"
    # random
    if secrets.randbelow(2) == 0:
        return f"gmail{token}"
    return f"{token}gmail"

def pick_domain(api_key=None):
    domains = get_domains(api_key=api_key)
    if not domains:
        raise Exception("DuckMail 娌℃湁杩斿洖浠讳綍鍙敤鍩熷悕")
    private = [d for d in domains if d.get("ownerId")]
    verified_private = [d for d in private if d.get("isVerified")]
    if verified_private:
        return verified_private[0]["domain"]
    public = [d for d in domains if d.get("isVerified")]
    if public:
        return public[0]["domain"]
    raise Exception("DuckMail 鏃犲凡楠岃瘉鍩熷悕鍙敤")


def get_outlook_accounts_file():
    path = str(config.get("outlook_accounts_file", "") or "").strip()
    if not path:
        path = str(OUTPUT_DIR / "outlook_accounts.txt")
    return str(Path(path).expanduser())

def get_outlook_state_file():
    path = str(config.get("outlook_state_file", "") or "").strip()
    if not path:
        accounts = get_outlook_accounts_file()
        return accounts + ".state.json"
    return str(Path(path).expanduser())

def get_outlook_max_aliases():
    return config_int("outlook_max_aliases_per_account", 5, minimum=1, maximum=50)

def get_outlook_code_initial_delay():
    return config_int("outlook_code_initial_delay_sec", 8, minimum=0, maximum=60)

def get_outlook_pool(force_reload=False):
    from grok_register import outlook_mail

    return outlook_mail.get_pool(
        get_outlook_accounts_file(),
        get_outlook_state_file(),
        max_aliases_per_account=get_outlook_max_aliases(),
        proxies=get_proxies(),
        force_reload=force_reload,
    )

def outlook_get_email_and_token(log_callback=None):
    pool = get_outlook_pool()
    claimed = pool.claim_alias()
    email = claimed["alias_email"]
    if log_callback:
        stats = pool.stats()
        log_callback(
            f"[*] Outlook 分配别名: {email} "
            f"(主邮箱 {claimed['main_email']}, 剩余容量≈{stats.get('ready_capacity')})"
        )
    return email, claimed["token"]

def outlook_get_oai_code(
    dev_token,
    email,
    timeout=180,
    poll_interval=3,
    log_callback=None,
    cancel_callback=None,
):
    from grok_register import outlook_mail

    pool = get_outlook_pool()
    try:
        return pool.poll_verification_code(
            dev_token,
            timeout=timeout,
            poll_interval=poll_interval,
            initial_delay=get_outlook_code_initial_delay(),
            log_callback=log_callback,
            cancel_callback=cancel_callback,
        )
    except outlook_mail.OutlookPermissionError as exc:
        # Permanent mailbox permission issue — surface clearly.
        if log_callback:
            log_callback(f"[!] Outlook 邮箱无读取权限: {exc}")
        try:
            pool.mark_failed(email, reason=str(exc))
        except Exception:
            pass
        raise Exception(str(exc)) from exc
    except outlook_mail.OutlookMailError as exc:
        try:
            pool.mark_failed(email, reason=str(exc))
        except Exception:
            pass
        raise Exception(str(exc)) from exc

def is_outlook_provider() -> bool:
    return get_email_provider() in ("outlook", "hotmail")

def is_email_rate_limit_error(text: str) -> bool:
    """xAI rate-limit / cooldown messages for a single mailbox."""
    t = str(text or "")
    lower = t.lower()
    if "验证码过多" in t or "发送到此邮箱的验证码过多" in t:
        return True
    if "过多" in t and "验证码" in t:
        return True
    if "后重试" in t and ("验证码" in t or "minute" in lower or "分钟" in t):
        return True
    if "count, plural" in lower and "minute" in lower:
        return True
    if "too many" in lower and ("code" in lower or "verification" in lower):
        return True
    if "try again" in lower and "minute" in lower and ("code" in lower or "verification" in lower):
        return True
    if "rate limit" in lower and ("mail" in lower or "code" in lower or "email" in lower):
        return True
    return False

def should_disable_outlook_email(reason: str) -> bool:
    """Permanent / cooldown failures: disable mailbox so the pool skips it."""
    t = str(reason or "")
    lower = t.lower()
    if is_email_rate_limit_error(t):
        return True
    if "邮箱域名被拒绝" in t or "email domain" in lower and "not allowed" in lower:
        return True
    if "无读取权限" in t or "permission" in lower and "mail" in lower:
        return True
    if "refresh token has been revoked" in lower or "invalid_grant" in lower:
        return True
    # Code was delivered but UI submit failed — mailbox already burned a code; skip for now.
    if "验证码已获取，但自动填写/提交失败" in t:
        return True
    return False

def handle_outlook_mail_failure(email: str, reason: str = "", log_callback=None) -> str:
    """Release or disable an Outlook claim after a mail-stage failure.

    Returns action taken: ``disabled`` / ``released`` / ``skipped``.
    """
    if not email or not is_outlook_provider():
        return "skipped"
    reason = str(reason or "")[:300]
    try:
        pool = get_outlook_pool()
    except Exception:
        return "skipped"

    if should_disable_outlook_email(reason):
        try:
            pool.disable_account(email, reason=reason)
        except Exception:
            try:
                pool.mark_failed(email, reason=reason)
            except Exception:
                pass
        if log_callback:
            log_callback(f"[!] Outlook 邮箱已自动禁用（跳过后续分配）: {email} | {reason[:120]}")
        return "disabled"

    try:
        pool.mark_failed(email, reason=reason)
    except Exception:
        pass
    if log_callback:
        log_callback(f"[*] Outlook 别名已释放可重试: {email}")
    return "released"

def get_email_provider():
    return str(config.get("email_provider", "duckmail") or "duckmail").strip().lower()


def get_email_and_token(api_key=None):
    provider = get_email_provider()
    if provider == "yyds":
        return yyds_get_email_and_token(api_key=api_key, jwt=get_yyds_jwt())
    if provider in ("outlook", "hotmail"):
        return outlook_get_email_and_token()
    if provider == "cloudflare":
        api_base = get_cloudflare_api_base()
        if not api_base:
            raise Exception("Cloudflare API Base 未配置")
        try:
            # cloudflare_temp_email 专用模式
            return cloudflare_create_temp_address(api_base)
        except Exception as primary_exc:
            # 兜底回退到 Mail.tm 风格
            key = api_key or get_cloudflare_api_key()
            domains = cloudflare_get_domains(api_base, api_key=key)
            if not domains:
                raise Exception(f"Cloudflare 创建邮箱失败: {primary_exc}")
            verified = [d for d in domains if d.get("isVerified")]
            target = verified[0] if verified else domains[0]
            domain = target.get("domain")
            if not domain:
                raise Exception("Cloudflare 域名数据格式错误，缺少 domain 字段")
            username = generate_email_local_part()
            address = f"{username}@{domain}"
            password = secrets.token_urlsafe(12)
            cloudflare_create_account(
                api_base, address, password, api_key=key, expires_in=0
            )
            token = cloudflare_get_token(api_base, address, password, api_key=key)
            if not token:
                raise Exception("获取 Cloudflare 邮箱 token 失败")
            return address, token
    key = api_key or get_duckmail_api_key()
    domain = pick_domain(api_key=key)
    username = generate_email_local_part()
    address = f"{username}@{domain}"
    password = secrets.token_urlsafe(12)
    create_account(address, password, api_key=key, expires_in=0)
    token = get_token(address, password)
    if not token:
        raise Exception("获取 DuckMail token 失败")
    return address, token


def get_oai_code(
    dev_token,
    email,
    timeout=180,
    poll_interval=3,
    log_callback=None,
    cancel_callback=None,
    resend_callback=None,
):
    provider = get_email_provider()
    # Token payload may itself identify outlook even if provider config drifted.
    try:
        from grok_register import outlook_mail

        if provider in ("outlook", "hotmail") or outlook_mail.is_outlook_token(dev_token):
            return outlook_get_oai_code(
                dev_token,
                email,
                timeout=timeout,
                poll_interval=poll_interval,
                log_callback=log_callback,
                cancel_callback=cancel_callback,
            )
    except ImportError:
        pass
    if provider == "yyds":
        return yyds_get_oai_code(
            dev_token,
            email,
            timeout=timeout,
            poll_interval=poll_interval,
            log_callback=log_callback,
            jwt=get_yyds_jwt(),
            cancel_callback=cancel_callback,
        )
    if provider == "cloudflare":
        return cloudflare_get_oai_code(
            dev_token,
            email,
            timeout=timeout,
            poll_interval=poll_interval,
            log_callback=log_callback,
            cancel_callback=cancel_callback,
            resend_callback=resend_callback,
        )
    return duckmail_get_oai_code(
        dev_token,
        email,
        timeout=timeout,
        poll_interval=poll_interval,
        log_callback=log_callback,
        cancel_callback=cancel_callback,
    )


def extract_verification_code(text, subject=""):
    if subject:
        match = re.search(r"^([A-Z0-9]{3}-[A-Z0-9]{3})\s+xAI", subject, re.IGNORECASE)
        if match:
            return match.group(1)
    match = re.search(r"\b([A-Z0-9]{3}-[A-Z0-9]{3})\b", text, re.IGNORECASE)
    if match:
        return match.group(1)
    patterns = [
        r"verification\s+code[:\s]+(\d{4,8})",
        r"your\s+code[:\s]+(\d{4,8})",
        r"confirm(?:ation)?\s+code[:\s]+(\d{4,8})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1)
    return None


def duckmail_get_oai_code(
    dev_token,
    email,
    timeout=180,
    poll_interval=3,
    log_callback=None,
    cancel_callback=None,
):
    deadline = time.time() + timeout
    seen_ids = set()
    while time.time() < deadline:
        raise_if_cancelled(cancel_callback)
        try:
            messages = get_messages(dev_token)
        except Exception as exc:
            if log_callback:
                log_callback(f"[Debug] 鎷夊彇閭欢鍒楄〃澶辫触: {exc}")
            sleep_with_cancel(poll_interval, cancel_callback)
            continue
        for msg in messages:
            msg_id = msg.get("id") or msg.get("msgid")
            if not msg_id or msg_id in seen_ids:
                continue
            seen_ids.add(msg_id)
            recipients = [t.get("address", "").lower() for t in (msg.get("to") or [])]
            if email.lower() not in recipients:
                continue
            try:
                detail = get_message_detail(dev_token, msg_id)
            except Exception as exc:
                if log_callback:
                    log_callback(f"[Debug] 鑾峰彇閭欢璇︽儏澶辫触: {exc}")
                continue
            parts = []
            text_body = detail.get("text") or ""
            if text_body:
                parts.append(text_body)
            html_list = detail.get("html") or []
            for h in html_list:
                parts.append(re.sub(r"<[^>]+>", " ", h))
            combined = "\n".join(parts)
            subject = detail.get("subject", "")
            if log_callback:
                log_callback(f"[Debug] 鏀跺埌閭欢: {subject}")
            code = extract_verification_code(combined, subject)
            if code:
                if log_callback:
                    log_callback(f"[*] 浠庨偖浠朵腑鎻愬彇鍒伴獙璇佺爜: {code}")
                return code
        sleep_with_cancel(poll_interval, cancel_callback)
    raise Exception(f"在 {timeout}s 内未收到验证码邮件")


def cloudflare_get_oai_code(
    dev_token,
    email,
    timeout=180,
    poll_interval=3,
    log_callback=None,
    cancel_callback=None,
    resend_callback=None,
):
    api_base = get_cloudflare_api_base()
    if not api_base:
        raise Exception("Cloudflare API Base 未配置")
    deadline = time.time() + timeout
    # 同一封邮件正文可能延迟可读，允许多次重试解析，避免偶发漏码
    seen_attempts = {}
    next_resend_at = time.time() + 35
    while time.time() < deadline:
        raise_if_cancelled(cancel_callback)
        if resend_callback and time.time() >= next_resend_at:
            try:
                resend_callback()
                if log_callback:
                    log_callback("[*] 已触发重新发送验证码")
            except Exception as exc:
                if log_callback:
                    log_callback(f"[Debug] 触发重发验证码失败: {exc}")
            next_resend_at = time.time() + 35
        try:
            messages = cloudflare_get_messages(api_base, dev_token)
        except Exception as exc:
            if log_callback:
                log_callback(f"[Debug] Cloudflare 拉取邮件列表失败: {exc}")
            sleep_with_cancel(poll_interval, cancel_callback)
            continue
        if log_callback:
            log_callback(f"[Debug] Cloudflare 本轮邮件数量: {len(messages)}")

        for msg in messages:
            msg_id = msg.get("id") or msg.get("msgid")
            if not msg_id:
                continue
            attempt = int(seen_attempts.get(msg_id, 0))
            if attempt >= 5:
                continue
            seen_attempts[msg_id] = attempt + 1
            recipients = [t.get("address", "").lower() for t in (msg.get("to") or [])]
            msg_addr = str(msg.get("address", "")).lower()
            # 优先匹配目标邮箱；若结构不一致也允许继续解析，避免接口字段漂移导致漏码
            address_matched = True
            if recipients:
                address_matched = email.lower() in recipients
            elif msg_addr:
                address_matched = msg_addr == email.lower()
            if not address_matched and log_callback:
                log_callback(f"[Debug] 跳过疑似非目标邮件 id={msg_id} address={msg_addr} to={recipients}")
                continue
            parts = []
            # 先直接从列表项取内容，避免 detail 接口差异导致漏码
            for field in ("text", "raw", "content", "intro", "body", "snippet"):
                value = msg.get(field)
                if isinstance(value, str) and value.strip():
                    parts.append(value)
            html_list = msg.get("html") or []
            if isinstance(html_list, str):
                html_list = [html_list]
            for h in html_list:
                parts.append(re.sub(r"<[^>]+>", " ", h))
            subject = str(msg.get("subject", "") or "")
            combined = "\n".join(parts)
            # 再尝试 detail 接口补全内容
            try:
                detail = cloudflare_get_message_detail(api_base, dev_token, msg_id)
                for field in ("text", "raw", "content", "intro", "body", "snippet"):
                    value = detail.get(field)
                    if isinstance(value, str) and value.strip():
                        combined += "\n" + value
                html_list2 = detail.get("html") or []
                if isinstance(html_list2, str):
                    html_list2 = [html_list2]
                for h in html_list2:
                    combined += "\n" + re.sub(r"<[^>]+>", " ", h)
                if not subject:
                    subject = str(detail.get("subject", "") or "")
            except Exception as exc:
                if log_callback:
                    log_callback(f"[Debug] Cloudflare detail接口失败，改用列表内容解析: {exc}")
            if log_callback:
                log_callback(f"[Debug] Cloudflare 收到邮件: {subject}")
            code = extract_verification_code(combined, subject)
            if code:
                if log_callback:
                    log_callback(f"[*] Cloudflare 从邮件中提取到验证码: {code}")
                return code
            elif log_callback:
                log_callback(f"[Debug] 邮件已解析但未提取到验证码 id={msg_id} attempt={seen_attempts[msg_id]}")
        sleep_with_cancel(poll_interval, cancel_callback)
    raise Exception(f"Cloudflare 在 {timeout}s 内未收到验证码邮件")


def generate_random_birthdate():
    import datetime as dt

    today = dt.date.today()
    age = random.randint(20, 40)
    birth_year = today.year - age
    birth_month = random.randint(1, 12)
    birth_day = random.randint(1, 28)
    return f"{birth_year}-{birth_month:02d}-{birth_day:02d}T16:00:00.000Z"


def response_preview(res, limit=200):
    try:
        text = str(res.text or "")
    except Exception:
        text = ""
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def is_cloudflare_block_response(res):
    try:
        headers = {str(k).lower(): str(v).lower() for k, v in dict(res.headers).items()}
        text = str(res.text or "").lower()
        server = headers.get("server", "")
        content_type = headers.get("content-type", "")
        return (
            res.status_code in (403, 429, 503)
            and (
                "cloudflare" in server
                or "cloudflare" in text
                or "cf-error" in text
                or "__cf_chl" in text
                or "text/html" in content_type
            )
        )
    except Exception:
        return False


def set_birth_date(session, log_callback=None):
    url = "https://grok.com/rest/auth/set-birth-date"
    new_headers = {
        "content-type": "application/json",
        "origin": "https://grok.com",
        "referer": "https://grok.com/",
    }
    payload = {"birthDate": generate_random_birthdate()}
    try:
        res = session.post(url, json=payload, headers=new_headers, timeout=15)
        if log_callback:
            log_callback(
                f"[Debug] set_birth_date status: {res.status_code}, body: {response_preview(res)}"
            )
        if 200 <= res.status_code < 300:
            return True, "ok"
        if is_cloudflare_block_response(res):
            return (
                False,
                "set_birth_date 被 grok.com 的 Cloudflare 防护拦截，HTTP "
                f"{res.status_code}",
            )
        return False, f"set_birth_date HTTP {res.status_code}: {response_preview(res)}"
    except Exception as e:
        if log_callback:
            log_callback(f"[set_birth_date] 异常: {e}")
        return False, f"set_birth_date 异常: {e}"


def set_tos_accepted(session, log_callback=None):
    url = "https://accounts.x.ai/auth_mgmt.AuthManagement/SetTosAcceptedVersion"
    payload = struct.pack("B", (2 << 3) | 0) + struct.pack("B", 1)
    data = b"\x00" + struct.pack(">I", len(payload)) + payload
    new_headers = {
        "content-type": "application/grpc-web+proto",
        "x-grpc-web": "1",
        "x-user-agent": "connect-es/2.1.1",
        "origin": "https://accounts.x.ai",
        "referer": "https://accounts.x.ai/accept-tos",
    }
    try:
        res = session.post(url, data=data, headers=new_headers, timeout=15)
        if log_callback:
            log_callback(f"[Debug] set_tos_accepted status: {res.status_code}")
        if 200 <= res.status_code < 300:
            return True, "ok"
        if is_cloudflare_block_response(res):
            return (
                False,
                "set_tos_accepted 被 accounts.x.ai 的 Cloudflare 防护拦截，HTTP "
                f"{res.status_code}",
            )
        return False, f"set_tos_accepted HTTP {res.status_code}: {response_preview(res)}"
    except Exception as e:
        if log_callback:
            log_callback(f"[set_tos_accepted] 异常: {e}")
        return False, f"set_tos_accepted 异常: {e}"


def encode_grpc_nsfw_settings():
    field1_content = bytes([0x10, 0x01])
    field1 = bytes([0x0A, len(field1_content)]) + field1_content
    nsfw_string = b"always_show_nsfw_content"
    field2_inner = bytes([0x0A, len(nsfw_string)]) + nsfw_string
    field2 = bytes([0x12, len(field2_inner)]) + field2_inner
    payload = field1 + field2
    return b"\x00" + struct.pack(">I", len(payload)) + payload


def update_nsfw_settings(session, log_callback=None):
    url = "https://grok.com/auth_mgmt.AuthManagement/UpdateUserFeatureControls"
    data = encode_grpc_nsfw_settings()
    new_headers = {
        "content-type": "application/grpc-web+proto",
        "x-grpc-web": "1",
        "origin": "https://grok.com",
        "referer": "https://grok.com/",
    }
    try:
        res = session.post(url, data=data, headers=new_headers, timeout=15)
        if log_callback:
            log_callback(
                f"[Debug] update_nsfw status: {res.status_code}, body: {response_preview(res)}"
            )
        if 200 <= res.status_code < 300:
            return True, "ok"
        if is_cloudflare_block_response(res):
            return (
                False,
                "update_nsfw_settings 被 grok.com 的 Cloudflare 防护拦截，HTTP "
                f"{res.status_code}",
            )
        return False, f"update_nsfw_settings HTTP {res.status_code}: {response_preview(res)}"
    except Exception as e:
        if log_callback:
            log_callback(f"[update_nsfw] 异常: {e}")
        return False, f"update_nsfw_settings 异常: {e}"


def enable_nsfw_for_token(token, cf_clearance="", log_callback=None):
    proxies = get_proxies()
    user_agent = get_user_agent()
    try:
        with curl_requests.Session(impersonate="chrome120", proxies=proxies) as session:
            cookie_parts = [f"sso={token}", f"sso-rw={token}"]
            if cf_clearance:
                cookie_parts.append(f"cf_clearance={cf_clearance}")
            session.headers.update(
                {
                    "user-agent": user_agent,
                    "cookie": "; ".join(cookie_parts),
                }
            )
            ok, message = set_tos_accepted(session, log_callback)
            if not ok:
                return False, message
            ok, message = set_birth_date(session, log_callback)
            if not ok:
                return False, message
            ok, message = update_nsfw_settings(session, log_callback)
            if not ok:
                return False, message
            return True, "成功开启 NSFW"
    except Exception as e:
        return False, f"异常: {str(e)}"


def _age_gate_birth_year():
    try:
        year = int(config.get("age_gate_birth_year", 2000) or 2000)
    except Exception:
        year = 2000
    return max(1990, min(2006, year))


def _age_gate_message():
    msg = str(config.get("age_gate_message", "你好") or "你好").strip()
    return msg or "你好"


def _read_sso_from_page(page_obj):
    if page_obj is None:
        return ""
    try:
        cookies = page_obj.cookies(all_domains=True, all_info=True) or []
    except Exception:
        try:
            cookies = page_obj.cookies(all_domains=True) or []
        except Exception:
            return ""
    for item in cookies:
        if isinstance(item, dict):
            name = str(item.get("name", "")).strip()
            value = str(item.get("value", "")).strip()
        else:
            name = str(getattr(item, "name", "")).strip()
            value = str(getattr(item, "value", "")).strip()
        if name == "sso" and value:
            return value
    return ""


def _ensure_sso_cookies_on_browser(browser_obj, page_obj, sso: str) -> int:
    """Seed sso/sso-rw onto grok.com + x.ai domains in the current browser jar.

    Registration often leaves cookies on accounts.x.ai only. Age-gate needs them
    on .grok.com so a freshly opened grok.com tab is already logged in.
    """
    token = (sso or "").strip()
    if not token:
        return 0
    cookie_specs = []
    for domain in (".grok.com", "grok.com", ".x.ai", "accounts.x.ai", ".accounts.x.ai"):
        for name in ("sso", "sso-rw"):
            cookie_specs.append(
                {
                    "name": name,
                    "value": token,
                    "domain": domain,
                    "path": "/",
                    "secure": True,
                    "httpOnly": True,
                }
            )
    set_ok = 0
    for cookie in cookie_specs:
        for setter in (
            (lambda ck: browser_obj.set.cookies(ck)) if browser_obj is not None else None,
            (lambda ck: page_obj.set.cookies(ck)) if page_obj is not None else None,
            (lambda ck: browser_obj.set.cookies.set(ck)) if browser_obj is not None else None,
        ):
            if setter is None:
                continue
            try:
                setter(cookie)
                set_ok += 1
                break
            except Exception:
                continue
    return set_ok


def _page_looks_logged_out(page_obj) -> bool:
    if page_obj is None:
        return True
    js = r"""
const body = ((document.body && document.body.innerText) || '').replace(/\s+/g, ' ').trim();
const lower = body.toLowerCase();
const url = (location.href || '').toLowerCase();
const loginHints = [
  'sign in', 'sign up', 'log in', '登录', '注册', '使用邮箱',
  'continue with', 'create an account', '创建账户'
];
const hit = loginHints.some((k) => lower.includes(k) || body.includes(k));
const urlLogin = url.includes('sign-in') || url.includes('sign-up') || url.includes('login')
  || url.includes('accounts.x.ai');
const hasChatEditor = !!Array.from(document.querySelectorAll(
  'textarea, [contenteditable="true"], div[role="textbox"]'
)).find((n) => {
  const style = window.getComputedStyle(n);
  if (style.display === 'none' || style.visibility === 'hidden') return false;
  const rect = n.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
});
return {loggedOut: (hit || urlLogin) && !hasChatEditor, url: location.href, hasChatEditor};
"""
    try:
        data = page_obj.run_js(js)
        if isinstance(data, dict):
            return bool(data.get("loggedOut"))
    except Exception:
        pass
    try:
        url = str(getattr(page_obj, "url", "") or "").lower()
        if "sign-in" in url or "sign-up" in url or "accounts.x.ai" in url:
            return True
    except Exception:
        pass
    return False


def _open_grok_com_tab(browser_obj, page_obj, sso="", log_callback=None, cancel_callback=None):
    """Keep the register browser open; open a *new* tab to grok.com for age-gate.

    Do NOT stop_browser / restart before this — a fresh browser has no login.
    Prefer new_tab so registration cookies stay in the shared jar and the
    accounts.x.ai tab is left intact.
    """
    def _log(text):
        if log_callback:
            log_callback(text)

    if browser_obj is None and page_obj is None:
        raise RuntimeError("browser/page unavailable for grok.com tab")

    current_sso = (sso or "").strip() or _read_sso_from_page(page_obj)
    seeded = _ensure_sso_cookies_on_browser(browser_obj, page_obj, current_sso)
    if seeded:
        _log(f"[Debug] age-gate: 已写入 sso cookie 到浏览器 jar (ok≈{seeded})")

    grok_page = None
    open_errors = []

    # 1) Prefer a dedicated new tab in the same browser (shared cookie jar).
    if browser_obj is not None:
        for url in ("https://grok.com/", "https://grok.com"):
            try:
                grok_page = browser_obj.new_tab(url)
                if grok_page is not None:
                    _log(f"[*] 网页年龄确认: 新标签打开 {url}")
                    break
            except Exception as exc:
                open_errors.append(f"new_tab({url}): {exc}")
                grok_page = None

    # 2) Fallback: navigate the current tab only if new_tab failed.
    if grok_page is None and page_obj is not None:
        try:
            _log("[*] 网页年龄确认: 新标签失败，回退在当前标签打开 grok.com")
            page_obj.get("https://grok.com/")
            grok_page = page_obj
        except Exception as exc:
            open_errors.append(f"page.get: {exc}")

    if grok_page is None:
        detail = "; ".join(open_errors) or "unknown"
        raise RuntimeError(f"open grok.com tab failed: {detail}")

    # Bind as the active thread page so later refresh/send use this tab.
    try:
        _tls_set_page(grok_page)
    except Exception:
        pass
    try:
        if browser_obj is not None:
            _tls_set_browser(browser_obj)
    except Exception:
        pass

    sleep_with_cancel(2.0, cancel_callback)

    # If still logged out, re-seed cookies and hard-reload once.
    if current_sso and _page_looks_logged_out(grok_page):
        _log("[*] grok.com 未检测到登录态，重新注入 sso 并刷新")
        _ensure_sso_cookies_on_browser(browser_obj, grok_page, current_sso)
        try:
            grok_page.get("https://grok.com/")
        except Exception:
            pass
        sleep_with_cancel(2.0, cancel_callback)

    return grok_page, current_sso


def _browser_dismiss_chrome_overlays(page_obj):
    """Best-effort dismiss via Escape only — never click collapse/history/sidebar."""
    js = r"""
const steps = [];
try {
  const active = document.activeElement || document.body;
  for (const target of [active, document.body, document]) {
    try {
      target.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', code:'Escape', keyCode:27, which:27, bubbles:true, cancelable:true}));
      target.dispatchEvent(new KeyboardEvent('keyup', {key:'Escape', code:'Escape', keyCode:27, which:27, bubbles:true, cancelable:true}));
    } catch (e) {}
  }
  steps.push('esc');
} catch (e) {
  steps.push('esc-fail');
}
// Do NOT click collapse/close/sidebar buttons here — that previously hit
// "collapse 项目" / history and wrecked the composer.
return steps.join('|') || 'noop';
"""
    try:
        return str(page_obj.run_js(js) or "noop")
    except Exception as exc:
        return f"err:{exc}"


def _browser_locate_chat_editor(page_obj):
    """Mark the main chat composer and return a small status dict."""
    js = r"""
function isVisible(node) {
  if (!node) return false;
  const style = window.getComputedStyle(node);
  if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
  const rect = node.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}
function meta(node) {
  return [
    node.innerText, node.textContent, node.getAttribute('aria-label'),
    node.getAttribute('value'), node.getAttribute('placeholder'),
    node.getAttribute('data-testid'), node.getAttribute('title'),
    node.getAttribute('data-placeholder')
  ].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim().toLowerCase();
}
function inSidebarOrHistory(node) {
  let el = node;
  while (el && el !== document.body) {
    const tag = (el.tagName || '').toLowerCase();
    const role = (el.getAttribute('role') || '').toLowerCase();
    const cls = (el.className && el.className.toString ? el.className.toString() : '').toLowerCase();
    const id = (el.id || '').toLowerCase();
    const aria = (el.getAttribute('aria-label') || '').toLowerCase();
    if (tag === 'aside' || tag === 'nav') return true;
    if (role === 'navigation' || role === 'complementary' || role === 'listbox') return true;
    if (
      cls.includes('sidebar') || cls.includes('side-bar') || cls.includes('history')
      || cls.includes('chat-list') || cls.includes('thread-list')
      || id.includes('sidebar') || id.includes('history')
      || aria.includes('history') || aria.includes('历史') || aria.includes('conversations')
    ) return true;
    try {
      const r = el.getBoundingClientRect();
      if (r.left < 12 && r.width > 0 && r.width <= 360 && r.height > window.innerHeight * 0.45
          && r.width < window.innerWidth * 0.42) return true;
    } catch (e) {}
    el = el.parentElement;
  }
  return false;
}
function editorValue(node) {
  if (!node) return '';
  if (node.tagName === 'TEXTAREA' || node.tagName === 'INPUT') return (node.value || '').trim();
  return ((node.innerText || node.textContent || '') + '').replace(/\s+/g, ' ').trim();
}
// Clear previous marks
document.querySelectorAll('[data-gr-send-target]').forEach((n) => n.removeAttribute('data-gr-send-target'));
document.querySelectorAll('[data-gr-send-btn]').forEach((n) => n.removeAttribute('data-gr-send-btn'));

const SEL = [
  'textarea',
  '[contenteditable="true"]',
  '[contenteditable=""]',
  '[contenteditable]',
  'div[role="textbox"]',
  'p[data-placeholder]',
  '[data-testid*="prompt" i]',
  '[data-testid*="composer" i]',
  '[data-testid*="chat-input" i]',
].join(', ');
// Prefer the real Grok composer inside #grok-content-area form
const scopedRoots = [
  document.querySelector('#grok-content-area form'),
  document.querySelector('#grok-content-area main form'),
  document.querySelector('#grok-content-area'),
  document.querySelector('main form'),
  document.querySelector('form'),
  document,
].filter(Boolean);
let editors = [];
const seen = new Set();
for (const root of scopedRoots) {
  for (const n of Array.from(root.querySelectorAll(SEL))) {
    if (seen.has(n)) continue;
    seen.add(n);
    if (!isVisible(n)) continue;
    // Tiny zero-height mirrors / offscreen helpers
    const r = n.getBoundingClientRect();
    if (r.width < 80 || r.height < 12) continue;
    if (r.top < 0 || r.bottom > window.innerHeight + 40) continue;
    if (inSidebarOrHistory(n)) continue;
    // Skip pure search boxes in the top chrome
    const m = meta(n);
    if ((m.includes('search') || m.includes('搜索')) && r.top < 120 && r.height < 48) continue;
    editors.push(n);
  }
  if (editors.length) break;
}
if (!editors.length) {
  // Last resort: largest visible contenteditable/textarea on page center
  editors = Array.from(document.querySelectorAll('textarea, [contenteditable], div[role="textbox"]'))
    .filter((n) => {
      if (!isVisible(n)) return false;
      const r = n.getBoundingClientRect();
      return r.width >= 200 && r.height >= 24 && r.left > 80;
    });
}
if (!editors.length) return {ok:false, reason:'no-editor', count: seen.size};

// Prefer bottom-most large composer (main chat input)
editors.sort((a, b) => {
  const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
  const score = (r) => (r.top * 2 + r.width + r.height * 3);
  return score(rb) - score(ra);
});
const editor = editors[0];
editor.setAttribute('data-gr-send-target', '1');
const r = editor.getBoundingClientRect();
return {
  ok: true,
  tag: editor.tagName,
  value: editorValue(editor).slice(0, 40),
  left: Math.round(r.left), top: Math.round(r.top),
  w: Math.round(r.width), h: Math.round(r.height),
  ph: (editor.getAttribute('placeholder') || editor.getAttribute('data-placeholder') || '').slice(0, 40),
  scoped: !!(editor.closest && editor.closest('#grok-content-area')),
  ce: editor.getAttribute('contenteditable'),
  role: editor.getAttribute('role') || '',
};
"""
    try:
        data = page_obj.run_js(js)
        return data if isinstance(data, dict) else {"ok": False, "reason": str(data)}
    except Exception as exc:
        return {"ok": False, "reason": f"err:{exc}"}


def _browser_fill_chat_editor(page_obj, message="你好"):
    """Fill the marked composer. Prefer real CDP/Drission input over synthetic JS."""
    msg = str(message or "你好")
    # Prefer Drission element input (trusted path)
    try:
        ele = page_obj.ele("css:[data-gr-send-target='1']", timeout=1.5)
        if ele is not None:
            try:
                ele.click()
            except Exception:
                pass
            try:
                ele.clear(by_js=False)
            except Exception:
                try:
                    ele.clear()
                except Exception:
                    pass
            try:
                ele.input(msg, clear=True)
                return "filled-ele"
            except TypeError:
                ele.input(msg)
                return "filled-ele"
            except Exception:
                pass
    except Exception:
        pass

    # CDP insertText fallback
    try:
        page_obj.run_cdp("Input.insertText", text=msg)
        return "filled-cdp"
    except Exception:
        pass

    # Last resort: JS set value (may not arm React send button)
    js = r"""
const msg = arguments[0];
const editor = document.querySelector('[data-gr-send-target="1"]');
if (!editor) return 'no-editor';
editor.focus();
if (editor.tagName === 'TEXTAREA' || editor.tagName === 'INPUT') {
  const native = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set
    || Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
  if (native) native.call(editor, msg); else editor.value = msg;
  editor.dispatchEvent(new Event('input', { bubbles: true }));
  editor.dispatchEvent(new Event('change', { bubbles: true }));
} else {
  try {
    document.execCommand('selectAll', false, null);
    document.execCommand('insertText', false, msg);
  } catch (e) {
    editor.textContent = msg;
    editor.dispatchEvent(new InputEvent('input', { bubbles: true, data: msg, inputType: 'insertText' }));
  }
}
return 'filled-js';
"""
    try:
        return str(page_obj.run_js(js, msg) or "filled-js")
    except Exception as exc:
        return f"err:{exc}"


def _browser_press_enter_trusted(page_obj):
    """Send a real Enter key via CDP / Actions (isTrusted), not synthetic JS events."""
    # Focus editor first
    try:
        ele = page_obj.ele("css:[data-gr-send-target='1']", timeout=0.8)
        if ele is not None:
            try:
                ele.click()
            except Exception:
                pass
            try:
                ele.focus()
            except Exception:
                pass
    except Exception:
        pass

    # Prefer Actions (trusted OS-level key events via CDP under the hood).
    try:
        page_obj.actions.key_down("Enter").key_up("Enter")
        return "enter-actions"
    except Exception:
        pass

    # CDP key events fallback
    try:
        page_obj.run_cdp(
            "Input.dispatchKeyEvent",
            type="keyDown",
            windowsVirtualKeyCode=13,
            code="Enter",
            key="Enter",
            text="\r",
            unmodifiedText="\r",
        )
        try:
            page_obj.run_cdp(
                "Input.dispatchKeyEvent",
                type="char",
                windowsVirtualKeyCode=13,
                code="Enter",
                key="Enter",
                text="\r",
                unmodifiedText="\r",
            )
        except Exception:
            pass
        page_obj.run_cdp(
            "Input.dispatchKeyEvent",
            type="keyUp",
            windowsVirtualKeyCode=13,
            code="Enter",
            key="Enter",
        )
        return "enter-cdp"
    except Exception as exc:
        return f"enter-fail:{exc}"


def _browser_click_strict_send_button(page_obj):
    """Click the known Grok chat submit button only.

    Live DOM (2026-07-13, zh UI):
      <button type="submit" aria-label="提交" data-testid="chat-submit">...</button>
    inside ``#grok-content-area form``.

    Order:
      1) Drission click on exact CSS selectors (trusted)
      2) JS click on the same exact selectors
    Never score nearby icons (fullscreen/history/attach).
    """
    # 1) Real element click via DrissionPage
    selectors = (
        "css:button[data-testid='chat-submit']",
        "css:#grok-content-area button[data-testid='chat-submit']",
        "css:#grok-content-area form button[type='submit']",
        "css:button[type='submit'][aria-label='提交']",
        "css:button[type='submit'][aria-label='Send']",
        "css:button[type='submit'][aria-label='发送']",
        "xpath://button[@data-testid='chat-submit']",
        "xpath://*[@id='grok-content-area']//form//button[@type='submit']",
    )
    for sel in selectors:
        try:
            ele = page_obj.ele(sel, timeout=0.6)
        except Exception:
            ele = None
        if ele is None:
            continue
        try:
            # Skip disabled
            try:
                disabled = ele.attr("disabled")
                aria_dis = ele.attr("aria-disabled")
                if disabled is not None or str(aria_dis or "").lower() == "true":
                    continue
            except Exception:
                pass
            try:
                ele.scroll.to_see()
            except Exception:
                pass
            try:
                ele.click()
            except Exception:
                # force JS click on this exact element only
                try:
                    page_obj.run_js("arguments[0].click();", ele)
                except Exception:
                    continue
            return f"clicked-send:{sel}"
        except Exception:
            continue

    # 2) Exact JS selectors only (no fuzzy geometry scan)
    js = r"""
function isVisible(node) {
  if (!node) return false;
  const style = window.getComputedStyle(node);
  if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
  const rect = node.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}
function tryClick(node, tag) {
  if (!node || !isVisible(node)) return '';
  if (node.disabled || node.getAttribute('aria-disabled') === 'true') return '';
  try { node.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' }); } catch (e) {}
  try {
    node.focus();
    node.click();
    const r = node.getBoundingClientRect();
    return 'clicked-send:' + tag + '@' + Math.round(r.left) + ',' + Math.round(r.top);
  } catch (e) {
    return '';
  }
}
const selectors = [
  ["button[data-testid='chat-submit']", "testid"],
  ["#grok-content-area button[data-testid='chat-submit']", "area-testid"],
  ["#grok-content-area form button[type='submit']", "form-submit"],
  ["button[type='submit'][aria-label='提交']", "aria-提交"],
  ["button[type='submit'][aria-label='Send']", "aria-Send"],
  ["button[type='submit'][aria-label='发送']", "aria-发送"],
  ["button[type='submit'][aria-label='Submit']", "aria-Submit"],
];
for (const [sel, tag] of selectors) {
  const nodes = Array.from(document.querySelectorAll(sel));
  for (const n of nodes) {
    const res = tryClick(n, tag);
    if (res) return res;
  }
}
// Last: form.requestSubmit inside grok content area
const form = document.querySelector('#grok-content-area form') || document.querySelector('form');
if (form && typeof form.requestSubmit === 'function') {
  try {
    form.requestSubmit();
    return 'clicked-send:form.requestSubmit';
  } catch (e) {
    try { form.submit(); return 'clicked-send:form.submit'; } catch (e2) {}
  }
}
return 'no-explicit-send';
"""
    try:
        return str(page_obj.run_js(js) or "null")
    except Exception as exc:
        return f"err:{exc}"


def _browser_editor_value(page_obj) -> str:
    js = r"""
const editor = document.querySelector('[data-gr-send-target="1"]');
if (!editor) return '';
if (editor.tagName === 'TEXTAREA' || editor.tagName === 'INPUT') return (editor.value || '').trim();
return ((editor.innerText || editor.textContent || '') + '').replace(/\s+/g, ' ').trim();
"""
    try:
        return str(page_obj.run_js(js) or "").strip()
    except Exception:
        return ""


def _browser_send_chat_message(page_obj, message="你好"):
    """Fill chat composer → Enter → exact ``chat-submit`` button.

    Live Grok submit control (zh):
      button[data-testid=chat-submit][type=submit][aria-label=提交]
    Do not scan/score other icon buttons (history/fullscreen).
    """
    msg = str(message or "你好").strip() or "你好"
    steps = []

    try:
        dismiss = _browser_dismiss_chrome_overlays(page_obj)
        steps.append(f"dismiss:{dismiss}")
    except Exception as exc:
        steps.append(f"dismiss-err:{exc}")

    loc = _browser_locate_chat_editor(page_obj)
    if not loc.get("ok"):
        return "no-editor|" + "|".join(steps)

    existing = str(loc.get("value") or "").strip()
    if existing == msg or existing.endswith(msg):
        steps.append("already-filled")
    else:
        fill_res = _browser_fill_chat_editor(page_obj, msg)
        steps.append(f"fill:{fill_res}")
        loc2 = _browser_locate_chat_editor(page_obj)
        if not loc2.get("ok"):
            return "lost-editor|" + "|".join(steps)

    before = _browser_editor_value(page_obj)
    if not before:
        # Fill may not have stuck; try one more real input
        fill2 = _browser_fill_chat_editor(page_obj, msg)
        steps.append(f"refill:{fill2}")
        before = _browser_editor_value(page_obj)
    steps.append(f"before:{before[:20]}")
    if not before:
        return "empty-editor|" + "|".join(steps)

    # 1) Enter right after typing
    enter_res = _browser_press_enter_trusted(page_obj)
    steps.append(f"enter:{enter_res}")
    try:
        time.sleep(0.45)
    except Exception:
        pass
    after = _browser_editor_value(page_obj)
    steps.append(f"after:{after[:20]}")
    if before and (not after or len(after) < len(before)):
        return "enter-sent|" + "|".join(steps)

    # 2) Exact submit button only
    click_res = _browser_click_strict_send_button(page_obj)
    steps.append(f"btn:{click_res}")
    try:
        time.sleep(0.45)
    except Exception:
        pass
    after2 = _browser_editor_value(page_obj)
    steps.append(f"after2:{after2[:20]}")
    if before and (not after2 or len(after2) < len(before)):
        return "clicked-send|" + "|".join(steps)
    if str(click_res).startswith("clicked-send"):
        return "clicked-send-pending|" + "|".join(steps)

    return "send-uncertain|" + "|".join(steps)


def _browser_handle_age_dialogs(page_obj, birth_year=2000):
    """Click 继续 then 保存 on age confirm. Do NOT type the year by default.

    Proven UI (2026-07-13):
      1) birth year already shows 2000 (default / preselected) + 继续
      2) dialog: 出生年份：2000 / 请确认... / 取消 / 保存

    Year input is only a fallback when the value is empty/wrong AND Continue
    stays disabled. Click targets prefer short-label real <button>s inside
    dialogs so we never select the upper dialog copy.
    """
    js = r"""
const year = String(arguments[0]);
function isVisible(node) {
  if (!node) return false;
  const style = window.getComputedStyle(node);
  if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
  const rect = node.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}
// Own label only — avoid parent containers whose innerText includes children.
function labelOf(node) {
  if (!node) return '';
  const aria = (node.getAttribute('aria-label') || '').trim();
  const value = (node.getAttribute('value') || '').trim();
  const testid = (node.getAttribute('data-testid') || '').trim();
  // Prefer direct text nodes / small child spans over full subtree dump.
  let own = '';
  try {
    const parts = [];
    for (const child of Array.from(node.childNodes || [])) {
      if (child.nodeType === Node.TEXT_NODE) {
        const t = (child.textContent || '').replace(/\s+/g, ' ').trim();
        if (t) parts.push(t);
      } else if (child.nodeType === Node.ELEMENT_NODE) {
        const tag = (child.tagName || '').toLowerCase();
        // allow tiny icon/span labels, skip nested interactive widgets
        if (['script', 'style', 'svg', 'path', 'button', 'input', 'textarea', 'select'].includes(tag)) continue;
        const t = ((child.innerText || child.textContent || '') + '').replace(/\s+/g, ' ').trim();
        if (t && t.length <= 24) parts.push(t);
      }
    }
    own = parts.join(' ').replace(/\s+/g, ' ').trim();
  } catch (e) {
    own = '';
  }
  if (!own) {
    own = ((node.innerText || node.textContent || '') + '').replace(/\s+/g, ' ').trim();
  }
  // Hard cap: real action buttons are short. Long blobs are dialog shells.
  if (own.length > 24) own = own.slice(0, 24);
  return [own, aria, value, testid].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
}
function compact(s) {
  return String(s || '').replace(/\s+/g, '').toLowerCase();
}
function inDialog(node) {
  return !!(node && node.closest && node.closest(
    '[role="dialog"], dialog, [data-state="open"], [aria-modal="true"], .modal, [class*="Modal"], [class*="Dialog"]'
  ));
}
function isRealButton(node) {
  if (!node) return false;
  const tag = (node.tagName || '').toUpperCase();
  if (tag === 'BUTTON') return true;
  if (tag === 'INPUT') {
    const type = (node.getAttribute('type') || '').toLowerCase();
    return type === 'submit' || type === 'button';
  }
  // role=button only if the label itself is short (not a big wrapper)
  if ((node.getAttribute('role') || '').toLowerCase() === 'button') {
    const lab = labelOf(node);
    return lab.length > 0 && lab.length <= 16;
  }
  return false;
}
function clickPrecise(node) {
  if (!node) return false;
  try { node.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' }); } catch (e) {}
  try {
    const rect = node.getBoundingClientRect();
    const x = rect.left + Math.min(Math.max(rect.width / 2, 2), Math.max(rect.width - 2, 2));
    const y = rect.top + Math.min(Math.max(rect.height / 2, 2), Math.max(rect.height - 2, 2));
    const opts = { bubbles: true, cancelable: true, view: window, clientX: x, clientY: y, button: 0 };
    node.dispatchEvent(new MouseEvent('pointerdown', opts));
    node.dispatchEvent(new MouseEvent('mousedown', opts));
    node.dispatchEvent(new MouseEvent('pointerup', opts));
    node.dispatchEvent(new MouseEvent('mouseup', opts));
    node.dispatchEvent(new MouseEvent('click', opts));
    return true;
  } catch (e) {
    try { node.click(); return true; } catch (e2) { return false; }
  }
}
function currentValue(node) {
  if (!node) return '';
  try {
    if (node.tagName === 'SELECT') {
      const opt = node.selectedOptions && node.selectedOptions[0];
      return String((opt && (opt.value || opt.textContent)) || node.value || '').trim();
    }
    return String(node.value || node.getAttribute('aria-valuenow') || node.textContent || '').trim();
  } catch (e) {
    return '';
  }
}
function looksLikeYearField(node) {
  if (!node) return false;
  const tag = (node.tagName || '').toUpperCase();
  const type = (node.getAttribute('type') || '').toLowerCase();
  const meta = (
    labelOf(node) + ' ' +
    (node.getAttribute('name') || '') + ' ' +
    (node.getAttribute('id') || '') + ' ' +
    (node.getAttribute('placeholder') || '') + ' ' +
    (node.getAttribute('autocomplete') || '')
  ).toLowerCase();
  // Never touch chat composer / search
  if (meta.includes('ask') || meta.includes('message') || meta.includes('prompt')
      || meta.includes('搜索') || meta.includes('search') || meta.includes('email')) {
    return false;
  }
  if (tag === 'TEXTAREA') return false;
  if (type === 'password' || type === 'email' || type === 'checkbox' || type === 'radio' || type === 'hidden') {
    return false;
  }
  // Strong year signals only — do not treat every text/number box as birth year.
  if (type === 'date' || type === 'month') return true;
  if (meta.includes('birth') || meta.includes('year of birth') || meta.includes('出生')
      || meta.includes('生日') || meta.includes('birthyear') || meta.includes('birth-year')
      || meta.includes('birth_year') || meta.includes('yyyy')) {
    return true;
  }
  // number/spinbutton with 4-digit year-like value already present
  const val = currentValue(node);
  if ((type === 'number' || node.getAttribute('role') === 'spinbutton') && /^\d{4}$/.test(val)) {
    return true;
  }
  if (tag === 'SELECT') {
    const opts = Array.from(node.options || []).map((o) => String(o.value || o.textContent || '').trim());
    if (opts.some((o) => /^\d{4}$/.test(o))) return true;
  }
  return false;
}

const body = ((document.body && document.body.innerText) || '').replace(/\s+/g, ' ').trim();
const lower = body.toLowerCase();
const agey = lower.includes('birth') || lower.includes('age') || body.includes('生日')
  || body.includes('年龄') || body.includes('出生') || body.includes('出生年份')
  || lower.includes('year of birth') || lower.includes('date of birth');
// Second-step confirm dialog (保存), not the first-step year picker.
const secondConfirm = body.includes('之后无法更改') || lower.includes('cannot be changed')
  || (body.includes('出生年份') && (body.includes('确认') || body.includes('保存') || lower.includes('confirm')));
const confirmContext = secondConfirm || agey;
const steps = [];

const allButtons = Array.from(document.querySelectorAll('button, input[type="submit"], input[type="button"], [role="button"]'))
  .filter((n) => isVisible(n) && isRealButton(n));
const enabledButtons = allButtons.filter((n) => !n.disabled && n.getAttribute('aria-disabled') !== 'true');

// ---- Second-confirm Save: exact short label only ----
if (confirmContext) {
  const saveCandidates = enabledButtons.map((n) => {
    const raw = labelOf(n);
    const c = compact(raw);
    let score = 0;
    if (c === '保存' || c === 'save') score += 100;
    else if (secondConfirm && (c === '确认' || c === 'confirm' || c === '确定')) score += 40;
    else return null;
    if ((n.tagName || '').toUpperCase() === 'BUTTON') score += 20;
    if (inDialog(n)) score += 30;
    try {
      const parent = n.parentElement;
      if (parent) {
        const sibText = compact(parent.innerText || '');
        if (sibText.includes('取消') || sibText.includes('cancel')) score += 15;
      }
    } catch (e) {}
    try {
      const rect = n.getBoundingClientRect();
      if (rect.width > 0 && rect.width <= 220 && rect.height > 0 && rect.height <= 64) score += 10;
      if (rect.width > 360 || rect.height > 80) score -= 40;
    } catch (e) {}
    if (raw.length > 8) score -= 20;
    return { n, raw, score };
  }).filter(Boolean).sort((a, b) => b.score - a.score);

  if (saveCandidates[0] && saveCandidates[0].score >= 100) {
    clickPrecise(saveCandidates[0].n);
    return 'click-save:' + saveCandidates[0].raw.replace(/\s+/g, ' ').slice(0, 20);
  }
}

// Only when age UI is actually present — never click sidebar/search/etc.
	if (!agey && !secondConfirm) {
	  return 'no-age-ui';
	}

	// ---- First-step Continue: click default year as-is (usually already 2000) ----
	const preferExact = ['继续', 'continue', '确认', 'confirm', '确定', 'done', '完成', 'next', '下一步', '同意', 'agree'];
	const avoid = ['取消', 'cancel', '关闭', 'close', '忽略', 'dismiss', 'upgrade', '升级', '连接', 'connect', '保存', 'save',
	  '搜索', 'search', '侧边栏', 'sidebar', '历史', 'history', '切换', '新建', 'newchat', '私密', 'private', 'collapse'];
	function rankContinue(pool) {
	  return pool.map((n) => {
	    const raw = labelOf(n);
	    const meta = compact(raw);
	    if (!meta || meta.length > 16) return null;
	    let score = 0;
	    let matched = false;
	    for (const p of preferExact) {
	      const pc = compact(p);
	      if (meta === pc) { score += 30; matched = true; }
	      else if (meta.includes(pc) && meta.length <= 8) { score += 12; matched = true; }
	    }
	    // Must match a continue-like label — bare BUTTON bonus alone used to
	    // click "切换侧边栏" / "搜索" when no age dialog was open.
	    if (!matched) return null;
	    for (const a of avoid) {
	      if (meta === compact(a) || meta.includes(compact(a))) score -= 50;
	    }
	    if ((n.tagName || '').toUpperCase() === 'BUTTON') score += 8;
	    if (inDialog(n)) score += 12;
	    try {
	      const rect = n.getBoundingClientRect();
	      if (rect.width > 360 || rect.height > 80) score -= 40;
	      if (rect.left < 120) score -= 40;
	    } catch (e) {}
	    return score >= 30 ? { n, raw, score } : null;
	  }).filter(Boolean).sort((a, b) => b.score - a.score);
	}

	const ranked = rankContinue(enabledButtons);
	if (ranked[0]) {
	  clickPrecise(ranked[0].n);
	  steps.push('click:' + ranked[0].raw.replace(/\s+/g, ' ').slice(0, 40));
	  return steps.join('|') || 'clicked';
	}

	// ---- Fallback only: year empty/wrong AND Continue disabled → then fill once ----
const yearFields = Array.from(document.querySelectorAll('input, select, [role="spinbutton"]'))
  .filter((n) => isVisible(n) && looksLikeYearField(n));
const needFill = yearFields.some((n) => {
  const val = currentValue(n);
  if (!val) return true;
  if (/^\d{4}$/.test(val) && val !== year) return true;
  if (n.getAttribute('type') === 'date' && !String(val).startsWith(year)) return true;
  return false;
});
const continueDisabled = rankContinue(allButtons).some((x) => {
  const n = x.n;
  return n.disabled || n.getAttribute('aria-disabled') === 'true';
});

if (agey && needFill && (continueDisabled || !ranked.length) && yearFields.length) {
  for (const n of yearFields) {
    const val = currentValue(n);
    // Already correct — leave it alone.
    if (val === year || (n.getAttribute('type') === 'date' && String(val).startsWith(year))) {
      steps.push('year-ok:' + val);
      continue;
    }
    if (n.tagName === 'SELECT') {
      const opts = Array.from(n.options || []);
      const hit = opts.find((o) => String(o.value) === year || String(o.textContent || '').trim() === year);
      if (hit) {
        n.value = hit.value;
        n.dispatchEvent(new Event('change', { bubbles: true }));
        steps.push('select-year');
      }
      continue;
    }
    const type = (n.getAttribute('type') || '').toLowerCase();
    const native = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
    let next = year;
    if (type === 'date') next = year + '-06-15';
    if (native) native.call(n, next); else n.value = next;
    n.dispatchEvent(new Event('input', { bubbles: true }));
    n.dispatchEvent(new Event('change', { bubbles: true }));
    steps.push('fill-fallback:' + (n.name || n.id || type || 'input') + '=' + next);
  }
  // Retry continue after the rare fill.
  const ranked2 = rankContinue(
    allButtons.filter((n) => !n.disabled && n.getAttribute('aria-disabled') !== 'true')
  );
  if (ranked2[0]) {
    clickPrecise(ranked2[0].n);
    steps.push('click:' + ranked2[0].raw.replace(/\s+/g, ' ').slice(0, 40));
    return steps.join('|') || 'clicked';
  }
  if (steps.length) return steps.join('|');
}

if (!agey && !steps.length) return 'no-age-ui';
return steps.join('|') || ('agey-no-action:' + body.slice(0, 160));
"""
    try:
        return str(page_obj.run_js(js, int(birth_year)) or "null")
    except Exception as exc:
        return f"err:{exc}"


def _browser_age_gate_probe(page_obj):
    js = r"""
function isVisible(node) {
  if (!node) return false;
  const style = window.getComputedStyle(node);
  if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
  const rect = node.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}
const body = ((document.body && document.body.innerText) || '').replace(/\s+/g, ' ').trim();
const lower = body.toLowerCase();
const dialogs = Array.from(document.querySelectorAll('[role="dialog"], dialog, [data-state="open"]'))
  .filter(isVisible)
  .map((n) => (n.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 200));
const agey = lower.includes('birth') || body.includes('生日') || body.includes('年龄')
  || body.includes('出生') || body.includes('出生年份') || lower.includes('year of birth');
const hasSave = !!Array.from(document.querySelectorAll('button, input[type="submit"], input[type="button"], [role="button"]'))
  .filter(isVisible)
  .find((n) => {
    // Exact short label only — ignore big containers whose subtree contains 保存
    const aria = (n.getAttribute('aria-label') || '').replace(/\s+/g, '');
    let own = '';
    for (const child of Array.from(n.childNodes || [])) {
      if (child.nodeType === Node.TEXT_NODE) {
        const t = (child.textContent || '').replace(/\s+/g, '').trim();
        if (t) own += t;
      } else if (child.nodeType === Node.ELEMENT_NODE) {
        const tag = (child.tagName || '').toLowerCase();
        if (['script', 'style', 'svg', 'path', 'button'].includes(tag)) continue;
        const t = ((child.innerText || child.textContent || '') + '').replace(/\s+/g, '').trim();
        if (t && t.length <= 16) own += t;
      }
    }
    if (!own) own = ((n.innerText || n.textContent || '') + '').replace(/\s+/g, '').trim();
    if (own.length > 16) return false;
    const t = (own || aria).toLowerCase();
    return t === '保存' || t === 'save';
  });
const chatOk = /\/c\/[0-9a-f-]{8,}/i.test(location.pathname)
  || body.includes("I'm glad") || body.includes('我很高兴') || body.includes('有什么可以')
  || (body.includes('你好') && (body.includes('Grok') || body.includes('assist') || body.includes('帮助')));
return {
  url: location.href,
  agey: agey,
  hasSave: hasSave,
  chatOk: chatOk,
  dialogs: dialogs.slice(0, 5),
  body: body.slice(0, 240),
};
"""
    try:
        data = page_obj.run_js(js)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def complete_browser_age_gate(
    sso="",
    log_callback=None,
    cancel_callback=None,
    message=None,
    birth_year=None,
    timeout=None,
):
    """After registration SSO: keep browser open, open grok.com tab, age-confirm.

    Important:
      - Do NOT close/restart the register browser first — a fresh browser has no login.
      - Open a *new tab* on the same Chromium so cookie jar (sso) is shared.
      - Then send a chat message → birth-year UI → 继续 → 保存.

    Returns (ok: bool, sso: str, detail: str).
    """
    if not config.get("browser_age_gate", True):
        return True, sso or "", "browser_age_gate disabled"

    page_obj = _tls_get_page()
    browser_obj = _tls_get_browser()
    if page_obj is None or browser_obj is None:
        try:
            # Only start if nothing is running. Never replace an existing logged-in browser.
            start_browser(log_callback=log_callback)
            page_obj = _tls_get_page()
            browser_obj = _tls_get_browser()
        except Exception as exc:
            return False, sso or "", f"browser unavailable: {exc}"
    if page_obj is None and browser_obj is None:
        return False, sso or "", "page/browser is None"

    msg = message if message is not None else _age_gate_message()
    year = int(birth_year if birth_year is not None else _age_gate_birth_year())
    try:
        limit = float(timeout if timeout is not None else config.get("age_gate_timeout_sec", 45) or 45)
    except Exception:
        limit = 45.0
    limit = max(15.0, min(limit, 180.0))
    deadline = time.time() + limit
    current_sso = (sso or "").strip() or _read_sso_from_page(page_obj)

    def _log(text):
        if log_callback:
            log_callback(text)

    try:
        _log(f"[*] 网页年龄确认: 注册浏览器保持打开，新标签进 grok.com 发送「{msg}」(出生年={year})")
        page_obj, current_sso = _open_grok_com_tab(
            browser_obj,
            page_obj,
            sso=current_sso,
            log_callback=log_callback,
            cancel_callback=cancel_callback,
        )
        # Keep a stable handle so refresh_active_page cannot steal focus back to
        # the accounts.x.ai registration tab mid-loop.
        grok_tab = page_obj
    except Exception as exc:
        return False, current_sso, f"open grok.com failed: {exc}"

    sent = False
    saved = False
    continued = False
    last_detail = ""
    rounds = 0
    reopened = False

    while time.time() < deadline:
        raise_if_cancelled(cancel_callback)
        rounds += 1
        # Stick to the grok.com tab; do not call refresh_active_page() which
        # blindly picks tabs[-1] and can jump away mid age-gate.
        page_obj = grok_tab or _tls_get_page() or page_obj
        try:
            _tls_set_page(page_obj)
        except Exception:
            pass

        if _page_looks_logged_out(page_obj) and current_sso and not reopened:
            _log("[!] grok.com 仍像未登录，再次注入 sso 并重开标签")
            try:
                page_obj, current_sso = _open_grok_com_tab(
                    browser_obj or _tls_get_browser(),
                    page_obj,
                    sso=current_sso,
                    log_callback=log_callback,
                    cancel_callback=cancel_callback,
                )
                grok_tab = page_obj
                reopened = True
            except Exception as reopen_exc:
                last_detail = f"reopen:{reopen_exc}"
                _log(f"[Debug] age-gate reopen failed: {reopen_exc}")

        probe = _browser_age_gate_probe(page_obj)
        if probe.get("chatOk") and not probe.get("agey") and not probe.get("hasSave"):
            current_sso = _read_sso_from_page(page_obj) or current_sso
            _log("[+] 网页年龄确认完成（已进入对话）")
            return True, current_sso, "chat-ok"

        # Only (re)send when never attempted, or previous attempt clearly failed.
        # Do NOT re-type on fixed schedule — that was flooding 你好 + misclicks.
        send_failed = (not sent) or str(last_detail).startswith(
            ("send:no-editor", "send:lost-editor", "send:err:", "send:send-uncertain")
        )
        if send_failed and (not sent or rounds in (1, 3, 6)):
            send_res = _browser_send_chat_message(page_obj, msg)
            last_detail = f"send:{send_res}"
            s = str(send_res)
            if s.startswith(("enter-sent", "clicked-send", "send-uncertain", "clicked-send-pending")):
                sent = True
            elif s.startswith(("no-editor", "lost-editor", "err:")):
                sent = False
            else:
                # Unknown status — treat as attempted so we don't spam retype
                sent = True
            _log(f"[Debug] age-gate send: {send_res}")
            if s.startswith("no-editor"):
                sleep_with_cancel(2.0, cancel_callback)
            else:
                sleep_with_cancel(1.2, cancel_callback)

        age_res = _browser_handle_age_dialogs(page_obj, year)
        last_detail = f"age:{age_res}"
        if age_res and age_res != "no-age-ui":
            _log(f"[Debug] age-gate action: {age_res}")
        if "click-save" in age_res or age_res == "click-save":
            saved = True
        if "继续" in age_res or "continue" in age_res.lower():
            continued = True
        sleep_with_cancel(1.0, cancel_callback)

        # Second pass quickly catches the 保存 dialog after 继续.
        age_res2 = _browser_handle_age_dialogs(page_obj, year)
        if age_res2 and age_res2 != "no-age-ui":
            _log(f"[Debug] age-gate action2: {age_res2}")
            last_detail = f"age2:{age_res2}"
        if "click-save" in age_res2 or age_res2 == "click-save":
            saved = True
        sleep_with_cancel(1.2, cancel_callback)

        probe = _browser_age_gate_probe(page_obj)
        if saved and not probe.get("agey") and not probe.get("hasSave"):
            # After save, message usually goes out; wait briefly for chat url/reply.
            for _ in range(6):
                raise_if_cancelled(cancel_callback)
                sleep_with_cancel(1.0, cancel_callback)
                probe = _browser_age_gate_probe(page_obj)
                if probe.get("chatOk") or (
                    not probe.get("agey") and not probe.get("hasSave") and sent
                ):
                    current_sso = _read_sso_from_page(page_obj) or current_sso
                    _log("[+] 网页年龄确认完成（已保存出生年）")
                    return True, current_sso, "saved"
            current_sso = _read_sso_from_page(page_obj) or current_sso
            _log("[+] 网页年龄确认：已点击保存")
            return True, current_sso, "saved-no-chat-yet"

        if (
            sent
            and not probe.get("agey")
            and not probe.get("hasSave")
            and age_res == "no-age-ui"
            and age_res2 == "no-age-ui"
            and rounds >= 4
        ):
            # Possibly already age-verified; treat as soft success.
            current_sso = _read_sso_from_page(page_obj) or current_sso
            _log("[*] 未检测到年龄弹窗，可能已确认过")
            return True, current_sso, "no-age-ui"

    current_sso = _read_sso_from_page(page_obj) or current_sso
    detail = f"timeout after {rounds} rounds; last={last_detail}; continued={continued}; saved={saved}"
    _log(f"[!] 网页年龄确认超时: {detail}")
    return False, current_sso, detail


SIGNUP_URL = "https://accounts.x.ai/sign-up?redirect=grok-com"

# Thread-local browser/page for multi-thread CLI safety.
_tls = threading.local()
_browser_registry_lock = threading.Lock()
_all_thread_browsers = []


def _register_thread_browser(b):
    if b is None:
        return
    with _browser_registry_lock:
        if all(x is not b for x in _all_thread_browsers):
            _all_thread_browsers.append(b)


def _unregister_thread_browser(b):
    if b is None:
        return
    with _browser_registry_lock:
        _all_thread_browsers[:] = [x for x in _all_thread_browsers if x is not b]


def _tls_get_browser():
    return getattr(_tls, "browser", None)


def _tls_set_browser(value):
    old = getattr(_tls, "browser", None)
    if old is not None and old is not value:
        _unregister_thread_browser(old)
    _tls.browser = value
    if value is not None:
        _register_thread_browser(value)
    return value


def _tls_get_page():
    return getattr(_tls, "page", None)


def _tls_set_page(value):
    _tls.page = value
    return value


def _tls_get_proxy_bridge():
    return getattr(_tls, "proxy_bridge", None)


def _tls_set_proxy_bridge(value):
    _tls.proxy_bridge = value
    return value


def _tls_get_browser_started_with_proxy():
    return bool(getattr(_tls, "browser_started_with_proxy", False))


def _tls_set_browser_started_with_proxy(value: bool):
    _tls.browser_started_with_proxy = bool(value)
    return _tls.browser_started_with_proxy


def _stop_browser_proxy_bridge():
    bridge = _tls_get_proxy_bridge()
    if bridge is not None:
        try:
            bridge.stop()
        except Exception:
            pass
    _tls_set_proxy_bridge(None)


def _bind_thread_browser_globals():
    """Load thread-local browser/page into module globals (legacy single-thread paths)."""
    global browser, page
    browser = _tls_get_browser()
    page = _tls_get_page()
    return browser, page


def _sync_thread_browser_globals():
    """Save module globals browser/page into thread-local storage."""
    global browser, page
    _tls_set_browser(browser)
    _tls_set_page(page)


browser = None
page = None



def setup_light_theme(root):
    try:
        root.option_add("*Background", UI_BG)
        root.option_add("*Foreground", UI_FG)
        root.option_add("*selectBackground", UI_ACTIVE_BG)
        root.option_add("*selectForeground", UI_FG)
        root.option_add("*insertBackground", UI_FG)
        root.option_add("*Entry.Background", UI_ENTRY_BG)
        root.option_add("*Text.Background", UI_ENTRY_BG)
        root.option_add("*Menu.Background", UI_ENTRY_BG)
        root.option_add("*Menu.Foreground", UI_FG)
        style = ttk.Style(root)
        available = set(style.theme_names())
        if "clam" in available:
            style.theme_use("clam")
        elif "default" in available:
            style.theme_use("default")
        root.configure(bg=UI_BG)
        style.configure(".", background=UI_BG, foreground=UI_FG, fieldbackground=UI_ENTRY_BG)
        style.configure("TFrame", background=UI_BG)
        style.configure("TLabelframe", background=UI_BG, foreground=UI_FG)
        style.configure("TLabelframe.Label", background=UI_BG, foreground=UI_FG)
        style.configure("TLabel", background=UI_BG, foreground=UI_FG)
        style.configure("TCheckbutton", background=UI_BG, foreground=UI_FG)
        style.configure("TButton", background=UI_BUTTON_BG, foreground=UI_FG)
        style.configure("TEntry", fieldbackground=UI_ENTRY_BG, foreground=UI_FG)
        style.configure("TCombobox", fieldbackground=UI_ENTRY_BG, foreground=UI_FG)
        style.configure("TSpinbox", fieldbackground=UI_ENTRY_BG, foreground=UI_FG)
    except Exception:
        pass


def tk_label(parent, text="", **kwargs):
    return tk.Label(parent, text=text, bg=kwargs.pop("bg", UI_BG), fg=kwargs.pop("fg", UI_FG), **kwargs)


def tk_entry(parent, textvariable=None, width=30, **kwargs):
    return tk.Entry(
        parent,
        textvariable=textvariable,
        width=width,
        bg=UI_ENTRY_BG,
        fg=UI_FG,
        insertbackground=UI_FG,
        disabledbackground="#2f2f2f",
        disabledforeground=UI_MUTED_FG,
        highlightthickness=1,
        highlightbackground="#555555",
        relief=tk.SOLID,
        **kwargs,
    )


def tk_button(parent, text="", command=None, state=tk.NORMAL, **kwargs):
    return tk.Button(
        parent,
        text=text,
        command=command,
        state=state,
        bg=UI_BUTTON_BG,
        fg=UI_FG,
        activebackground=UI_ACTIVE_BG,
        activeforeground=UI_FG,
        disabledforeground="#777777",
        relief=tk.RAISED,
        padx=10,
        pady=3,
        **kwargs,
    )


def tk_checkbutton(parent, text="", variable=None, **kwargs):
    return tk.Checkbutton(
        parent,
        text=text,
        variable=variable,
        bg=UI_BG,
        fg=UI_FG,
        activebackground=UI_BG,
        activeforeground=UI_FG,
        selectcolor="#3d7be0",
        **kwargs,
    )


def tk_option_menu(parent, variable, values, width=12):
    menu = tk.OptionMenu(parent, variable, *values)
    menu.configure(
        width=width,
        bg=UI_ENTRY_BG,
        fg=UI_FG,
        activebackground=UI_ACTIVE_BG,
        activeforeground=UI_FG,
        highlightthickness=1,
        highlightbackground="#555555",
        relief=tk.SOLID,
    )
    menu["menu"].configure(bg=UI_ENTRY_BG, fg=UI_FG, activebackground=UI_ACTIVE_BG, activeforeground=UI_FG)
    return menu


def start_browser(log_callback=None, use_proxy=True):
    global browser, page
    # Never leave a previous thread-local Chromium alive when opening a new one.
    try:
        existing = _tls_get_browser()
    except Exception:
        existing = browser
    if existing is not None:
        try:
            stop_browser()
        except Exception:
            pass
    last_exc = None
    proxy_enabled = bool(use_proxy and get_configured_proxy())
    for attempt in range(1, 5):
        bridge = None
        try:
            browser_proxy, bridge = prepare_browser_proxy(
                use_proxy=use_proxy, log_callback=log_callback
            )
            try:
                opts = create_browser_options(
                    unique_profile=True,
                    profile_tag="reg",
                    browser_proxy=browser_proxy or "",
                )
            except TypeError:
                opts = create_browser_options()
                if browser_proxy:
                    from grok_register.cpa_xai.proxyutil import apply_browser_proxy_option

                    apply_browser_proxy_option(opts, browser_proxy)
            browser = Chromium(opts)
            tabs = browser.get_tabs()
            page = tabs[-1] if tabs else browser.new_tab()
            _tls_set_proxy_bridge(bridge)
            _tls_set_browser_started_with_proxy(bool(browser_proxy))
            _sync_thread_browser_globals()
            if log_callback and getattr(browser, "user_data_path", None):
                log_callback(f"[Debug] 当前浏览器资料目录: {browser.user_data_path}")
            if log_callback and get_configured_proxy():
                mode = "代理" if browser_proxy else "直连"
                log_callback(f"[*] 浏览器网络模式: {mode}")
            if log_callback and attempt > 1:
                log_callback(f"[*] 浏览器第 {attempt} 次启动成功")
            return browser, page
        except Exception as exc:
            last_exc = exc
            if bridge is not None:
                try:
                    bridge.stop()
                except Exception:
                    pass
            if log_callback:
                mode = "代理" if proxy_enabled else "直连"
                log_callback(f"[Debug] 浏览器{mode}启动失败(第{attempt}/4次): {exc}")
            try:
                if browser is not None:
                    browser.quit(del_data=True)
            except Exception:
                pass
            browser = None
            page = None
            _tls_set_proxy_bridge(None)
            _tls_set_browser_started_with_proxy(False)
            _sync_thread_browser_globals()
            time.sleep(min(1.5 * attempt, 4))
    raise Exception(f"浏览器启动失败，已重试4次: {last_exc}")


def stop_browser():
    global browser, page
    _bind_thread_browser_globals()
    if browser is not None:
        try:
            browser.quit(del_data=True)
        except TypeError:
            try:
                browser.quit()
            except Exception:
                pass
        except Exception:
            try:
                browser.quit()
            except Exception:
                pass
        _unregister_thread_browser(browser)
    _stop_browser_proxy_bridge()
    _tls_set_browser_started_with_proxy(False)
    browser = None
    page = None
    _sync_thread_browser_globals()


def restart_browser(log_callback=None, use_proxy=True):
    stop_browser()
    return start_browser(log_callback=log_callback, use_proxy=use_proxy)


def prepare_browser_for_next_account(log_callback=None):
    """Clear cookies/storage between accounts; restart on failure."""
    global browser, page
    _bind_thread_browser_globals()
    try:
        if page is not None:
            try:
                page.get("about:blank")
            except Exception:
                pass
            for js in (
                "try{localStorage.clear()}catch(e){}",
                "try{sessionStorage.clear()}catch(e){}",
            ):
                try:
                    page.run_js(js)
                except Exception:
                    pass
        if browser is not None:
            try:
                browser.set.cookies.clear()
            except Exception:
                try:
                    cks = browser.cookies()
                    if isinstance(cks, list):
                        for c in cks:
                            try:
                                browser.set.cookies.remove(c)
                            except Exception:
                                pass
                except Exception:
                    pass
        if log_callback:
            log_callback("[*] 浏览器会话已清理，准备下一账号")
        _sync_thread_browser_globals()
        return True
    except Exception as exc:
        if log_callback:
            log_callback(f"[Debug] 会话清理失败，重启浏览器: {exc}")
        restart_browser(log_callback=log_callback)
        return False


def shutdown_browser():
    stop_browser()
    with _browser_registry_lock:
        browsers = list(_all_thread_browsers)
        _all_thread_browsers.clear()
    for b in browsers:
        try:
            b.quit(del_data=True)
        except Exception:
            try:
                b.quit()
            except Exception:
                pass
    try:
        from grok_register.cpa_xai.browser_confirm import shutdown_mint_browsers

        shutdown_mint_browsers()
    except Exception:
        pass


def kill_orphaned_automation_browsers(log_callback=None):
    """Kill leftover Chrome processes started by DrissionPage / this project.

    Only matches automation fingerprints: autoPortData / grok_reg_chrome /
    DrissionPage temp profiles. Normal user Chrome is left alone.
    """
    log = log_callback or (lambda m: None)
    try:
        import subprocess
    except Exception:
        return 0

    if os.name != "nt":
        try:
            subprocess.run(
                ["pkill", "-f", "autoPortData|grok_reg_chrome|DrissionPage"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass
        return 0

    ps_lines = [
        "$patterns = @('autoPortData','grok_reg_chrome','DrissionPage')",
        "$killed = 0",
        "Get-CimInstance Win32_Process -Filter \"name='chrome.exe'\" | ForEach-Object {",
        "  $cmd = $_.CommandLine",
        "  if (-not $cmd) { return }",
        "  foreach ($pat in $patterns) {",
        "    if ($cmd -match $pat) {",
        "      try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop; $killed++ } catch {}",
        "      break",
        "    }",
        "  }",
        "}",
        "Write-Output $killed",
    ]
    ps = "; ".join(ps_lines)
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        n = int(out.splitlines()[-1]) if out else 0
        if n:
            log(f"[browser] killed orphaned automation chrome processes: {n}")
        else:
            log("[browser] no orphaned automation chrome found")
        return n
    except Exception as exc:
        log(f"[browser] orphan kill failed: {exc}")
        return 0

def _get_page():
    _bind_thread_browser_globals()
    return page


def mark_used(email, password=""):
    if get_email_provider() in ("outlook", "hotmail") and email:
        try:
            get_outlook_pool().mark_used(email)
        except Exception:
            pass
    return None


def mark_error(email="", reason=""):
    if get_email_provider() in ("outlook", "hotmail") and email:
        try:
            get_outlook_pool().mark_failed(email, reason=reason or "")
        except Exception:
            pass
    return None


def save_cookies_snapshot(page_obj=None, tag="snap", email=""):
    return None


PERF_FLAGS = {
    "fast": False,
    "sleep_scale": 1.0,
    "skip_debug_io": False,
    "cookie_snapshot": False,
    "async_side_effects": True,
    "browser_reuse": True,
    "browser_recycle_every": 25,
}


def configure_perf(
    *,
    fast=False,
    sleep_scale=1.0,
    skip_debug_io=False,
    cookie_snapshot=False,
    async_side_effects=True,
    browser_reuse=True,
    browser_recycle_every=25,
):
    PERF_FLAGS.update(
        {
            "fast": bool(fast),
            "sleep_scale": float(sleep_scale),
            "skip_debug_io": bool(skip_debug_io),
            "cookie_snapshot": bool(cookie_snapshot),
            "async_side_effects": bool(async_side_effects),
            "browser_reuse": bool(browser_reuse),
            "browser_recycle_every": max(1, int(browser_recycle_every)),
        }
    )
    return PERF_FLAGS

# Align TabPool with thread-local browsers so register_cli reuse checks work.
try:
    TabPool.get_browser = classmethod(lambda cls: _tls_get_browser())  # type: ignore
    TabPool.get_tab = classmethod(lambda cls, url=None: _tls_get_page())  # type: ignore
    TabPool.release_tab = classmethod(lambda cls: stop_browser())  # type: ignore
    TabPool.shutdown = classmethod(lambda cls: shutdown_browser())  # type: ignore
    TabPool.clear_session = classmethod(  # type: ignore
        lambda cls, log_callback=None: prepare_browser_for_next_account(log_callback=log_callback)
    )
except Exception:
    pass


try:
    from grok_register.tab_pool import TabPool  # type: ignore
except Exception:
    class TabPool:  # pragma: no cover - fallback stub
        @classmethod
        def init(cls, *a, **k):
            return None

        @classmethod
        def get_browser(cls):
            return _tls_get_browser()

        @classmethod
        def get_tab(cls, url=None):
            _bind_thread_browser_globals()
            return page

        @classmethod
        def clear_session(cls, log_callback=None):
            return prepare_browser_for_next_account(log_callback=log_callback)

        @classmethod
        def release_tab(cls):
            stop_browser()

        @classmethod
        def shutdown(cls):
            shutdown_browser()

        @classmethod
        def refresh_tab(cls):
            return restart_browser()


def cleanup_runtime_memory(log_callback=None, reason="定期清理"):
    if log_callback:
        log_callback(f"[*] {reason}: 关闭浏览器并清理内存")
    stop_browser()
    collected = gc.collect()
    if log_callback:
        log_callback(f"[*] Python GC 已回收对象数: {collected}")


def refresh_active_page():
    # thread-local page/browser (multi-thread safe)
    page = _tls_get_page()
    _tls_set_page(page)
    browser = _tls_get_browser()
    _tls_set_browser(browser)
    if page is None or browser is None:
        start_browser()
        page = _tls_get_page()
        _tls_set_page(page)
        browser = _tls_get_browser()
        _tls_set_browser(browser)
    if browser is None:
        restart_browser()
    try:
        tabs = browser.get_tabs()
        if tabs:
            page = tabs[-1]
            _tls_set_page(page)
        else:
            page = browser.new_tab()
            _tls_set_page(page)
    except Exception:
        restart_browser()
    return page


def click_email_signup_button(timeout=10, log_callback=None, cancel_callback=None):
    # thread-local page/browser (multi-thread safe)
    page = _tls_get_page()
    _tls_set_page(page)
    browser = _tls_get_browser()
    _tls_set_browser(browser)
    if page is None or browser is None:
        start_browser()
        page = _tls_get_page()
        _tls_set_page(page)
        browser = _tls_get_browser()
        _tls_set_browser(browser)
    deadline = time.time() + timeout
    while time.time() < deadline:
        raise_if_cancelled(cancel_callback)
        if log_callback:
            log_callback("[Debug] 尝试查找“使用邮箱注册”按钮...")

        clicked = page.run_js(r"""
function isVisible(node) {
    if (!node) return false;
    const style = window.getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
}
function nodeText(node) {
    return [
        node.innerText,
        node.textContent,
        node.getAttribute('aria-label'),
        node.getAttribute('title'),
        node.getAttribute('href'),
    ].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
}
function scoreEntry(node) {
    const compact = nodeText(node).replace(/\s+/g, '');
    const lower = compact.toLowerCase();
    if (compact.includes('使用邮箱注册')) return 100;
    if (lower.includes('signupwithemail')) return 95;
    if (lower.includes('continuewithemail')) return 90;
    if (lower.includes('email') && (lower.includes('sign') || lower.includes('continue') || lower.includes('use') || lower.includes('with'))) return 80;
    if (lower === 'email' || lower.includes('邮箱')) return 70;
    return 0;
}
const candidates = Array.from(document.querySelectorAll('button, a, [role="button"]'))
    .filter((node) => isVisible(node) && !node.disabled && node.getAttribute('aria-disabled') !== 'true')
    .map((node) => ({ node, score: scoreEntry(node), text: nodeText(node) }))
    .filter((item) => item.score > 0)
    .sort((a, b) => b.score - a.score);
const target = candidates[0]?.node || null;
if (!target) {
    return false;
}
target.click();
return candidates[0].text || true;
        """)

        if clicked:
            if log_callback:
                detail = f": {clicked}" if isinstance(clicked, str) else ""
                log_callback(f"[*] 已点击「使用邮箱注册」按钮{detail}")
            sleep_with_cancel(2, cancel_callback)
            return True

        if log_callback:
            current_url = page.url if page else "none"
            log_callback(f"[Debug] 当前URL: {current_url}")

        sleep_with_cancel(1, cancel_callback)

    if log_callback:
        page_html = page.html[:500] if page else "no page"
        log_callback(f"[Debug] 页面内容片段: {page_html}")

    raise Exception("未找到「使用邮箱注册」按钮")


def open_signup_page(log_callback=None, cancel_callback=None):
    # thread-local page/browser (multi-thread safe)
    from grok_register.cpa_xai.proxyutil import page_has_proxy_error

    page = _tls_get_page()
    _tls_set_page(page)
    browser = _tls_get_browser()
    _tls_set_browser(browser)
    if page is None or browser is None:
        start_browser(log_callback=log_callback)
        page = _tls_get_page()
        _tls_set_page(page)
        browser = _tls_get_browser()
        _tls_set_browser(browser)
    raise_if_cancelled(cancel_callback)
    if browser is None:
        start_browser(log_callback=log_callback)
        page = _tls_get_page()
        browser = _tls_get_browser()
        if log_callback:
            log_callback("[*] 浏览器已启动")

    def _open_with_current_browser():
        nonlocal page, browser
        browser = _tls_get_browser() or browser
        try:
            page = browser.get_tab(0)
            _tls_set_page(page)
            page.get(SIGNUP_URL)
        except Exception as e:
            if log_callback:
                log_callback(f"[Debug] 打开URL异常: {e}")
            page = browser.new_tab(SIGNUP_URL)
            _tls_set_page(page)
        page.wait.doc_loaded()
        return page

    try:
        _open_with_current_browser()
    except Exception as e:
        if _tls_get_browser_started_with_proxy() and get_configured_proxy():
            if log_callback:
                log_callback(f"[!] 浏览器代理访问注册页失败，自动回退直连: {e}")
            restart_browser(log_callback=log_callback, use_proxy=False)
            page = _tls_get_page()
            browser = _tls_get_browser()
            _open_with_current_browser()
        else:
            raise

    page = _tls_get_page() or page
    if (
        _tls_get_browser_started_with_proxy()
        and get_configured_proxy()
        and page is not None
        and page_has_proxy_error(page)
    ):
        if log_callback:
            log_callback("[!] 浏览器页面显示代理错误，自动回退直连")
        restart_browser(log_callback=log_callback, use_proxy=False)
        page = _tls_get_page()
        browser = _tls_get_browser()
        _open_with_current_browser()
        page = _tls_get_page() or page

    sleep_with_cancel(2, cancel_callback)
    if log_callback and page is not None:
        log_callback(f"[*] 当前URL: {page.url}")
    click_email_signup_button(
        log_callback=log_callback, cancel_callback=cancel_callback
    )


def has_profile_form(log_callback=None):
    refresh_active_page()
    try:
        return bool(
            page.run_js(
                """
const givenInput = document.querySelector('input[data-testid="givenName"], input[name="givenName"], input[autocomplete="given-name"]');
const familyInput = document.querySelector('input[data-testid="familyName"], input[name="familyName"], input[autocomplete="family-name"]');
const passwordInput = document.querySelector('input[data-testid="password"], input[name="password"], input[type="password"]');
return !!(givenInput && familyInput && passwordInput);
            """
            )
        )
    except Exception:
        return False


def fill_email_and_submit(timeout=45, log_callback=None, cancel_callback=None):
    # thread-local page/browser (multi-thread safe)
    page = _tls_get_page()
    _tls_set_page(page)
    browser = _tls_get_browser()
    _tls_set_browser(browser)
    if page is None or browser is None:
        start_browser()
        page = _tls_get_page()
        _tls_set_page(page)
        browser = _tls_get_browser()
        _tls_set_browser(browser)
    raise_if_cancelled(cancel_callback)
    email, dev_token = get_email_and_token()
    if not email or not dev_token:
        raise Exception("获取邮箱失败")
    if log_callback:
        log_callback(f"[*] 已创建邮箱: {email}")
    deadline = time.time() + timeout
    last_diag_time = 0
    last_reclick_time = 0
    last_snapshot = None
    while time.time() < deadline:
        raise_if_cancelled(cancel_callback)
        filled = page.run_js(
            """
const email = arguments[0];
function isVisible(node) {
    if (!node) return false;
    const style = window.getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
}
function textOf(node) {
    return [
        node.innerText,
        node.textContent,
        node.getAttribute('aria-label'),
        node.getAttribute('title'),
        node.getAttribute('placeholder'),
        node.getAttribute('data-testid'),
        node.getAttribute('name'),
        node.getAttribute('id'),
        node.getAttribute('autocomplete'),
    ].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
}
function describeInput(node) {
    return [
        `type=${node.getAttribute('type') || ''}`,
        `name=${node.getAttribute('name') || ''}`,
        `id=${node.getAttribute('id') || ''}`,
        `placeholder=${node.getAttribute('placeholder') || ''}`,
        `aria=${node.getAttribute('aria-label') || ''}`,
        `testid=${node.getAttribute('data-testid') || ''}`,
    ].join(' ').replace(/\s+/g, ' ').trim().slice(0, 160);
}
function describeAction(node) {
    return textOf(node).slice(0, 120);
}
function emailCandidates() {
    const direct = Array.from(document.querySelectorAll('input[data-testid="email"], input[name="email"], input[type="email"], input[autocomplete="email"], input[placeholder*="mail" i], input[aria-label*="mail" i]'));
    const all = Array.from(document.querySelectorAll('input, textarea'));
    for (const node of all) {
        const type = (node.getAttribute('type') || '').toLowerCase();
        if (['hidden', 'submit', 'button', 'checkbox', 'radio', 'file', 'search'].includes(type)) continue;
        const meta = textOf(node).toLowerCase();
        if (meta.includes('email') || meta.includes('e-mail') || meta.includes('mail') || meta.includes('邮箱') || meta.includes('电子邮件')) {
            direct.push(node);
        }
    }
    return Array.from(new Set(direct));
}
const visibleInputs = Array.from(document.querySelectorAll('input, textarea'))
    .filter((node) => isVisible(node) && !node.disabled && !node.readOnly)
    .map(describeInput)
    .slice(0, 8);
const visibleActions = Array.from(document.querySelectorAll('button, a, [role="button"]'))
    .filter((node) => isVisible(node) && !node.disabled && node.getAttribute('aria-disabled') !== 'true')
    .map(describeAction)
    .filter(Boolean)
    .slice(0, 10);
const input = emailCandidates().find((node) => isVisible(node) && !node.disabled && !node.readOnly) || null;
if (!input) {
    return {
        state: 'not-ready',
        url: location.href,
        title: document.title,
        inputs: visibleInputs,
        buttons: visibleActions,
    };
}
input.focus(); input.click();
const valueProto = input instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
const valueSetter = Object.getOwnPropertyDescriptor(valueProto, 'value')?.set;
const tracker = input._valueTracker;
if (tracker) tracker.setValue('');
if (valueSetter) valueSetter.call(input, email); else input.value = email;
input.dispatchEvent(new InputEvent('beforeinput', { bubbles: true, data: email, inputType: 'insertText' }));
input.dispatchEvent(new InputEvent('input', { bubbles: true, data: email, inputType: 'insertText' }));
input.dispatchEvent(new Event('change', { bubbles: true }));
const inputType = (input.getAttribute('type') || '').toLowerCase();
const isValid = inputType !== 'email' || input.checkValidity();
if ((input.value || '').trim() !== email || !isValid) {
    return {
        state: 'fill-failed',
        value: input.value || '',
        valid: isValid,
        input: describeInput(input),
        url: location.href,
    };
}
input.blur();
return {
    state: 'filled',
    input: describeInput(input),
    url: location.href,
};
            """,
            email,
        )
        state = filled.get("state") if isinstance(filled, dict) else filled
        if isinstance(filled, dict):
            last_snapshot = filled
        if state == "not-ready":
            now = time.time()
            if now - last_reclick_time >= 3:
                reclicked = page.run_js(r"""
function isVisible(node) {
    if (!node) return false;
    const style = window.getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
}
function nodeText(node) {
    return [
        node.innerText,
        node.textContent,
        node.getAttribute('aria-label'),
        node.getAttribute('title'),
        node.getAttribute('href'),
    ].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
}
function scoreEntry(node) {
    const compact = nodeText(node).replace(/\s+/g, '');
    const lower = compact.toLowerCase();
    if (compact.includes('使用邮箱注册')) return 100;
    if (lower.includes('signupwithemail')) return 95;
    if (lower.includes('continuewithemail')) return 90;
    if (lower.includes('email') && (lower.includes('sign') || lower.includes('continue') || lower.includes('use') || lower.includes('with'))) return 80;
    if (lower === 'email' || lower.includes('邮箱')) return 70;
    return 0;
}
const candidates = Array.from(document.querySelectorAll('button, a, [role="button"]'))
    .filter((node) => isVisible(node) && !node.disabled && node.getAttribute('aria-disabled') !== 'true')
    .map((node) => ({ node, score: scoreEntry(node), text: nodeText(node) }))
    .filter((item) => item.score > 0)
    .sort((a, b) => b.score - a.score);
if (!candidates.length) return false;
candidates[0].node.click();
return candidates[0].text || true;
                """)
                last_reclick_time = now
                if reclicked and log_callback:
                    detail = f": {reclicked}" if isinstance(reclicked, str) else ""
                    log_callback(f"[Debug] 邮箱输入框未出现，已再次触发邮箱注册入口{detail}")
            if log_callback and now - last_diag_time >= 5:
                last_diag_time = now
                inputs = " | ".join((filled or {}).get("inputs", [])[:6]) if isinstance(filled, dict) else ""
                buttons = " | ".join((filled or {}).get("buttons", [])[:8]) if isinstance(filled, dict) else ""
                url = (filled or {}).get("url", page.url if page else "") if isinstance(filled, dict) else (page.url if page else "")
                log_callback(f"[Debug] 等待邮箱输入框: url={url}; inputs={inputs or 'none'}; buttons={buttons or 'none'}")
            sleep_with_cancel(0.5, cancel_callback)
            continue
        if state != "filled":
            if log_callback:
                log_callback(f"[Debug] 邮箱输入框已出现，但写入失败: {filled}")
            sleep_with_cancel(0.5, cancel_callback)
            continue
        sleep_with_cancel(0.4, cancel_callback)
        clicked = page.run_js(
            r"""
function isVisible(node) {
    if (!node) return false;
    const style = window.getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
}
function textOf(node) {
    return [
        node.innerText,
        node.textContent,
        node.getAttribute('aria-label'),
        node.getAttribute('title'),
        node.getAttribute('placeholder'),
        node.getAttribute('data-testid'),
        node.getAttribute('name'),
        node.getAttribute('id'),
        node.getAttribute('autocomplete'),
    ].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
}
function emailCandidates() {
    const direct = Array.from(document.querySelectorAll('input[data-testid="email"], input[name="email"], input[type="email"], input[autocomplete="email"], input[placeholder*="mail" i], input[aria-label*="mail" i]'));
    const all = Array.from(document.querySelectorAll('input, textarea'));
    for (const node of all) {
        const type = (node.getAttribute('type') || '').toLowerCase();
        if (['hidden', 'submit', 'button', 'checkbox', 'radio', 'file', 'search'].includes(type)) continue;
        const meta = textOf(node).toLowerCase();
        if (meta.includes('email') || meta.includes('e-mail') || meta.includes('mail') || meta.includes('邮箱') || meta.includes('电子邮件')) {
            direct.push(node);
        }
    }
    return Array.from(new Set(direct));
}
const input = emailCandidates().find((node) => isVisible(node) && !node.disabled && !node.readOnly) || null;
if (!input || !(input.value || '').trim()) return false;
const inputType = (input.getAttribute('type') || '').toLowerCase();
if (inputType === 'email' && !input.checkValidity()) return false;
const buttons = Array.from(document.querySelectorAll('button[type="submit"], button, [role="button"], input[type="submit"]'))
    .filter((node) => isVisible(node) && !node.disabled && node.getAttribute('aria-disabled') !== 'true');
const submitButton = buttons.find((node) => {
    const text = textOf(node).replace(/\s+/g, '');
    const lower = text.toLowerCase();
    return (
        text === '注册' ||
        text.includes('注册') ||
        text.includes('继续') ||
        text.includes('下一步') ||
        text.includes('确认') ||
        lower.includes('signup') ||
        lower.includes('sign up') ||
        lower.includes('continue') ||
        lower.includes('next') ||
        lower.includes('createaccount') ||
        lower.includes('submit')
    );
});
if (submitButton) {
    submitButton.click();
    return textOf(submitButton) || true;
}
const form = input.closest('form');
if (form) {
    if (form.requestSubmit) form.requestSubmit();
    else form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    return 'form-submit';
}
input.focus();
input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', bubbles: true, cancelable: true }));
input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', bubbles: true, cancelable: true }));
return 'enter';
            """
        )
        if clicked:
            sleep_with_cancel(1.0, cancel_callback)
            page_error = page.run_js(
                r"""
const text = String(document.body?.innerText || document.body?.textContent || '');
const compact = text.replace(/\s+/g, ' ');
const lower = compact.toLowerCase();
if (
  (compact.includes('已被拒绝') && (compact.includes('邮箱域名') || compact.includes('域名'))) ||
  (lower.includes('rejected') && (lower.includes('email') || lower.includes('domain'))) ||
  (lower.includes('email domain') && lower.includes('not allowed'))
) {
  return 'domain:' + compact.slice(0, 500);
}
if (
  compact.includes('验证码过多') ||
  compact.includes('发送到此邮箱的验证码过多') ||
  (compact.includes('验证码') && compact.includes('后重试')) ||
  (lower.includes('too many') && (lower.includes('code') || lower.includes('verification'))) ||
  (lower.includes('try again') && (lower.includes('minute') || lower.includes('later')) && lower.includes('code')) ||
  lower.includes('count, plural')
) {
  return 'ratelimit:' + compact.slice(0, 500);
}
return '';
                """
            )
            if page_error:
                detail = str(page_error)
                if detail.startswith("domain:"):
                    body = detail[7:]
                    domain = email_domain(email)
                    if domain:
                        _yyds_runtime_blocked_domains.add(domain)
                    if log_callback:
                        log_callback(f"[!] 邮箱域名被目标站拒绝，已临时跳过该域名: {domain or email}")
                    handle_outlook_mail_failure(email, f"邮箱域名被拒绝: {body}", log_callback)
                    raise EmailDomainRejected(f"邮箱域名被拒绝: {domain or email}; {body}")
                if detail.startswith("ratelimit:") or is_email_rate_limit_error(detail):
                    body = detail.split(":", 1)[1] if ":" in detail else detail
                    if log_callback:
                        log_callback(f"[!] 邮箱验证码发送限流: {email}")
                    handle_outlook_mail_failure(email, f"验证码过多/限流: {body}", log_callback)
                    raise Exception(f"邮箱验证码发送过多（已禁用该邮箱）: {email}; {body[:200]}")
            if log_callback:
                detail = f" ({clicked})" if isinstance(clicked, str) else ""
                log_callback(f"[*] 已填写邮箱并提交: {email}{detail}")
            return email, dev_token
        sleep_with_cancel(0.5, cancel_callback)
    if last_snapshot:
        inputs = " | ".join(last_snapshot.get("inputs", [])[:6])
        buttons = " | ".join(last_snapshot.get("buttons", [])[:8])
        url = last_snapshot.get("url", page.url if page else "")
        raise Exception(
            f"未找到邮箱输入框或注册按钮，最后页面: url={url}; inputs={inputs or 'none'}; buttons={buttons or 'none'}"
        )
    raise Exception("未找到邮箱输入框或注册按钮")


def fill_code_and_submit(
    email,
    dev_token,
    timeout=None,
    poll_interval=None,
    log_callback=None,
    cancel_callback=None,
):
    # thread-local page/browser (multi-thread safe)
    page = _tls_get_page()
    _tls_set_page(page)
    browser = _tls_get_browser()
    _tls_set_browser(browser)
    if page is None or browser is None:
        start_browser()
        page = _tls_get_page()
        _tls_set_page(page)
        browser = _tls_get_browser()
        _tls_set_browser(browser)
    def _resend_code():
        page.run_js(
            r"""
const nodes = Array.from(document.querySelectorAll('button, a, [role="button"]'));
const target = nodes.find((node) => {
  const t = (node.innerText || node.textContent || '').replace(/\s+/g, '').toLowerCase();
  return t.includes('重新发送') || t.includes('resend') || t.includes('再次发送');
});
if (target && !target.disabled) { target.click(); return true; }
return false;
            """
        )

    if timeout is None:
        timeout = get_code_poll_timeout()
    if poll_interval is None:
        poll_interval = get_code_poll_interval()
    if log_callback:
        log_callback(f"[*] 等待验证码，最多 {timeout}s；超过即更换邮箱")

    code = get_oai_code(
        dev_token,
        email,
        timeout=timeout,
        poll_interval=poll_interval,
        log_callback=log_callback,
        cancel_callback=cancel_callback,
        resend_callback=_resend_code,
    )
    if not code:
        raise Exception("获取验证码失败")
    clean_code = str(code).replace("-", "").strip()
    deadline = time.time() + timeout

    while time.time() < deadline:
        raise_if_cancelled(cancel_callback)
        filled = page.run_js(
            """
const code = String(arguments[0] || '').trim();
if (!code) return 'empty-code';

function isVisible(node) {
    if (!node) return false;
    const style = window.getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
}

function setInputValue(input, value) {
    const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
    const tracker = input._valueTracker;
    if (tracker) tracker.setValue('');
    if (nativeSetter) nativeSetter.call(input, value);
    else input.value = value;
    input.dispatchEvent(new InputEvent('beforeinput', { bubbles: true, data: value, inputType: 'insertText' }));
    input.dispatchEvent(new InputEvent('input', { bubbles: true, data: value, inputType: 'insertText' }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
}

const aggregate = Array.from(document.querySelectorAll(
  'input[data-input-otp=\"true\"], input[name=\"code\"], input[autocomplete=\"one-time-code\"], input[inputmode=\"numeric\"], input[inputmode=\"text\"]'
)).find((node) => isVisible(node) && !node.disabled && !node.readOnly && Number(node.maxLength || 6) > 1);

if (aggregate) {
    aggregate.focus();
    aggregate.click();
    setInputValue(aggregate, code);
    return String(aggregate.value || '').replace(/\\s+/g, '') ? 'filled-aggregate' : 'aggregate-failed';
}

const otpBoxes = Array.from(document.querySelectorAll('input')).filter((node) => {
    if (!isVisible(node) || node.disabled || node.readOnly) return false;
    const maxLength = Number(node.maxLength || 0);
    const ac = String(node.autocomplete || '').toLowerCase();
    return maxLength === 1 || ac === 'one-time-code';
});

if (otpBoxes.length >= code.length) {
    for (let i = 0; i < code.length; i += 1) {
        const ch = code[i] || '';
        const box = otpBoxes[i];
        box.focus();
        box.click();
        setInputValue(box, ch);
        box.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true, key: ch }));
        box.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true, key: ch }));
    }
    const merged = otpBoxes.slice(0, code.length).map((x) => String(x.value || '').trim()).join('');
    return merged.length ? 'filled-boxes' : 'boxes-failed';
}

return 'not-ready';
            """,
            clean_code,
        )

        if filled == "not-ready":
            sleep_with_cancel(0.5, cancel_callback)
            continue
        if "failed" in str(filled):
            if log_callback:
                log_callback(f"[Debug] 验证码填写失败: {filled}")
            sleep_with_cancel(0.5, cancel_callback)
            continue

        clicked = page.run_js(
            r"""
function isVisible(node) {
    if (!node) return false;
    const style = window.getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
}

const buttons = Array.from(document.querySelectorAll('button[type=\"submit\"], button')).filter((node) => {
    return isVisible(node) && !node.disabled && node.getAttribute('aria-disabled') !== 'true';
});

const btn = buttons.find((node) => {
    const t = (node.innerText || node.textContent || '').replace(/\\s+/g, '').toLowerCase();
    return (
        t.includes('确认邮箱') ||
        t.includes('验证') ||
        t.includes('继续') ||
        t.includes('下一步') ||
        t.includes('confirm') ||
        t.includes('verify') ||
        t.includes('continue') ||
        t.includes('next') ||
        t.includes('submit')
    );
});

if (!btn) return 'no-button';
btn.focus();
btn.click();
return 'clicked';
            """
        )

        if clicked == "clicked" or clicked == "no-button":
            # After submit, surface xAI rate-limit / invalid-code errors quickly.
            sleep_with_cancel(1.2, cancel_callback)
            post_err = page.run_js(
                r"""
const text = String(document.body?.innerText || document.body?.textContent || '');
const compact = text.replace(/\s+/g, ' ');
const lower = compact.toLowerCase();
if (
  compact.includes('验证码过多') ||
  compact.includes('发送到此邮箱的验证码过多') ||
  (compact.includes('验证码') && compact.includes('后重试')) ||
  (lower.includes('too many') && (lower.includes('code') || lower.includes('verification'))) ||
  lower.includes('count, plural')
) {
  return 'ratelimit:' + compact.slice(0, 400);
}
if (
  compact.includes('验证码无效') ||
  compact.includes('验证码错误') ||
  lower.includes('invalid code') ||
  lower.includes('incorrect code') ||
  lower.includes('code is invalid')
) {
  return 'badcode:' + compact.slice(0, 400);
}
return '';
                """
            )
            if isinstance(post_err, str) and post_err.startswith("ratelimit:"):
                body = post_err[10:]
                handle_outlook_mail_failure(email, f"验证码过多/限流: {body}", log_callback)
                raise Exception(f"邮箱验证码发送过多（已禁用该邮箱）: {email}; {body[:200]}")
            if isinstance(post_err, str) and post_err.startswith("badcode:"):
                body = post_err[8:]
                handle_outlook_mail_failure(email, f"验证码无效: {body}", log_callback)
                raise Exception(f"验证码无效: {email}; {body[:200]}")
            if log_callback:
                log_callback(f"[*] 已填写验证码并提交: {code}")
            sleep_with_cancel(0.5, cancel_callback)
            return code

        sleep_with_cancel(0.5, cancel_callback)

    handle_outlook_mail_failure(email, "验证码已获取，但自动填写/提交失败", log_callback)
    raise Exception("验证码已获取，但自动填写/提交失败")


def getTurnstileToken(log_callback=None, cancel_callback=None):
    # thread-local page/browser (multi-thread safe)
    page = _tls_get_page()
    _tls_set_page(page)
    browser = _tls_get_browser()
    _tls_set_browser(browser)
    if page is None or browser is None:
        start_browser()
        page = _tls_get_page()
        _tls_set_page(page)
        browser = _tls_get_browser()
        _tls_set_browser(browser)
    if page is None:
        raise Exception("页面未就绪，无法执行 Turnstile")

    try:
        page.run_js(
            "try { if (window.turnstile && typeof turnstile.reset === 'function') turnstile.reset(); } catch(e) {}"
        )
    except Exception:
        pass

    for _ in range(0, 20):
        raise_if_cancelled(cancel_callback)
        try:
            token = page.run_js(
                """
try {
  const byInput = String((document.querySelector('input[name="cf-turnstile-response"]') || {}).value || '').trim();
  if (byInput) return byInput;
  if (window.turnstile && typeof turnstile.getResponse === 'function') {
    return String(turnstile.getResponse() || '').trim();
  }
  return '';
} catch(e) { return ''; }
                """
            )
            token = str(token or "").strip()
            if len(token) >= 80:
                if log_callback:
                    log_callback(f"[*] Turnstile 已通过，token长度={len(token)}")
                return token

            challenge_input = page.ele("@name=cf-turnstile-response")
            if challenge_input:
                wrapper = challenge_input.parent()
                iframe = None
                try:
                    iframe = wrapper.shadow_root.ele("tag:iframe")
                except Exception:
                    iframe = None
                if iframe:
                    try:
                        iframe.run_js(
                            """
window.dtp = 1;
function getRandomInt(min, max) { return Math.floor(Math.random() * (max - min + 1)) + min; }
let sx = getRandomInt(800, 1200);
let sy = getRandomInt(400, 700);
Object.defineProperty(MouseEvent.prototype, 'screenX', { value: sx });
Object.defineProperty(MouseEvent.prototype, 'screenY', { value: sy });
                            """
                        )
                    except Exception:
                        pass
                    try:
                        body_sr = iframe.ele("tag:body").shadow_root
                        btn = body_sr.ele("tag:input")
                        if btn:
                            btn.click()
                    except Exception:
                        pass
            else:
                # 兜底：尝试触发页面上可见的 Turnstile 容器
                page.run_js(
                    """
const nodes = Array.from(document.querySelectorAll('div,span,iframe')).filter((n) => {
  const txt = (n.className || '') + ' ' + (n.id || '') + ' ' + (n.getAttribute?.('src') || '');
  return String(txt).toLowerCase().includes('turnstile');
});
if (nodes.length && typeof nodes[0].click === 'function') nodes[0].click();
                    """
                )
        except Exception:
            pass
        sleep_with_cancel(0.45, cancel_callback)

    raise Exception("Turnstile 获取 token 失败")


def build_profile():
    given_name_pool = [
        "Neo", "Ethan", "Liam", "Noah", "Lucas", "Mason", "Ryan", "Leo",
        "Owen", "Aiden", "Elio", "Aron", "Ivan", "Nolan", "Evan", "Kai",
        "Caleb", "Adam", "Ezra", "Miles", "Logan", "Carter", "Hunter", "Jason",
        "Brian", "Dylan", "Alex", "Colin", "Blake", "Gavin", "Henry", "Julian",
        "Kevin", "Louis", "Marcus", "Nathan", "Oscar", "Peter", "Quinn", "Robin",
        "Simon", "Tristan", "Victor", "Wesley", "Xavier", "Yuri", "Zane", "Felix",
        "Aaron", "Damian",
    ]
    family_name_pool = [
        "Lin", "Wang", "Zhao", "Liu", "Chen", "Zhang", "Xu", "Sun",
        "Guo", "He", "Yang", "Wu", "Zhou", "Tang", "Qin", "Shi",
        "Fang", "Peng", "Cao", "Deng", "Fan", "Fu", "Gao", "Han",
        "Hu", "Jiang", "Kong", "Lu", "Ma", "Nie", "Pan", "Qiao",
        "Ren", "Shao", "Tian", "Xie", "Yan", "Yao", "Yu", "Zeng",
        "Bai", "Duan", "Hou", "Jin", "Kang", "Luo", "Mao", "Song",
        "Wei", "Xiong",
    ]
    given_name = random.choice(given_name_pool)
    family_name = random.choice(family_name_pool)
    password = "N" + secrets.token_hex(4) + "!a7#" + secrets.token_urlsafe(6)
    return given_name, family_name, password


def fill_profile_and_submit(timeout=120, log_callback=None, cancel_callback=None):
    # thread-local page/browser (multi-thread safe)
    page = _tls_get_page()
    _tls_set_page(page)
    browser = _tls_get_browser()
    _tls_set_browser(browser)
    if page is None or browser is None:
        start_browser()
        page = _tls_get_page()
        _tls_set_page(page)
        browser = _tls_get_browser()
        _tls_set_browser(browser)
    given_name, family_name, password = build_profile()
    deadline = time.time() + timeout
    form_filled_once = False
    wait_cf_since = None
    last_cf_retry_at = 0.0

    while time.time() < deadline:
        raise_if_cancelled(cancel_callback)
        if not form_filled_once:
            filled = page.run_js(
                """
const givenName = arguments[0];
const familyName = arguments[1];
const password = arguments[2];

function isVisible(node) {
    if (!node) return false;
    const style = window.getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
}

function pickInput(selector) {
    return Array.from(document.querySelectorAll(selector)).find((node) => {
        return isVisible(node) && !node.disabled && !node.readOnly;
    }) || null;
}

function setInputValue(input, value) {
    if (!input) return false;
    input.focus();
    input.click();
    const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
    const tracker = input._valueTracker;
    if (tracker) tracker.setValue('');
    if (nativeSetter) nativeSetter.call(input, value);
    else input.value = value;
    input.dispatchEvent(new InputEvent('beforeinput', { bubbles: true, data: value, inputType: 'insertText' }));
    input.dispatchEvent(new InputEvent('input', { bubbles: true, data: value, inputType: 'insertText' }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    input.blur();
    return String(input.value || '').trim() === String(value || '').trim();
}

const givenInput = pickInput('input[data-testid="givenName"], input[name="givenName"], input[autocomplete="given-name"], input[aria-label*="名"]');
const familyInput = pickInput('input[data-testid="familyName"], input[name="familyName"], input[autocomplete="family-name"], input[aria-label*="姓"]');
const passwordInput = pickInput('input[data-testid="password"], input[name="password"], input[type="password"], input[autocomplete="new-password"]');

if (!givenInput || !familyInput || !passwordInput) return 'not-ready';

const ok1 = setInputValue(givenInput, givenName);
const ok2 = setInputValue(familyInput, familyName);
const ok3 = setInputValue(passwordInput, password);

if (!ok1 || !ok2 || !ok3) return 'fill-failed';

const buttons = Array.from(document.querySelectorAll('button[type="submit"], button, [role="button"], input[type="submit"]')).filter((node) => {
    return isVisible(node) && !node.disabled && node.getAttribute('aria-disabled') !== 'true';
});
const submitBtn = buttons.find((node) => {
    const t = (node.innerText || node.textContent || '').replace(/\\s+/g, '').toLowerCase();
    return t.includes('完成注册') || t.includes('创建账户') || t.includes('signup') || t.includes('createaccount');
});

// 必须等待 Cloudflare 校验通过后再提交
const cfInput = document.querySelector('input[name="cf-turnstile-response"]');
const cfPresent = !!cfInput
  || !!document.querySelector('iframe[src*="turnstile"], div.cf-turnstile, [data-sitekey], script[src*="turnstile"]');
if (cfPresent) {
    const token = String((cfInput && cfInput.value) || '').trim();
    const solvedByToken = token.length >= 80;
    if (!solvedByToken) return 'wait-cloudflare:' + token.length;
}

if (submitBtn) {
    return 'ready-to-submit';
}
return 'filled-no-submit';
            """,
                given_name,
                family_name,
                password,
            )

            if isinstance(filled, str) and filled.startswith("wait-cloudflare"):
                form_filled_once = True
                token_len = filled.split(":", 1)[1] if ":" in filled else "0"
                now = time.time()
                if wait_cf_since is None:
                    wait_cf_since = now
                    if log_callback:
                        log_callback(
                            f"[*] 资料已填写，立即处理 Cloudflare 人机验证... token长度={token_len}"
                        )
                elif log_callback and now - last_cf_retry_at >= 3:
                    log_callback(f"[*] 等待 Cloudflare 人机验证... token长度={token_len}")
                # 立刻主动点 Turnstile，不再空等 12s
                if now - last_cf_retry_at >= 1.2:
                    if log_callback:
                        log_callback("[*] 主动触发/复用 Turnstile...")
                    try:
                        token = getTurnstileToken(log_callback=log_callback, cancel_callback=cancel_callback)
                        if token:
                            synced = page.run_js(
                                """
const token = String(arguments[0] || '').trim();
const cfInput = document.querySelector('input[name="cf-turnstile-response"]');
if (!cfInput || !token) return false;
const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
if (nativeSetter) nativeSetter.call(cfInput, token);
else cfInput.value = token;
cfInput.dispatchEvent(new Event('input', { bubbles: true }));
cfInput.dispatchEvent(new Event('change', { bubbles: true }));
return String(cfInput.value || '').trim().length;
                                """,
                                token,
                            )
                            if log_callback:
                                log_callback(f"[*] Turnstile 回填完成，长度={synced}")
                    except Exception as cf_exc:
                        if log_callback:
                            log_callback(f"[Debug] Turnstile 触发失败: {cf_exc}")
                    last_cf_retry_at = now
                sleep_with_cancel(0.4, cancel_callback)
                continue

            if filled in ("ready-to-submit", "filled-no-submit"):
                form_filled_once = True
            elif filled == "fill-failed" and log_callback:
                log_callback("[Debug] 资料输入失败，重试中...")
                sleep_with_cancel(0.5, cancel_callback)
                continue
            elif filled == "not-ready":
                sleep_with_cancel(0.5, cancel_callback)
                continue

        submit_state = page.run_js(
            r"""
function isVisible(node) {
    if (!node) return false;
    const style = window.getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
}

const cfInput = document.querySelector('input[name="cf-turnstile-response"]');
const cfPresent = !!cfInput
  || !!document.querySelector('iframe[src*="turnstile"], div.cf-turnstile, [data-sitekey], script[src*="turnstile"]');
if (cfPresent) {
    const token = String((cfInput && cfInput.value) || '').trim();
    const solvedByToken = token.length >= 80;
    if (!solvedByToken) return 'wait-cloudflare:' + token.length;
}

function buttonText(node) {
    return [
        node.innerText,
        node.textContent,
        node.getAttribute('value'),
        node.getAttribute('aria-label'),
        node.getAttribute('title'),
    ].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
}
const buttons = Array.from(document.querySelectorAll('button[type="submit"], button, [role="button"], input[type="submit"]')).filter((node) => {
    return isVisible(node) && !node.disabled && node.getAttribute('aria-disabled') !== 'true';
});
const submitBtn = buttons.find((node) => {
    const t = buttonText(node).replace(/\s+/g, '').toLowerCase();
    return t.includes('完成注册') || t.includes('创建账户') || t.includes('signup') || t.includes('createaccount');
});
if (!submitBtn) {
    const visibleTexts = buttons.map(buttonText).filter(Boolean).slice(0, 8).join(' | ');
    return 'no-submit-button:' + visibleTexts;
}
submitBtn.focus();
submitBtn.click();
return 'submitted';
            """
        )

        if isinstance(submit_state, str) and submit_state.startswith("wait-cloudflare"):
            token_len = submit_state.split(":", 1)[1] if ":" in submit_state else "0"
            now = time.time()
            if wait_cf_since is None:
                wait_cf_since = now
            if log_callback and now - last_cf_retry_at >= 3:
                log_callback(f"[*] 提交前等待 Cloudflare... token长度={token_len}")
            if now - last_cf_retry_at >= 1.2:
                if log_callback:
                    log_callback("[*] 提交前主动触发 Turnstile...")
                try:
                    token = getTurnstileToken(log_callback=log_callback, cancel_callback=cancel_callback)
                    if token:
                        synced = page.run_js(
                            """
const token = String(arguments[0] || '').trim();
const cfInput = document.querySelector('input[name="cf-turnstile-response"]');
if (!cfInput || !token) return false;
const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
if (nativeSetter) nativeSetter.call(cfInput, token);
else cfInput.value = token;
cfInput.dispatchEvent(new Event('input', { bubbles: true }));
cfInput.dispatchEvent(new Event('change', { bubbles: true }));
return String(cfInput.value || '').trim().length;
                            """,
                            token,
                        )
                        if log_callback:
                            log_callback(f"[*] Turnstile 回填完成，长度={synced}")
                except Exception as cf_exc:
                    if log_callback:
                        log_callback(f"[Debug] Turnstile 触发失败: {cf_exc}")
                last_cf_retry_at = now
            sleep_with_cancel(0.4, cancel_callback)
            continue

        if submit_state == "submitted":
            if log_callback:
                log_callback(f"[*] 已填写注册资料并提交: {given_name} {family_name}")
            return {"given_name": given_name, "family_name": family_name, "password": password}
        wait_cf_since = None
        if isinstance(submit_state, str) and submit_state.startswith("no-submit-button") and log_callback:
            visible_buttons = submit_state.split(":", 1)[1] if ":" in submit_state else ""
            suffix = f" 可见按钮: {visible_buttons}" if visible_buttons else ""
            log_callback(f"[Debug] 未找到提交按钮，继续等待页面稳定...{suffix}")

        sleep_with_cancel(0.5, cancel_callback)

    raise Exception("最终注册页资料填写失败")


def wait_for_sso_cookie(timeout=120, log_callback=None, cancel_callback=None):
    # thread-local page/browser (multi-thread safe)
    page = _tls_get_page()
    _tls_set_page(page)
    browser = _tls_get_browser()
    _tls_set_browser(browser)
    if page is None or browser is None:
        start_browser()
        page = _tls_get_page()
        _tls_set_page(page)
        browser = _tls_get_browser()
        _tls_set_browser(browser)
    deadline = time.time() + timeout
    last_seen_names = set()
    last_submit_retry = 0.0
    last_cf_retry_at = 0.0
    final_no_submit_state = ""
    final_no_submit_since = None
    final_no_submit_timeout = 25

    while time.time() < deadline:
        raise_if_cancelled(cancel_callback)
        try:
            refresh_active_page()
            if page is None:
                sleep_with_cancel(1, cancel_callback)
                continue

            # 仍停留在“完成注册”页时，若 Cloudflare 已通过，周期性重试点击提交
            now = time.time()
            if now - last_submit_retry >= 2.5:
                retried = page.run_js(
                    r"""
function isVisible(node) {
    if (!node) return false;
    const style = window.getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
}
const titleHit = !!Array.from(document.querySelectorAll('h1,h2,div,span')).find((el) => {
    const t = (el.textContent || '').replace(/\s+/g, '');
    const lower = t.toLowerCase();
    return t.includes('完成注册') || lower.includes('completeyoursignup') || lower.includes('completesignup');
});
if (!titleHit) return 'not-final-page';

const cfInput = document.querySelector('input[name="cf-turnstile-response"]');
const cfPresent = !!cfInput
  || !!document.querySelector('iframe[src*="turnstile"], div.cf-turnstile, [data-sitekey], script[src*="turnstile"]');
if (cfPresent) {
    const token = String((cfInput && cfInput.value) || '').trim();
    const solved = token.length >= 80;
    if (!solved) return 'final-page-wait-cf:' + token.length;
}

function buttonText(node) {
    return [
        node.innerText,
        node.textContent,
        node.getAttribute('value'),
        node.getAttribute('aria-label'),
        node.getAttribute('title'),
    ].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
}
const buttons = Array.from(document.querySelectorAll('button[type="submit"], button, [role="button"], input[type="submit"]')).filter((node) => {
    return isVisible(node) && !node.disabled && node.getAttribute('aria-disabled') !== 'true';
});
const submitBtn = buttons.find((node) => {
    const t = buttonText(node).replace(/\s+/g, '').toLowerCase();
    return t.includes('完成注册') || t.includes('创建账户') || t.includes('signup') || t.includes('createaccount');
});
if (!submitBtn) {
    const visibleTexts = buttons.map(buttonText).filter(Boolean).slice(0, 8).join(' | ');
    return 'final-page-no-submit:' + visibleTexts;
}
submitBtn.focus();
submitBtn.click();
return 'final-page-clicked-submit';
                    """
                )
                last_submit_retry = now
                if log_callback and (retried == "final-page-clicked-submit" or (isinstance(retried, str) and retried.startswith("final-page-no-submit"))):
                    log_callback(f"[Debug] 最终页状态: {retried}")
                if isinstance(retried, str) and retried.startswith("final-page-no-submit"):
                    if retried != final_no_submit_state:
                        final_no_submit_state = retried
                        final_no_submit_since = now
                    elif final_no_submit_since and now - final_no_submit_since >= final_no_submit_timeout:
                        raise AccountRetryNeeded(
                            f"最终注册页状态 {final_no_submit_timeout}s 未变化且未找到提交按钮，重试当前账号: {retried}"
                        )
                else:
                    final_no_submit_state = ""
                    final_no_submit_since = None
                if log_callback and isinstance(retried, str) and retried.startswith("final-page-wait-cf"):
                    token_len = retried.split(":", 1)[1] if ":" in retried else "0"
                    log_callback(f"[Debug] 最终页状态: final-page-wait-cf, token长度={token_len}")
                    if now - last_cf_retry_at >= 2:
                        if log_callback:
                            log_callback("[*] 最终页 Cloudflare 卡住，自动二次复用 Turnstile...")
                        try:
                            token = getTurnstileToken(log_callback=log_callback, cancel_callback=cancel_callback)
                            if token:
                                synced = page.run_js(
                                    """
const token = String(arguments[0] || '').trim();
const cfInput = document.querySelector('input[name="cf-turnstile-response"]');
if (!cfInput || !token) return false;
const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
if (nativeSetter) nativeSetter.call(cfInput, token);
else cfInput.value = token;
cfInput.dispatchEvent(new Event('input', { bubbles: true }));
cfInput.dispatchEvent(new Event('change', { bubbles: true }));
return String(cfInput.value || '').trim().length;
                                    """,
                                    token,
                                )
                                if log_callback:
                                    log_callback(f"[*] 最终页 Turnstile 回填完成，长度={synced}")
                        except Exception as cf_exc:
                            if log_callback:
                                log_callback(f"[Debug] 最终页 Turnstile 二次复用失败: {cf_exc}")
                        last_cf_retry_at = now

            cookies = page.cookies(all_domains=True, all_info=True) or []
            for item in cookies:
                if isinstance(item, dict):
                    name = str(item.get("name", "")).strip()
                    value = str(item.get("value", "")).strip()
                else:
                    name = str(getattr(item, "name", "")).strip()
                    value = str(getattr(item, "value", "")).strip()

                if name:
                    last_seen_names.add(name)

                if name == "sso" and value:
                    if log_callback:
                        log_callback("[*] 已获取到 sso cookie")
                    return value
        except PageDisconnectedError:
            refresh_active_page()
        except AccountRetryNeeded:
            raise
        except Exception:
            pass

        sleep_with_cancel(1, cancel_callback)

    raise Exception(
        f"等待超时：未获取到 sso cookie。已看到 cookies: {sorted(last_seen_names)}"
    )


class GrokRegisterGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Grok 注册机")
        self.root.geometry("1120x900")
        self.root.minsize(960, 700)
        self.is_running = False
        self.batch_count = 0
        self.success_count = 0
        self.fail_count = 0
        self.results = []
        self.stop_requested = False
        self.ui_queue = queue.Queue()
        self.accounts_output_file = ""
        self.root.report_callback_exception = self.report_callback_exception
        self.setup_ui()

    def report_callback_exception(self, exc_type, exc_value, exc_tb):
        write_crash_log("TK_CALLBACK", exc_type, exc_value, exc_tb)
        try:
            self.log(f"[-] GUI异常: {exc_value}")
        except Exception:
            pass
        try:
            messagebox.showerror("GUI异常", f"{exc_value}\n详情见: {CRASH_LOG_FILE}")
        except Exception:
            pass

    def setup_ui(self):
        load_config()
        main_frame = tk.Frame(self.root, bg=UI_BG, padx=10, pady=10)
        main_frame.pack(fill=tk.BOTH, expand=True)
        main_frame.grid_columnconfigure(0, weight=1)
        main_frame.grid_rowconfigure(3, weight=1)

        config_frame = tk.LabelFrame(
            main_frame,
            text="配置",
            bg=UI_PANEL_BG,
            fg=UI_FG,
            padx=10,
            pady=10,
            relief=tk.GROOVE,
            borderwidth=1,
        )
        config_frame.grid(row=0, column=0, sticky=tk.EW, pady=(0, 8))
        config_frame.grid_columnconfigure(1, weight=1, minsize=260)
        config_frame.grid_columnconfigure(3, weight=1, minsize=260)

        def add_label(row, column, text):
            tk_label(config_frame, text=text, bg=UI_PANEL_BG).grid(
                row=row,
                column=column,
                sticky=tk.W,
                padx=(0, 6),
                pady=3,
            )

        def add_field(widget, row, column, columnspan=1, sticky=tk.EW):
            widget.grid(
                row=row,
                column=column,
                columnspan=columnspan,
                sticky=sticky,
                padx=(0, 14),
                pady=3,
            )

        add_label(0, 0, "邮箱服务商:")
        self.email_provider_var = tk.StringVar(value=config.get("email_provider", "duckmail"))
        self.email_provider_combo = tk_option_menu(config_frame, self.email_provider_var, ["duckmail", "yyds", "cloudflare", "outlook"], width=12)
        add_field(self.email_provider_combo, 0, 1, sticky=tk.W)

        add_label(0, 2, "注册数量:")
        self.count_var = tk.StringVar(value=str(config.get("register_count", 1)))
        self.count_spinbox = tk.Spinbox(
            config_frame,
            from_=1,
            to=2500,
            width=8,
            textvariable=self.count_var,
            bg=UI_ENTRY_BG,
            fg=UI_FG,
            insertbackground=UI_FG,
            buttonbackground=UI_BUTTON_BG,
            disabledbackground="#2f2f2f",
            disabledforeground=UI_MUTED_FG,
            relief=tk.SOLID,
        )
        add_field(self.count_spinbox, 0, 3, sticky=tk.W)

        add_label(1, 0, "注册选项:")
        self.nsfw_var = tk.BooleanVar(value=config.get("enable_nsfw", True))
        self.nsfw_check = tk_checkbutton(config_frame, text="注册后开启 NSFW", variable=self.nsfw_var)
        add_field(self.nsfw_check, 1, 1, sticky=tk.W)

        add_label(1, 2, "代理（可选）:")
        self.proxy_var = tk.StringVar(value=config.get("proxy", ""))
        self.proxy_entry = tk_entry(config_frame, textvariable=self.proxy_var, width=34)
        add_field(self.proxy_entry, 1, 3)

        add_label(2, 0, "DuckMail API Key:")
        self.api_key_var = tk.StringVar(value=config.get("duckmail_api_key", ""))
        self.api_key_entry = tk_entry(config_frame, textvariable=self.api_key_var, width=34)
        add_field(self.api_key_entry, 2, 1)

        add_label(2, 2, "Cloudflare 鉴权模式:")
        self.cloudflare_auth_mode_var = tk.StringVar(value=config.get("cloudflare_auth_mode", "none"))
        self.cloudflare_auth_mode_combo = tk_option_menu(
            config_frame, self.cloudflare_auth_mode_var, ["query-key", "bearer", "x-api-key", "x-admin-auth", "none"], width=12
        )
        add_field(self.cloudflare_auth_mode_combo, 2, 3, sticky=tk.W)

        add_label(3, 0, "Cloudflare API Base:")
        self.cloudflare_api_base_var = tk.StringVar(value=config.get("cloudflare_api_base", ""))
        self.cloudflare_api_base_entry = tk_entry(config_frame, textvariable=self.cloudflare_api_base_var, width=72)
        add_field(self.cloudflare_api_base_entry, 3, 1, columnspan=3)

        add_label(4, 0, "Cloudflare API Key:")
        self.cloudflare_api_key_var = tk.StringVar(value=config.get("cloudflare_api_key", ""))
        self.cloudflare_api_key_entry = tk_entry(config_frame, textvariable=self.cloudflare_api_key_var, width=34)
        add_field(self.cloudflare_api_key_entry, 4, 1)

        add_label(4, 2, "CF 路径:")
        self.cloudflare_paths_var = tk.StringVar(
            value=",".join(
                [
                    config.get("cloudflare_path_domains", "/api/domains"),
                    config.get("cloudflare_path_accounts", "/api/new_address"),
                    config.get("cloudflare_path_token", "/api/token"),
                    config.get("cloudflare_path_messages", "/api/mails"),
                ]
            )
        )
        self.cloudflare_paths_entry = tk_entry(config_frame, textvariable=self.cloudflare_paths_var, width=34)
        add_field(self.cloudflare_paths_entry, 4, 3)

        add_label(5, 0, "Outlook 账号文件:")
        self.outlook_accounts_file_var = tk.StringVar(
            value=str(config.get("outlook_accounts_file", "./output/outlook_accounts.txt"))
        )
        self.outlook_accounts_file_entry = tk_entry(
            config_frame, textvariable=self.outlook_accounts_file_var, width=34
        )
        add_field(self.outlook_accounts_file_entry, 5, 1)

        add_label(5, 2, "每号别名数:")
        self.outlook_max_aliases_var = tk.StringVar(
            value=str(config.get("outlook_max_aliases_per_account", 5))
        )
        self.outlook_max_aliases_spin = tk.Spinbox(
            config_frame,
            from_=1,
            to=50,
            width=6,
            textvariable=self.outlook_max_aliases_var,
            bg=UI_ENTRY_BG,
            fg=UI_FG,
            insertbackground=UI_FG,
            buttonbackground=UI_BUTTON_BG,
            relief=tk.SOLID,
        )
        add_field(self.outlook_max_aliases_spin, 5, 3, sticky=tk.W)

        
        add_label(5, 0, "grok2api 本地入池:")
        self.grok2api_local_auto_var = tk.BooleanVar(value=bool(config.get("grok2api_auto_add_local", True)))
        self.grok2api_local_auto_check = tk_checkbutton(config_frame, variable=self.grok2api_local_auto_var)
        add_field(self.grok2api_local_auto_check, 5, 1, sticky=tk.W)

        add_label(5, 2, "grok2api 池名:")
        self.grok2api_pool_name_var = tk.StringVar(value=str(config.get("grok2api_pool_name", "ssoBasic")))
        self.grok2api_pool_name_combo = tk_option_menu(
            config_frame, self.grok2api_pool_name_var, ["ssoBasic", "ssoSuper"], width=12
        )
        add_field(self.grok2api_pool_name_combo, 5, 3, sticky=tk.W)

        add_label(6, 0, "本地 token.json:")
        self.grok2api_local_file_var = tk.StringVar(value=str(config.get("grok2api_local_token_file", "")))
        self.grok2api_local_file_entry = tk_entry(config_frame, textvariable=self.grok2api_local_file_var, width=72)
        add_field(self.grok2api_local_file_entry, 6, 1, columnspan=3)

        add_label(7, 0, "grok2api 远端入池:")
        self.grok2api_remote_auto_var = tk.BooleanVar(value=bool(config.get("grok2api_auto_add_remote", False)))
        self.grok2api_remote_auto_check = tk_checkbutton(config_frame, variable=self.grok2api_remote_auto_var)
        add_field(self.grok2api_remote_auto_check, 7, 1, sticky=tk.W)

        add_label(8, 0, "grok2api 远端 Base:")
        self.grok2api_remote_base_var = tk.StringVar(value=str(config.get("grok2api_remote_base", "")))
        self.grok2api_remote_base_entry = tk_entry(config_frame, textvariable=self.grok2api_remote_base_var, width=72)
        add_field(self.grok2api_remote_base_entry, 8, 1, columnspan=3)

        add_label(9, 0, "grok2api 远端 app_key:")
        self.grok2api_remote_key_var = tk.StringVar(value=str(config.get("grok2api_remote_app_key", "")))
        self.grok2api_remote_key_entry = tk_entry(config_frame, textvariable=self.grok2api_remote_key_var, width=72)
        add_field(self.grok2api_remote_key_entry, 9, 1, columnspan=3)

        btn_frame = tk.Frame(main_frame, bg=UI_BG)
        btn_frame.grid(row=1, column=0, sticky=tk.EW, pady=(0, 6))
        self.start_btn = tk_button(btn_frame, text="开始注册", command=self.start_registration)
        self.start_btn.pack(side=tk.LEFT, padx=5)
        self.stop_btn = tk_button(btn_frame, text="停止", command=self.stop_registration, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=5)
        self.clear_btn = tk_button(btn_frame, text="清空日志", command=self.clear_log)
        self.clear_btn.pack(side=tk.LEFT, padx=5)

        status_frame = tk.Frame(main_frame, bg=UI_BG)
        status_frame.grid(row=2, column=0, sticky=tk.EW, pady=(0, 6))
        self.status_var = tk.StringVar(value="就绪")
        tk_label(status_frame, text="状态: ").pack(side=tk.LEFT)
        self.status_label = tk.Label(status_frame, textvariable=self.status_var, bg=UI_BG, fg="green")
        self.status_label.pack(side=tk.LEFT)
        self.stats_var = tk.StringVar(value="成功: 0 | 失败: 0")
        tk.Label(status_frame, textvariable=self.stats_var, bg=UI_BG, fg=UI_FG).pack(side=tk.RIGHT)
        log_frame = tk.LabelFrame(
            main_frame,
            text="日志",
            bg=UI_PANEL_BG,
            fg=UI_FG,
            padx=5,
            pady=5,
            relief=tk.GROOVE,
            borderwidth=1,
        )
        log_frame.grid(row=3, column=0, sticky=tk.NSEW)
        log_frame.grid_columnconfigure(0, weight=1)
        log_frame.grid_rowconfigure(0, weight=1)
        self.log_text = scrolledtext.ScrolledText(
            log_frame,
            height=18,
            width=60,
            bg="#111111",
            fg="#f5f5f5",
            insertbackground="#f5f5f5",
            selectbackground="#345a8a",
            selectforeground="#ffffff",
            relief=tk.SOLID,
            borderwidth=1,
            highlightthickness=1,
            highlightbackground="#555555",
        )
        self.log_text.grid(row=0, column=0, sticky=tk.NSEW)
        self.log("[*] GUI 已就绪，配置已加载")
        self.log(f"[*] 当前邮箱服务商: {self.email_provider_var.get()} | 注册数量: {self.count_var.get()}")

    def log(self, message):
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{timestamp}] {message}"
        safe_print(line, flush=True)
        self.log_text.insert(tk.END, f"{line}\n")
        self.log_text.see(tk.END)

    def clear_log(self):
        self.log_text.delete(1.0, tk.END)

    def update_stats(self):
        self.stats_var.set(f"成功: {self.success_count} | 失败: {self.fail_count}")

    def _set_running_ui(self, running):
        self.is_running = running
        self.start_btn.config(state=tk.DISABLED if running else tk.NORMAL)
        self.stop_btn.config(state=tk.NORMAL if running else tk.DISABLED)
        self.status_var.set("运行中..." if running else "就绪")
        self.status_label.config(foreground="blue" if running else "green")

    def should_stop(self):
        return self.stop_requested or not self.is_running

    def start_registration(self):
        if self.is_running:
            self.log("[!] 当前已有任务在运行")
            return

        config["email_provider"] = self.email_provider_var.get().strip() or "duckmail"
        config["enable_nsfw"] = bool(self.nsfw_var.get())
        config["proxy"] = self.proxy_var.get().strip()
        config["duckmail_api_key"] = self.api_key_var.get().strip()
        config["cloudflare_api_base"] = self.cloudflare_api_base_var.get().strip()
        config["cloudflare_api_key"] = self.cloudflare_api_key_var.get().strip()
        config["cloudflare_auth_mode"] = self.cloudflare_auth_mode_var.get().strip() or "none"

        config["outlook_accounts_file"] = self.outlook_accounts_file_var.get().strip() or "./output/outlook_accounts.txt"
        try:
            config["outlook_max_aliases_per_account"] = max(
                1, min(50, int(self.outlook_max_aliases_var.get() or 5))
            )
        except Exception:
            config["outlook_max_aliases_per_account"] = 5
        config["grok2api_auto_add_local"] = bool(self.grok2api_local_auto_var.get())
        config["grok2api_local_token_file"] = self.grok2api_local_file_var.get().strip()
        config["grok2api_pool_name"] = self.grok2api_pool_name_var.get().strip() or "ssoBasic"
        config["grok2api_auto_add_remote"] = bool(self.grok2api_remote_auto_var.get())
        config["grok2api_remote_base"] = self.grok2api_remote_base_var.get().strip()
        config["grok2api_remote_app_key"] = self.grok2api_remote_key_var.get().strip()
        raw_paths = [x.strip() for x in self.cloudflare_paths_var.get().split(",") if x.strip()]
        if len(raw_paths) >= 4:
            config["cloudflare_path_domains"] = raw_paths[0] if raw_paths[0].startswith("/") else ("/" + raw_paths[0])
            config["cloudflare_path_accounts"] = raw_paths[1] if raw_paths[1].startswith("/") else ("/" + raw_paths[1])
            config["cloudflare_path_token"] = raw_paths[2] if raw_paths[2].startswith("/") else ("/" + raw_paths[2])
            config["cloudflare_path_messages"] = raw_paths[3] if raw_paths[3].startswith("/") else ("/" + raw_paths[3])
        save_config()
        if config["email_provider"] == "cloudflare" and not config["cloudflare_api_base"]:
            self.log("[!] Cloudflare 模式需要先填写 Cloudflare API Base")
            return
        if config["email_provider"] in ("outlook", "hotmail"):
            accounts_path = Path(config.get("outlook_accounts_file") or "./output/outlook_accounts.txt").expanduser()
            if not accounts_path.is_file():
                self.log(f"[!] Outlook 模式需要账号文件: {accounts_path}")
                self.log("[!] 每行格式: email----password----client_id----refresh_token")
                return
            try:
                pool = get_outlook_pool(force_reload=True)
                stats = pool.stats()
                self.log(
                    f"[*] Outlook 池: 账号={stats['accounts']} "
                    f"已禁用={stats['disabled']} 剩余别名容量≈{stats['ready_capacity']}"
                )
                if stats["ready_capacity"] <= 0:
                    self.log("[!] Outlook 别名容量为 0，请增加账号或提高每号别名数 / 重置 state")
                    return
            except Exception as exc:
                self.log(f"[!] Outlook 账号池加载失败: {exc}")
                return
        try:
            count = int(self.count_var.get())
        except Exception:
            self.log("[!] 注册数量无效")
            return
        config["register_count"] = count
        save_config()
        self.stop_requested = False
        self.success_count = 0
        self.fail_count = 0
        self.grok2api_import_success = 0
        self.grok2api_import_fail = 0
        self.results = []
        now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = str(ensure_output_dir())
        self.accounts_output_file = os.path.join(out_dir, f"accounts_{now}.txt")
        self.update_stats()
        self._set_running_ui(True)
        self.log(f"[*] 配置已保存，开始执行。目标数量: {count}")
        self.log(f"[*] 成功账号将实时保存到: {self.accounts_output_file}")
        threading.Thread(
            target=self.run_registration,
            args=(count,),
            daemon=True,
        ).start()

    def stop_registration(self):
        self.stop_requested = True
        self.log("[!] 用户停止注册")
        try:
            stop_browser()
            self.log("[*] 已关闭注册浏览器")
        except Exception as exc:
            self.log(f"[Debug] 关闭注册浏览器失败: {exc}")
        try:
            from grok_register.cpa_xai.browser_confirm import shutdown_mint_browsers

            shutdown_mint_browsers()
            self.log("[*] 已关闭 CPA mint 浏览器")
        except Exception as exc:
            self.log(f"[Debug] 关闭 CPA mint 浏览器失败: {exc}")

    def run_registration(self, count):
        try:
            start_browser(log_callback=self.log)
            self.log("[*] 浏览器已启动")
            i = 0
            retry_count_for_slot = 0
            max_slot_retry = 3
            while i < count:
                if self.should_stop():
                    break
                self.log(f"--- 开始第 {i + 1}/{count} 个账号 ---")
                try:
                    email = ""
                    dev_token = ""
                    code = ""
                    mail_ok = False
                    max_mail_retry = get_max_mail_retry()
                    for mail_try in range(1, max_mail_retry + 1):
                        self.log(f"[*] 1. 打开注册页 (尝试 {mail_try}/{max_mail_retry})")
                        open_signup_page(
                            log_callback=self.log, cancel_callback=self.should_stop
                        )
                        self.log("[*] 2. 创建邮箱并提交")
                        try:
                            email, dev_token = fill_email_and_submit(
                                log_callback=self.log, cancel_callback=self.should_stop
                            )
                        except EmailDomainRejected as domain_exc:
                            if mail_try < max_mail_retry:
                                self.log(f"[!] 邮箱域名被拒绝，自动更换域名重试: {domain_exc}")
                                restart_browser(log_callback=self.log)
                                sleep_with_cancel(1, self.should_stop)
                                continue
                            raise
                        self.log(f"[*] 邮箱: {email}")
                        self.log(f"[Debug] 邮箱credential(jwt): {dev_token}")
                        try:
                            ensure_output_dir()
                            with open(
                                str(OUTPUT_DIR / "mail_credentials.txt"),
                                "a",
                                encoding="utf-8",
                            ) as f:
                                f.write(f"{email}\t{dev_token}\n")
                        except Exception:
                            pass
                        self.log("[*] 3. 拉取验证码")
                        try:
                            code = fill_code_and_submit(
                                email,
                                dev_token,
                                log_callback=self.log,
                                cancel_callback=self.should_stop,
                            )
                            mail_ok = True
                            break
                        except Exception as mail_exc:
                            msg = str(mail_exc)
                            if email:
                                handle_outlook_mail_failure(email, msg, log_callback=self.log)
                            retryable = (
                                "未收到验证码" in msg
                                or "验证码" in msg
                                or "域名被拒绝" in msg
                                or "限流" in msg
                                or "已禁用该邮箱" in msg
                                or "自动填写/提交失败" in msg
                            )
                            if retryable and mail_try < max_mail_retry:
                                self.log(f"[!] 本邮箱未取到验证码，自动更换新邮箱重试: {msg}")
                                restart_browser(log_callback=self.log)
                                sleep_with_cancel(1, self.should_stop)
                                continue
                            raise

                    if not mail_ok:
                        raise Exception(f"验证码阶段失败，已连续 {max_mail_retry} 次未收到验证码，跳过当前账号")
                    self.log(f"[*] 验证码: {code}")
                    self.log("[*] 4. 填写资料")
                    profile = fill_profile_and_submit(
                        log_callback=self.log, cancel_callback=self.should_stop
                    )
                    self.log(f"[*] 资料已填: {profile.get('given_name')} {profile.get('family_name')}")
                    self.log("[*] 5. 等待 sso cookie")
                    sso = wait_for_sso_cookie(
                        log_callback=self.log, cancel_callback=self.should_stop
                    )
                    if config.get("browser_age_gate", True):
                        self.log("[*] 5.5 网页年龄确认（发消息 + 出生年 + 保存）")
                        try:
                            age_ok, sso2, age_msg = complete_browser_age_gate(
                                sso,
                                log_callback=self.log,
                                cancel_callback=self.should_stop,
                            )
                            if sso2:
                                sso = sso2
                            if age_ok:
                                self.log(f"[+] 网页年龄确认成功: {age_msg}")
                            else:
                                self.log(f"[!] 网页年龄确认未完成，继续保存账号: {age_msg}")
                        except Exception as age_exc:
                            self.log(f"[!] 网页年龄确认异常，继续保存账号: {age_exc}")
                    if config.get("enable_nsfw", True):
                        self.log("[*] 6. 开启 NSFW")
                        nsfw_ok, nsfw_msg = enable_nsfw_for_token(
                            sso, log_callback=self.log
                        )
                        if nsfw_ok:
                            self.log(f"[+] NSFW 开启成功: {nsfw_msg}")
                        else:
                            self.log(f"[!] NSFW 未开启，继续保存账号: {nsfw_msg}")
                    self.results.append({"email": email, "sso": sso, "profile": profile})
                    try:
                        line = f"{email}----{profile.get('password','')}----{sso}\n"
                        with open(self.accounts_output_file, "a", encoding="utf-8") as f:
                            f.write(line)
                    except Exception as file_exc:
                        self.log(f"[Debug] 保存账号文件失败: {file_exc}")
                    try:
                        g2a = add_token_to_grok2api_pools(
                            sso, email=email, log_callback=self.log
                        ) or {}
                        remote_state = g2a.get("remote")
                        local_state = g2a.get("local")
                        if remote_state is True:
                            self.grok2api_import_success += 1
                        elif remote_state is False:
                            self.grok2api_import_fail += 1
                        elif local_state is True:
                            self.grok2api_import_success += 1
                        elif local_state is False:
                            self.grok2api_import_fail += 1
                    except Exception as g2a_exc:
                        self.grok2api_import_fail += 1
                        self.log(f"[!] grok2api: {g2a_exc}")
                    run_cpa_and_sub2api_export(
                        email,
                        profile.get("password", "") or "",
                        sso,
                        log_callback=self.log,
                    )
                    self.success_count += 1
                    retry_count_for_slot = 0
                    i += 1
                    self.log(f"[+] 注册成功: {email}")
                    if (
                        self.success_count > 0
                        and self.success_count % MEMORY_CLEANUP_INTERVAL == 0
                        and i < count
                    ):
                        cleanup_runtime_memory(
                            log_callback=self.log,
                            reason=f"已成功 {self.success_count} 个账号，执行定期清理",
                        )
                except RegistrationCancelled:
                    self.log("[!] 注册被用户停止")
                    break
                except AccountRetryNeeded as exc:
                    retry_count_for_slot += 1
                    if retry_count_for_slot <= max_slot_retry:
                        self.log(
                            f"[!] 当前账号流程卡住，重试第 {retry_count_for_slot}/{max_slot_retry} 次: {exc}"
                        )
                    else:
                        self.fail_count += 1
                        self.log(
                            f"[-] 当前账号已达到最大重试次数，跳过: {exc}"
                        )
                        retry_count_for_slot = 0
                        i += 1
                except Exception as exc:
                    self.fail_count += 1
                    retry_count_for_slot = 0
                    i += 1
                    self.log(f"[-] 注册失败: {exc}")
                finally:
                    self.update_stats()
                    if self.should_stop() or i >= count:
                        break
                    if browser is None:
                        start_browser(log_callback=self.log)
                    else:
                        restart_browser(log_callback=self.log)
                    sleep_with_cancel(1, self.should_stop)
        except Exception as exc:
            self.log(f"[!] 任务异常: {exc}")
        finally:
            stop_browser()
            self._set_running_ui(False)
            self.log(
                f"[*] 任务结束。注册成功 {self.success_count} | 注册失败 {self.fail_count} | "
                f"grok2api导入成功 {getattr(self, 'grok2api_import_success', 0)} | "
                f"grok2api导入失败 {getattr(self, 'grok2api_import_fail', 0)}"
            )




def normalize_cpa_cloud_api_base(raw_base):
    base = (raw_base or "").strip().rstrip("/")
    if not base:
        return ""
    if not re.match(r"^https?://", base, re.I):
        base = "http://" + base
    base = re.sub(r"/v0/management/?$", "", base, flags=re.I).rstrip("/")
    return base + "/v0/management"


def get_cpa_cloud_management_key(cfg):
    # Env wins so config.json can omit the secret if desired.
    return (
        os.environ.get("CPA_CLOUD_MANAGEMENT_KEY")
        or os.environ.get("CLI_PROXY_MANAGEMENT_KEY")
        or str(cfg.get("cpa_cloud_management_key") or "")
    ).strip()


def upload_cpa_auth_file_to_cloud(cpa_path, cfg=None, log_callback=None):
    """Upload one local CPA/OIDC JSON auth file to CLI Proxy cloud /auth-files."""
    cfg = cfg or config
    log = log_callback or (lambda m: None)
    if not cfg.get("cpa_cloud_upload_enabled", False):
        return {"ok": False, "skipped": True, "reason": "disabled"}
    path = os.path.abspath(os.path.expanduser(str(cpa_path or "")))
    if not path or not os.path.isfile(path):
        log(f"[cloud-cpa] upload skipped: file not found: {path}")
        return {"ok": False, "error": "file_not_found", "path": path}
    api_base = normalize_cpa_cloud_api_base(cfg.get("cpa_cloud_api_base") or os.environ.get("CPA_CLOUD_API_BASE") or "")
    if not api_base:
        log("[cloud-cpa] upload skipped: cpa_cloud_api_base is empty")
        return {"ok": False, "error": "missing_api_base", "path": path}
    key = get_cpa_cloud_management_key(cfg)
    if not key:
        log("[cloud-cpa] upload skipped: management key is empty")
        return {"ok": False, "error": "missing_management_key", "path": path}
    url = api_base + "/auth-files"
    timeout = config_int("cpa_cloud_upload_timeout", 30, minimum=5, maximum=180)
    name = os.path.basename(path)
    retries = config_int("cpa_cloud_upload_retries", 3, minimum=1, maximum=10)
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            with open(path, "rb") as fh:
                files = {"file": (name, fh, "application/json")}
                headers = {"Authorization": "Bearer " + key}
                res = std_requests.post(url, headers=headers, files=files, timeout=timeout)
            preview = response_preview(res, 300)
            if 200 <= res.status_code < 300:
                try:
                    data = res.json()
                except Exception:
                    data = {"raw": preview}
                uploaded = data.get("uploaded") if isinstance(data, dict) else None
                suffix = f" uploaded={uploaded}" if uploaded is not None else ""
                log(f"[cloud-cpa] uploaded -> {name} status={res.status_code}{suffix}")
                return {"ok": True, "status_code": res.status_code, "path": path, "name": name, "response": data}
            last_error = f"status={res.status_code} body={preview}"
            if attempt < retries and res.status_code in (408, 429, 500, 502, 503, 504):
                log(f"[cloud-cpa] upload retry {attempt}/{retries}: {last_error}")
                time.sleep(min(2 * attempt, 8))
                continue
            log(f"[cloud-cpa] upload failed: {last_error}")
            return {"ok": False, "status_code": res.status_code, "path": path, "name": name, "error": preview}
        except Exception as exc:
            last_error = str(exc)
            if attempt < retries:
                log(f"[cloud-cpa] upload retry {attempt}/{retries}: {exc}")
                time.sleep(min(2 * attempt, 8))
                continue
            log(f"[cloud-cpa] upload exception: {exc}")
            return {"ok": False, "path": path, "name": name, "error": str(exc)}
    return {"ok": False, "path": path, "name": name, "error": last_error or "unknown"}


def run_cpa_and_sub2api_export(email, password, sso, log_callback=None):
    page = _tls_get_page()
    browser = _tls_get_browser()
    """Mint CPA xAI auth and convert it to Sub2API JSON after a successful registration."""
    log = log_callback or (lambda m: None)
    if not config.get("cpa_export_enabled", True):
        log("[cpa] export disabled")
        return {"ok": False, "skipped": True, "reason": "disabled"}
    try:
        from grok_register import cpa_export

        page_obj = page
        cookies = None
        try:
            cookies = cpa_export.export_cookies_from_page(page_obj)
        except Exception:
            cookies = None
        # The registration page is no longer needed once SSO/password/cookies are
        # captured. Close it before CPA mint so each account cleans its browser
        # profile instead of leaving the success page open during OIDC export.
        try:
            stop_browser()
            log("[*] 注册浏览器已关闭并清理痕迹，开始 CPA/Sub2API 导出")
            # Give Chrome a moment to fully release ports / profile locks on Windows.
            time.sleep(0.8)
        except Exception as close_exc:
            log(f"[Debug] 注册浏览器关闭失败: {close_exc}")
        result = cpa_export.export_cpa_xai_for_account(
            email,
            password,
            page=None,
            cookies=cookies,
            sso=sso,
            config=config,
            log_callback=log,
        )
        if result.get("ok"):
            log(f"[cpa] auth -> {result.get('path')}")
            cloud_path = result.get("cpa_path") or result.get("path")
            cloud_res = upload_cpa_auth_file_to_cloud(cloud_path, config, log)
            result["cloud_cpa_upload"] = cloud_res
            sub = result.get("sub2api") or {}
            if sub.get("ok"):
                log(f"[sub2api] json -> {sub.get('combined_path') or sub.get('path')}")
            elif result.get("sub2api_error"):
                log(f"[sub2api] export failed: {result.get('sub2api_error')}")
        else:
            log(f"[cpa] auth 未成功: {result.get('error') or result}")
        return result
    except Exception as exc:
        log(f"[cpa/sub2api] export exception: {exc}")
        if config.get("cpa_mint_required", False):
            raise
        return {"ok": False, "error": str(exc)}
    finally:
        # CPA mint uses its own standalone Chromium.  Do not leave that page open
        # after a registration; otherwise it looks like the registrar never
        # closes/cleans up even though the main register browser is stopped.
        try:
            from grok_register.cpa_xai.browser_confirm import shutdown_mint_browsers

            shutdown_mint_browsers()
            log("[cpa] mint browser closed")
        except Exception as cleanup_exc:
            log(f"[cpa] mint browser cleanup skipped: {cleanup_exc}")

class CliStopController:
    def __init__(self):
        self.stop_requested = False

    def should_stop(self):
        return self.stop_requested

    def stop(self):
        self.stop_requested = True


def cli_log(message):
    timestamp = datetime.datetime.now().strftime("%H:%M:%S")
    safe_print(f"[{timestamp}] {message}", flush=True)


def run_registration_cli(count):
    controller = CliStopController()
    success_count = 0
    fail_count = 0
    grok2api_import_success = 0
    grok2api_import_fail = 0
    retry_count_for_slot = 0
    max_slot_retry = 3
    out_dir = str(ensure_output_dir())
    accounts_output_file = os.path.join(
        out_dir,
        f"accounts_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
    )
    cli_log(f"[*] 终端模式启动，目标数量: {count}")
    cli_log(f"[*] 成功账号将实时保存到: {accounts_output_file}")
    try:
        start_browser(log_callback=cli_log)
        cli_log("[*] 浏览器已启动")
        i = 0
        while i < count:
            if controller.should_stop():
                break
            cli_log(f"--- 开始第 {i + 1}/{count} 个账号 ---")
            try:
                email = ""
                dev_token = ""
                code = ""
                mail_ok = False
                max_mail_retry = get_max_mail_retry()
                for mail_try in range(1, max_mail_retry + 1):
                    cli_log(f"[*] 1. 打开注册页 (尝试 {mail_try}/{max_mail_retry})")
                    open_signup_page(
                        log_callback=cli_log, cancel_callback=controller.should_stop
                    )
                    cli_log("[*] 2. 创建邮箱并提交")
                    try:
                        email, dev_token = fill_email_and_submit(
                            log_callback=cli_log, cancel_callback=controller.should_stop
                        )
                    except EmailDomainRejected as domain_exc:
                        if mail_try < max_mail_retry:
                            cli_log(f"[!] 邮箱域名被拒绝，自动更换域名重试: {domain_exc}")
                            restart_browser(log_callback=cli_log)
                            sleep_with_cancel(1, controller.should_stop)
                            continue
                        raise
                    cli_log(f"[*] 邮箱: {email}")
                    cli_log(f"[Debug] 邮箱credential(jwt): {dev_token}")
                    try:
                        ensure_output_dir()
                        ensure_output_dir()
                        with open(
                            str(OUTPUT_DIR / "mail_credentials.txt"),
                            "a",
                            encoding="utf-8",
                        ) as f:
                            f.write(f"{email}\t{dev_token}\n")
                    except Exception:
                        pass
                    cli_log("[*] 3. 拉取验证码")
                    try:
                        code = fill_code_and_submit(
                            email,
                            dev_token,
                            log_callback=cli_log,
                            cancel_callback=controller.should_stop,
                        )
                        mail_ok = True
                        break
                    except Exception as mail_exc:
                        msg = str(mail_exc)
                        if ("未收到验证码" in msg or "验证码" in msg or "域名被拒绝" in msg) and mail_try < max_mail_retry:
                            cli_log(f"[!] 本邮箱未取到验证码，自动更换新邮箱重试: {msg}")
                            restart_browser(log_callback=cli_log)
                            sleep_with_cancel(1, controller.should_stop)
                            continue
                        raise

                if not mail_ok:
                    raise Exception(f"验证码阶段失败，已连续 {max_mail_retry} 次未收到验证码，跳过当前账号")
                cli_log(f"[*] 验证码: {code}")
                cli_log("[*] 4. 填写资料")
                profile = fill_profile_and_submit(
                    log_callback=cli_log, cancel_callback=controller.should_stop
                )
                cli_log(f"[*] 资料已填: {profile.get('given_name')} {profile.get('family_name')}")
                cli_log("[*] 5. 等待 sso cookie")
                sso = wait_for_sso_cookie(
                    log_callback=cli_log, cancel_callback=controller.should_stop
                )
                if config.get("browser_age_gate", True):
                    cli_log("[*] 5.5 网页年龄确认（发消息 + 出生年 + 保存）")
                    try:
                        age_ok, sso2, age_msg = complete_browser_age_gate(
                            sso,
                            log_callback=cli_log,
                            cancel_callback=controller.should_stop,
                        )
                        if sso2:
                            sso = sso2
                        if age_ok:
                            cli_log(f"[+] 网页年龄确认成功: {age_msg}")
                        else:
                            cli_log(f"[!] 网页年龄确认未完成，继续保存账号: {age_msg}")
                    except Exception as age_exc:
                        cli_log(f"[!] 网页年龄确认异常，继续保存账号: {age_exc}")
                if config.get("enable_nsfw", True):
                    cli_log("[*] 6. 开启 NSFW")
                    nsfw_ok, nsfw_msg = enable_nsfw_for_token(
                        sso, log_callback=cli_log
                    )
                    if nsfw_ok:
                        cli_log(f"[+] NSFW 开启成功: {nsfw_msg}")
                    else:
                        cli_log(f"[!] NSFW 未开启，继续保存账号: {nsfw_msg}")
                try:
                    line = f"{email}----{profile.get('password','')}----{sso}\n"
                    with open(accounts_output_file, "a", encoding="utf-8") as f:
                        f.write(line)
                except Exception as file_exc:
                    cli_log(f"[Debug] 保存账号文件失败: {file_exc}")
                try:
                    g2a = add_token_to_grok2api_pools(
                        sso, email=email, log_callback=cli_log
                    ) or {}
                    remote_state = g2a.get("remote")
                    local_state = g2a.get("local")
                    if remote_state is True:
                        grok2api_import_success += 1
                    elif remote_state is False:
                        grok2api_import_fail += 1
                    elif local_state is True:
                        grok2api_import_success += 1
                    elif local_state is False:
                        grok2api_import_fail += 1
                except Exception as g2a_exc:
                    grok2api_import_fail += 1
                    cli_log(f"[!] grok2api: {g2a_exc}")
                run_cpa_and_sub2api_export(
                    email,
                    profile.get("password", "") or "",
                    sso,
                    log_callback=cli_log,
                )
                success_count += 1
                retry_count_for_slot = 0
                i += 1
                cli_log(f"[+] 注册成功: {email}")
                cli_log(
                    f"[*] 当前统计: 成功 {success_count} | 失败 {fail_count} | "
                    f"grok2api导入成功 {grok2api_import_success}"
                )
                if success_count > 0 and success_count % MEMORY_CLEANUP_INTERVAL == 0 and i < count:
                    cleanup_runtime_memory(
                        log_callback=cli_log,
                        reason=f"已成功 {success_count} 个账号，执行定期清理",
                    )
            except RegistrationCancelled:
                cli_log("[!] 注册被停止")
                break
            except AccountRetryNeeded as exc:
                retry_count_for_slot += 1
                if retry_count_for_slot <= max_slot_retry:
                    cli_log(
                        f"[!] 当前账号流程卡住，重试第 {retry_count_for_slot}/{max_slot_retry} 次: {exc}"
                    )
                else:
                    fail_count += 1
                    retry_count_for_slot = 0
                    i += 1
                    cli_log(f"[-] 当前账号已达到最大重试次数，跳过: {exc}")
            except Exception as exc:
                fail_count += 1
                retry_count_for_slot = 0
                i += 1
                cli_log(f"[-] 注册失败: {exc}")
            finally:
                if controller.should_stop() or i >= count:
                    break
                if browser is None:
                    start_browser(log_callback=cli_log)
                else:
                    restart_browser(log_callback=cli_log)
                sleep_with_cancel(1, controller.should_stop)
    except KeyboardInterrupt:
        controller.stop()
        cli_log("[!] 收到 Ctrl+C，正在停止并清理")
    except Exception as exc:
        cli_log(f"[!] 任务异常: {exc}")
    finally:
        cleanup_runtime_memory(log_callback=cli_log, reason="任务结束")
        cli_log(
            f"[*] 任务结束。成功 {success_count} | 失败 {fail_count} | "
            f"grok2api导入成功 {grok2api_import_success} | "
            f"grok2api导入失败 {grok2api_import_fail}"
        )


def main_cli():
    load_config()
    count = int(config.get("register_count", 1) or 1)
    cli_log("[*] CLI 已加载配置")
    cli_log(f"[*] 当前邮箱服务商: {config.get('email_provider', 'duckmail')} | 注册数量: {count}")
    cli_log("[*] 输入 start 后开始；按 Ctrl+C 可强制停止")
    try:
        command = input("> ").strip().lower()
    except KeyboardInterrupt:
        cli_log("[!] 已取消")
        return
    if command != "start":
        cli_log("[!] 未输入 start，已退出")
        return
    run_registration_cli(count)


def main():
    if len(sys.argv) > 1 and sys.argv[1].strip().lower() in ("start", "cli", "--cli"):
        main_cli()
        return
    root = tk.Tk()
    setup_light_theme(root)
    app = GrokRegisterGUI(root)
    def _on_close():
        try:
            app.stop_requested = True
        except Exception:
            pass
        try:
            stop_browser()
        except Exception:
            pass
        try:
            from grok_register.cpa_xai.browser_confirm import shutdown_mint_browsers

            shutdown_mint_browsers()
        except Exception:
            pass
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", _on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
