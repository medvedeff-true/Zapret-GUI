"""AI DNS for Linux: gather relay candidates and pick working ones (no root needed).

Relay probing and the source downloads are shared with the Windows edition
(``zapret_gui.ai_dns`` / ``zapret_gui.ai_dns_sources``).  Only the root helper
writes the resulting mappings into /etc/hosts.
"""
from __future__ import annotations

import logging

from zapret_gui.ai_dns import GROUPS, MAX_BUNDLE_BYTES, select_relays

log = logging.getLogger(__name__)

UPSTREAM_URLS = (
    "https://raw.githubusercontent.com/ImMALWARE/dns.malw.link/master/hosts",
    "https://cdn.jsdelivr.net/gh/ImMALWARE/dns.malw.link@master/hosts",
)


def fetch_upstream() -> str:
    import httpx

    for url in UPSTREAM_URLS:
        try:
            with httpx.Client(timeout=10, follow_redirects=False) as client:
                response = client.get(url, headers={"User-Agent": "ZapretGUI-AiDNS"})
                response.raise_for_status()
                if len(response.content) <= MAX_BUNDLE_BYTES:
                    return response.content.decode("utf-8-sig", errors="replace")
        except Exception as exc:  # network errors are expected; try the next mirror
            log.warning("AI DNS upstream %s unavailable: %s", url, exc)
    return ""


def _download_hosts(groups):
    from zapret_gui.ai_dns_sources import download_hosts
    return download_hosts(groups)


def _download_doh(groups):
    from zapret_gui.ai_dns_sources import download_doh
    return download_doh(groups)


def gather_profiles(current_block: str, seed_text: str, *, upstream=fetch_upstream,
                    hosts=_download_hosts, doh=_download_doh) -> list[tuple[str, str]]:
    """Ordered candidates: what works now, fresh exact DoH, upstream, GeoHide, bundled seed."""
    groups = set(GROUPS)

    def safe(fn, *args):
        try:
            return fn(*args)
        except Exception as exc:
            log.warning("AI DNS source failed: %s", exc)
            return None

    profiles: list[tuple[str, str]] = [("current-managed", current_block)]
    profiles += safe(doh, groups) or []
    profiles.append(("upstream", safe(upstream) or ""))
    profiles += safe(hosts, groups) or []
    profiles.append(("bundled-seed", seed_text))
    return [(label, text) for label, text in profiles if text and text.strip()]


def resolve(current_block: str, seed_text: str, **sources) -> tuple[str, dict]:
    return select_relays(gather_profiles(current_block, seed_text, **sources))
