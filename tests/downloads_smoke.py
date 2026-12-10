#!/usr/bin/env python3
"""Headless Chromium smoke test for jibidyos.com direct download widget on /products/daw/ and /downloads/."""
from __future__ import annotations

import base64
import functools
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class _StdlibWS:
    """Minimal stdlib RFC 6455 WebSocket client for Chrome DevTools Protocol."""

    def __init__(self, url: str, timeout: float = 10.0) -> None:
        p = urllib.parse.urlparse(url)
        self.sock = socket.create_connection((p.hostname, p.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {p.path} HTTP/1.1\r\n"
            f"Host: {p.hostname}:{p.port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)

    def send(self, text: str) -> None:
        data = text.encode("utf-8")
        mask = os.urandom(4)
        hdr = bytearray([0x81])
        n = len(data)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr.extend(struct.pack("!H", n))
        else:
            hdr.append(0x80 | 127)
            hdr.extend(struct.pack("!Q", n))
        hdr.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(hdr) + masked)

    def _recv_exact(self, n: int) -> bytes:
        out = bytearray()
        while len(out) < n:
            chunk = self.sock.recv(n - len(out))
            if not chunk:
                raise EOFError("WebSocket closed")
            out.extend(chunk)
        return bytes(out)

    def recv(self) -> str:
        while True:
            b1, b2 = self._recv_exact(2)
            opcode = b1 & 0x0F
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            if b2 & 0x80:
                mask = self._recv_exact(4)
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(self._recv_exact(length)))
            else:
                payload = self._recv_exact(length)
            if opcode == 0x8:
                raise EOFError("WebSocket close")
            if opcode == 0x9:
                continue
            return payload.decode("utf-8")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def cdp_client(ws):
    seq = [0]

    def command(method, params=None):
        seq[0] += 1
        ident = seq[0]
        ws.send(json.dumps({"id": ident, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == ident:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def evaluate(expr):
        res = command("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        if res.get("exceptionDetails"):
            raise RuntimeError(res["exceptionDetails"])
        return res.get("result", {}).get("value")

    return command, evaluate


def _open_page(chrome: str, port: int, profile: str, route: str):
    debug_port = free_port()
    proc = subprocess.Popen(
        [
            chrome,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            f"--remote-debugging-port={debug_port}",
            "--remote-allow-origins=*",
            f"--user-data-dir={profile}",
            f"http://127.0.0.1:{port}{route}",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    target = None
    for _ in range(60):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{debug_port}/json", timeout=1) as r:
                pages = json.load(r)
            target = next((p for p in pages if p.get("type") == "page"), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.2)
    assert target, "No Chromium page target"
    ws = _StdlibWS(target["webSocketDebuggerUrl"], timeout=10)
    cmd, evaluate = cdp_client(ws)
    ready = False
    for _ in range(100):
        if evaluate("!!document.querySelector('.jos-dl-btn')"):
            ready = True
            break
        time.sleep(0.1)
    assert ready, "Widget did not render .jos-dl-btn in time"
    return proc, ws, cmd, evaluate


def main() -> int:
    chrome = (
        os.environ.get("CHROME_BIN")
        or shutil.which("google-chrome")
        or shutil.which("chromium")
        or shutil.which("chromium-browser")
    )
    if not chrome:
        raise RuntimeError("Chromium/Chrome not found")

    # 1) Verify repository's live default catalog remains unapproved (approved_version: null)
    live_catalog = json.loads((ROOT / "downloads" / "catalog.json").read_text(encoding="utf-8"))
    assert live_catalog["products"]["jos-daw"]["channels"]["beta"]["approved_version"] is None
    assert live_catalog["products"]["jos-daw"]["channels"]["stable"]["approved_version"] is None

    # 2) Stage temporary copies to test approved Linux, Windows, macOS (Universal + Arm64 + Intel), and safety blocks
    with tempfile.TemporaryDirectory(prefix="jos-dl-site-") as site_tmp, tempfile.TemporaryDirectory(
        prefix="jos-dl-prof-"
    ) as profile:
        site_dir = Path(site_tmp) / "site"
        shutil.copytree(ROOT, site_dir, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        approved_catalog = {
            "schema": "jos-downloads-catalog/1",
            "base_url": "https://downloads.jibidyos.com",
            "updated_at": "2026-12-10T03:00:00Z",
            "products": {
                "jos-daw": {
                    "name": "JOS DAW",
                    "summary": "Music production",
                    "default_channel": "beta",
                    "channels": {
                        "beta": {
                            "approved_version": "0.1.0-beta.2",
                            "manifest_url": "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.2/manifest.json",
                            "signature_url": "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.2/manifest.json.sig",
                            "sha256sums_url": "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.2/SHA256SUMS.txt",
                            "installers": {
                                "windows_x86_64_smart": {
                                    "filename": "jos-daw-0.1.0-beta.2-smart-setup-win64.exe",
                                    "url": "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.2/jos-daw-0.1.0-beta.2-smart-setup-win64.exe",
                                    "size": 44000000,
                                    "sha256": "a" * 64,
                                },
                                "windows_x86_64_offline": {
                                    "filename": "jos-daw-0.1.0-beta.2-wizard-setup-win64.exe",
                                    "url": "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.2/jos-daw-0.1.0-beta.2-wizard-setup-win64.exe",
                                    "size": 76000000,
                                    "sha256": "b" * 64,
                                },
                                "linux_x86_64_offline": {
                                    "filename": "jos-daw-0.1.0-beta.2-linux-x86_64.run",
                                    "url": "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.2/jos-daw-0.1.0-beta.2-linux-x86_64.run",
                                    "size": 13000000,
                                    "sha256": "c" * 64,
                                },
                                "linux_x86_64_smart": {
                                    "filename": "jos-daw-0.1.0-beta.2-setup-linux-x86_64.sh",
                                    "url": "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.2/jos-daw-0.1.0-beta.2-setup-linux-x86_64.sh",
                                    "size": 42000,
                                    "sha256": "d" * 64,
                                },
                                "macos_universal_offline": {
                                    "filename": "jos-daw-0.1.0-beta.2-macos-universal.dmg",
                                    "url": "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.2/jos-daw-0.1.0-beta.2-macos-universal.dmg",
                                    "size": 82000000,
                                    "sha256": "e" * 64,
                                    "min_os_version": "macOS 12.0+",
                                    "signing_status": "Developer ID Signed & Notarized",
                                },
                                "macos_arm64_offline": {
                                    "filename": "jos-daw-0.1.0-beta.2-macos-arm64.dmg",
                                    "url": "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.2/jos-daw-0.1.0-beta.2-macos-arm64.dmg",
                                    "size": 52000000,
                                    "sha256": "f" * 64,
                                    "min_os_version": "macOS 12.0+",
                                    "signing_status": "Developer ID Signed & Notarized",
                                },
                                "macos_x86_64_offline": {
                                    "filename": "jos-daw-0.1.0-beta.2-macos-x86_64.dmg",
                                    "url": "https://github.com/JibidyOperatingSystem/jibidy-os/actions/runs/999/artifacts/123",
                                    "size": 54000000,
                                    "sha256": "0" * 64,
                                    "min_os_version": "macOS 12.0+",
                                    "signing_status": "Developer ID Signed & Notarized",
                                },
                                "macos_offline": {
                                    "filename": "jos-daw-0.1.0-beta.2-macos-adhoc.dmg",
                                    "url": "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.2/jos-daw-0.1.0-beta.2-macos-adhoc.dmg",
                                    "size": 50000000,
                                    "sha256": "1" * 64,
                                    "signing_status": "ad-hoc",
                                },
                            },
                            "previous_approved_versions": [
                                {
                                    "version": "0.1.0-beta.1",
                                    "manifest_url": "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.1/manifest.json",
                                }
                            ],
                        }
                    },
                }
            },
        }
        (site_dir / "downloads" / "catalog.json").write_text(json.dumps(approved_catalog), encoding="utf-8")

        server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(site_dir)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        proc, ws, _cmd, evaluate = _open_page(chrome, server.server_port, profile, "/products/daw/")
        try:
            href_initial = evaluate("document.querySelector('.jos-dl-btn').getAttribute('href')")
            assert href_initial.startswith("https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.2/"), href_initial

            # Switch to Windows and verify Smart vs Offline toggle + SHA-256
            evaluate("document.querySelector('[data-plat=\"windows_x86_64\"]').click()")
            href_win_smart = evaluate("document.querySelector('.jos-dl-btn').getAttribute('href')")
            assert href_win_smart.endswith("smart-setup-win64.exe"), href_win_smart

            evaluate("document.querySelector('[data-mode=\"offline\"]').click()")
            href_win_off = evaluate("document.querySelector('.jos-dl-btn').getAttribute('href')")
            assert href_win_off.endswith("wizard-setup-win64.exe"), href_win_off

            hash_txt = evaluate("document.querySelector('.jos-dl-hash').textContent")
            assert "b" * 64 in hash_txt, hash_txt
            details_txt = evaluate("document.querySelector('.jos-dl-details').textContent")
            assert "Windows 10 / 11" in details_txt and "Install:" in details_txt, details_txt
            meta_txt = evaluate("document.querySelector('.jos-dl-meta').textContent")
            assert "Detected arch:" in meta_txt, meta_txt

            # Switch to macOS: Universal 2 and Apple Silicon succeed; expiring CI URL for x86_64 fails closed!
            evaluate("document.querySelector('[data-plat=\"macos\"]').click()")
            href_mac_uni = evaluate("document.querySelector('.jos-dl-btn').getAttribute('href')")
            assert href_mac_uni.endswith("macos-universal.dmg"), href_mac_uni

            evaluate("document.querySelector('[data-mac-arch=\"arm64\"]').click()")
            href_mac_arm = evaluate("document.querySelector('.jos-dl-btn').getAttribute('href')")
            assert href_mac_arm.endswith("macos-arm64.dmg"), href_mac_arm

            evaluate("document.querySelector('[data-mac-arch=\"x86_64\"]').click()")
            blocked_classes = evaluate("document.querySelector('.jos-dl-btn').className")
            assert "is-disabled" in blocked_classes, f"Expiring CI URL was not blocked: {blocked_classes}"

            # Check helper guard directly for non-HTTPS, relative URLs, and SAS/CloudFront tokens
            assert evaluate("window.__JOS_DOWNLOADS_TEST__.isSafePublicDownloadUrl('http://evil.example/a.exe')") is False
            assert evaluate("window.__JOS_DOWNLOADS_TEST__.isSafePublicDownloadUrl('/relative/path.exe')") is False
            assert evaluate("window.__JOS_DOWNLOADS_TEST__.isSafePublicDownloadUrl('//evil.example/a.exe')") is False
            assert evaluate("window.__JOS_DOWNLOADS_TEST__.isSafePublicDownloadUrl('https://cdn.example/a.exe?X-Amz-Signature=abc')") is False
            assert evaluate("window.__JOS_DOWNLOADS_TEST__.isSafePublicDownloadUrl('https://cdn.example/a.exe?Policy=abc&Signature=xyz')") is False
            assert evaluate("window.__JOS_DOWNLOADS_TEST__.isSafePublicDownloadUrl('https://downloads.jibidyos.com/jos-daw/beta/0.1.0/app.run')") is True
            assert evaluate("window.__JOS_DOWNLOADS_TEST__.isNotarizedMacAsset({signing_status: 'ad-hoc'})") is False
            assert evaluate("window.__JOS_DOWNLOADS_TEST__.isNotarizedMacAsset({signing_status: 'Developer ID Signed & Notarized'})") is True

            print(
                "jibidyos.com downloads smoke test PASSED:",
                href_initial,
                href_win_smart,
                href_win_off,
                href_mac_uni,
                href_mac_arm,
            )
        finally:
            if ws:
                ws.close()
            proc.terminate()
            proc.wait(timeout=5)
            server.shutdown()
            server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
