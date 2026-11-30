"""Reachability checks for strategy testing (Linux port of utils/test zapret.ps1).

Each target is fetched with an HTTP/1.1 HEAD over TLS 1.2 and over TLS 1.3,
with certificate verification, like the Windows script's curl checks.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import socket
import ssl
import time
from urllib.parse import urlsplit

TLS_VERSIONS = ("TLSv1_2", "TLSv1_3")
_TARGET = re.compile(r'^\s*\w+\s*=\s*"(https://[^"\s]+)"\s*$')
MAX_TARGETS = 64


def load_targets(path: Path) -> list[str]:
    urls: list[str] = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        match = _TARGET.match(line)
        if match and match.group(1) not in urls:
            urls.append(match.group(1))
    return urls[:MAX_TARGETS]


def probe_url(url: str, version: str, timeout: float = 5.0) -> tuple[bool, float]:
    parts = urlsplit(url)
    host, port = parts.hostname or "", parts.port or 443
    context = ssl.create_default_context()
    tls = getattr(ssl.TLSVersion, version)
    context.minimum_version = context.maximum_version = tls
    start = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout) as raw:
            with context.wrap_socket(raw, server_hostname=host) as conn:
                conn.settimeout(timeout)
                conn.sendall(f"HEAD {parts.path or '/'} HTTP/1.1\r\nHost: {host}\r\n"
                             "User-Agent: ZapretGUI-test\r\nConnection: close\r\n\r\n".encode())
                ok = conn.recv(16).startswith(b"HTTP/")
    except (OSError, ssl.SSLError, ValueError):
        return False, 0.0
    return ok, (time.monotonic() - start) * 1000


def probe_targets(urls: list[str], *, probe=probe_url, timeout: float = 5.0, workers: int = 12) -> dict:
    jobs = [(url, version) for url in urls for version in TLS_VERSIONS]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        outcomes = list(pool.map(lambda job: probe(job[0], job[1], timeout), jobs))
    times = [ms for ok, ms in outcomes if ok]
    failed = sorted({url for (url, _), (ok, _) in zip(jobs, outcomes) if not ok})
    return {"ok": len(times), "total": len(jobs), "ms": round(sum(times) / len(times)) if times else 0,
            "failed": failed}


# --- DPI "TCP 16-20 KB freeze" check (suite from hyperion-cs/dpi-checkers) ---------
DPI_PAYLOAD = 65536
MAX_DPI_HOSTS = 64
_HOSTNAME = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}$")


def load_dpi_suite(text: str) -> list[dict]:
    try:
        data = json.loads(text)
    except ValueError:
        return []
    suite: list[dict] = []
    for entry in data if isinstance(data, list) else []:
        host = str(entry.get("host", "")).strip().lower() if isinstance(entry, dict) else ""
        if not _HOSTNAME.match(host):
            continue
        suite.append({"id": str(entry.get("id") or host)[:64], "provider": str(entry.get("provider") or "")[:64],
                      "host": host})
        if len(suite) == MAX_DPI_HOSTS:
            break
    return suite


DPI_SUITE_URL = "https://hyperion-cs.github.io/dpi-checkers/ru/tcp-16-20/suite.v2.json"


def fetch_dpi_suite(url: str = DPI_SUITE_URL, timeout: float = 8.0) -> list[dict]:
    """Current public suite, or [] (the helper then falls back to its bundled copy)."""
    import urllib.request

    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return load_dpi_suite(response.read(256 * 1024).decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        return []


def classify_dpi(*, connected: bool, sent: int, response: bool) -> str:
    """'blocked' = data started flowing, then the connection froze without any reply."""
    if response:
        return "ok"
    if connected and sent > 0:
        return "blocked"
    return "fail"


def dpi_probe(host: str, timeout: float = 5.0) -> str:
    context = ssl.create_default_context()
    connected, sent, response = False, 0, False
    payload = os.urandom(DPI_PAYLOAD)
    try:
        with socket.create_connection((host, 443), timeout=timeout) as raw:
            with context.wrap_socket(raw, server_hostname=host) as conn:
                connected = True
                conn.settimeout(timeout)
                conn.sendall((f"POST / HTTP/1.1\r\nHost: {host}\r\nUser-Agent: ZapretGUI-test\r\n"
                              f"Range: bytes=0-{DPI_PAYLOAD - 1}\r\nContent-Type: application/octet-stream\r\n"
                              f"Content-Length: {DPI_PAYLOAD}\r\nConnection: close\r\n\r\n").encode())
                try:
                    for offset in range(0, DPI_PAYLOAD, 4096):
                        sent += conn.send(payload[offset:offset + 4096])
                except (BrokenPipeError, ConnectionResetError):
                    pass  # servers may answer (e.g. 405) and close before reading the body
                response = conn.recv(16).startswith(b"HTTP/")
    except (OSError, ssl.SSLError, ValueError):
        pass
    return classify_dpi(connected=connected, sent=sent, response=response)


def probe_dpi(suite: list[dict], *, probe=dpi_probe, timeout: float = 5.0, workers: int = 24) -> dict:
    with ThreadPoolExecutor(max_workers=workers) as pool:
        verdicts = list(pool.map(lambda entry: probe(entry["host"], timeout), suite))
    blocked = sorted({e["provider"] or e["id"] for e, v in zip(suite, verdicts) if v == "blocked"})
    return {"dpi_ok": verdicts.count("ok"), "dpi_total": len(suite), "dpi_blocked": blocked}


def rank(results: list[dict]) -> list[dict]:
    """Best first: most successful checks (standard + DPI), then lowest average latency."""
    usable = [r for r in results if not r.get("error") and r.get("ok", 0) > 0]
    return sorted(usable, key=lambda r: (-(r["ok"] + r.get("dpi_ok", 0)), r["ms"]))
