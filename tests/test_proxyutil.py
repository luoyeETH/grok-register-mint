"""Unit tests for Chromium proxy helpers / LocalAuthProxyBridge."""

from __future__ import annotations

import socket
import unittest

from grok_register.cpa_xai.proxyutil import (
    LocalAuthProxyBridge,
    apply_browser_proxy_option,
    has_proxy_auth,
    is_proxy_connection_error,
    prepare_chromium_proxy,
    proxy_for_chromium,
    proxy_log_label,
    resolve_proxy,
    set_runtime_proxy,
    strip_proxy_auth,
)


class _DummyOptions:
    def __init__(self) -> None:
        self.args: list[str] = []
        self.proxy = None

    def set_argument(self, *parts) -> None:
        if len(parts) == 1:
            self.args.append(parts[0])
        else:
            self.args.append("=".join(str(p) for p in parts))

    def set_proxy(self, proxy: str) -> None:
        self.proxy = proxy


class ProxyUtilTests(unittest.TestCase):
    def tearDown(self) -> None:
        set_runtime_proxy(None)

    def test_has_proxy_auth(self) -> None:
        self.assertTrue(has_proxy_auth("http://user:pass@1.2.3.4:8080"))
        self.assertFalse(has_proxy_auth("http://1.2.3.4:8080"))
        self.assertFalse(has_proxy_auth(""))

    def test_proxy_for_chromium_strips_scheme_host_port(self) -> None:
        self.assertEqual(
            proxy_for_chromium("http://1.2.3.4:8080"),
            "http://1.2.3.4:8080",
        )
        self.assertEqual(
            proxy_for_chromium("1.2.3.4:8080"),
            "http://1.2.3.4:8080",
        )

    def test_proxy_for_chromium_rejects_auth(self) -> None:
        with self.assertRaises(ValueError):
            proxy_for_chromium("http://user:pass@1.2.3.4:8080")

    def test_strip_proxy_auth(self) -> None:
        self.assertEqual(
            strip_proxy_auth("http://user:pass@1.2.3.4:8080"),
            "http://1.2.3.4:8080",
        )
        self.assertEqual(strip_proxy_auth("user:pass@1.2.3.4:8080"), "1.2.3.4:8080")

    def test_proxy_log_label_redacts_userinfo(self) -> None:
        label = proxy_log_label("http://user:secret@1.2.3.4:8080")
        self.assertIn("user:***@", label)
        self.assertNotIn("secret", label)

    def test_resolve_proxy_priority(self) -> None:
        set_runtime_proxy("http://runtime:1")
        self.assertEqual(resolve_proxy("http://explicit:2"), "http://explicit:2")
        self.assertEqual(resolve_proxy(None), "http://runtime:1")
        self.assertEqual(resolve_proxy(""), "http://runtime:1")

    def test_prepare_chromium_proxy_no_auth(self) -> None:
        chrome, bridge = prepare_chromium_proxy("http://1.2.3.4:8080")
        self.assertEqual(chrome, "http://1.2.3.4:8080")
        self.assertIsNone(bridge)

    def test_prepare_chromium_proxy_with_auth_starts_bridge(self) -> None:
        chrome, bridge = prepare_chromium_proxy("http://user:pass@127.0.0.1:65530")
        try:
            self.assertIsNotNone(bridge)
            assert bridge is not None
            self.assertTrue(chrome.startswith("http://127.0.0.1:"))
            # local bridge should accept TCP connect
            host, port_s = chrome.rsplit(":", 1)
            host = host.replace("http://", "")
            with socket.create_connection((host, int(port_s)), timeout=2):
                pass
        finally:
            if bridge is not None:
                bridge.stop()

    def test_local_auth_bridge_injects_proxy_authorization(self) -> None:
        bridge = LocalAuthProxyBridge("http://alice:secret@127.0.0.1:9")
        injected = bridge.inject_proxy_auth(
            b"GET http://x/ HTTP/1.1\r\nHost: x\r\n\r\n"
        )
        self.assertIn(b"Proxy-Authorization: Basic ", injected)
        # already present → leave alone
        again = bridge.inject_proxy_auth(injected)
        self.assertEqual(again.count(b"Proxy-Authorization:"), 1)

    def test_apply_browser_proxy_option_set_proxy(self) -> None:
        opts = _DummyOptions()
        apply_browser_proxy_option(opts, "http://127.0.0.1:9")
        self.assertEqual(opts.proxy, "http://127.0.0.1:9")

    def test_is_proxy_connection_error(self) -> None:
        self.assertTrue(
            is_proxy_connection_error(
                Exception("Could not connect to proxy 1.2.3.4:8080"),
                "http://1.2.3.4:8080",
            )
        )
        self.assertTrue(
            is_proxy_connection_error(Exception("ERR_PROXY_CONNECTION_FAILED"))
        )
        self.assertFalse(
            is_proxy_connection_error(Exception("unrelated dns failure"), "http://1.2.3.4:8080")
        )


if __name__ == "__main__":
    unittest.main()
