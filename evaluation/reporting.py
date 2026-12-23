"""Aggregate only completed scenario records, including failures."""

from collections import Counter
from math import ceil
from statistics import mean


def summarize(rows):
    if not rows:
        return {}
    duration = sorted(r["ms"] for r in rows)
    calls = [sum(len(t["tools"]) for t in r["turns"]) for r in rows]
    usage = [u for r in rows for u in r["usage"] if not u.get("fixture")]
    known = [u for u in usage if u.get("input") is not None and u.get("output") is not None]
    inbound, outbound = (sum(u[k] for u in known) for k in ("input", "output"))
    return dict(
        attempted=len(rows),
        **(dict(verified_outcomes=dict(Counter(r.get("verified_outcome", r["result"]) for r in rows)))
           if any(r.get("recovery_attempted") for r in rows) else {}),
        outcomes=dict(Counter(r["result"] for r in rows)),
        violation_cases=sum(bool(r["violations"]) for r in rows),
        violations=dict(Counter(v for r in rows for v in r["violations"])),
        mean_tools=round(mean(calls), 3),
        mean_ms=round(mean(duration), 1),
        p95_ms=duration[ceil(0.95 * len(duration)) - 1],
        model_cases=sum(any(not u.get("fixture") for u in r["usage"]) for r in rows),
        attempts=len(usage),
        unknown_usage=len(usage) - len(known),
        input_tokens=inbound,
        output_tokens=outbound,
        known_usd=round((inbound * 0.17 + outbound * 0.36) / 1e6, 9),
    )
