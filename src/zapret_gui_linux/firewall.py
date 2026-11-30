"""nftables ruleset that sends the first packets of matching flows to nfqws."""
from __future__ import annotations

TABLE = "zapretgui"


def parse_ports(spec: str) -> list[tuple[int, int]]:
    """Parse ``"80,443,1024-65535"`` into merged, sorted inclusive ranges.

    nft rejects overlapping intervals in an anonymous set, and strategies
    routinely combine fixed ports with the Game Filter range.
    """
    ranges: list[tuple[int, int]] = []
    for part in (p.strip() for p in spec.split(",")):
        if not part:
            continue
        lo_text, _, hi_text = part.partition("-")
        if not lo_text.isdigit() or (hi_text and not hi_text.isdigit()):
            raise ValueError(f"invalid port: {part!r}")
        lo, hi = int(lo_text), int(hi_text or lo_text)
        if not 1 <= lo <= hi <= 65535:
            raise ValueError(f"invalid port: {part!r}")
        ranges.append((lo, hi))
    merged: list[tuple[int, int]] = []
    for lo, hi in sorted(ranges):
        if merged and lo <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


def _set(ranges: list[tuple[int, int]]) -> str:
    return "{ " + ", ".join(str(lo) if lo == hi else f"{lo}-{hi}" for lo, hi in ranges) + " }"


def build_ruleset(wf_tcp: str, wf_udp: str, *, qnum: int = 200, fwmark: int = 0x40000000) -> str:
    tcp, udp = parse_ports(wf_tcp), parse_ports(wf_udp)
    queue = f"queue num {qnum} bypass"
    post = [
        "type filter hook postrouting priority mangle + 1; policy accept;",
        f"meta mark & {fwmark:#x} == {fwmark:#x} return",
        'oifname "lo" return',
    ]
    if tcp:
        post.append(f"tcp dport {_set(tcp)} ct original packets 1-6 {queue}")
    if udp:
        post.append(f"udp dport {_set(udp)} ct original packets 1-6 {queue}")
    pre = ["type filter hook prerouting priority filter; policy accept;", 'iifname "lo" return']
    if tcp:
        pre.append(f"tcp sport {_set(tcp)} ct reply packets 1-3 {queue}")
    lines = [f"table inet {TABLE} {{", "\tchain post {"]
    lines += ["\t\t" + rule for rule in post]
    lines += ["\t}", "\tchain pre {"]
    lines += ["\t\t" + rule for rule in pre]
    lines += ["\t}", "}"]
    return "\n".join(lines) + "\n"


def delete_command() -> list[str]:
    return ["nft", "delete", "table", "inet", TABLE]
