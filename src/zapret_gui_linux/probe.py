"""Reachability checks for strategy testing (Linux port of utils/test zapret.ps1).

Each target is fetched with an HTTP/1.1 HEAD over TLS 1.2 and over TLS 1.3,
with certificate verification, like the Windows script's curl checks.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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


def rank(results: list[dict]) -> list[dict]:
    """Best first: most successful checks, then lowest average latency."""
    usable = [r for r in results if not r.get("error") and r.get("ok", 0) > 0]
    return sorted(usable, key=lambda r: (-r["ok"], r["ms"]))
