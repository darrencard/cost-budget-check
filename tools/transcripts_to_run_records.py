#!/usr/bin/env python3
"""Claude Code session transcripts to run records, one task per merged pull request.

Claude Code keeps each session as JSON Lines under ~/.claude/projects/<project>/<session>.jsonl, with
its subagents under <session>/subagents/*.jsonl. Each assistant message carries a model and a usage
block. This tool turns that usage into the run records `check.py --run-records` already reads, so the
skill's contract does not change.

Attribution: a session's usage counts toward the next pull request that session opens (the result of
a `gh pr create` call naming a pull request in --repo). Usage after a session's last pull request, and
usage before a pull request that did not merge, counts toward none and is reported as unattributed.
Subagent usage counts by its timestamp, inside its parent session. Each merged pull request becomes one
file, <out>/<merged date>/pr-<number>.json, holding one record per model; the date in the path is the
merge date, so check.py's window is the merge window. A merged pull request no session opened is
listed as a gap, never estimated.

It also writes a tasks CSV (feature,tasks,start,end,source) with the count of merged pull requests
that have usage, per window given, so tokens per task is per merged pull request.

Standard library only. Reads local files; no network calls.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import datetime
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


@dataclass
class Message:
    when: datetime.datetime
    model: str
    usage: dict[str, int]
    cache_1h: int
    cache_5m: int
    key: str = ""  # message id, for counting each message once across sessions


@dataclass
class Session:
    path: Path
    messages: list[Message] = field(default_factory=list)
    opened: list[tuple[datetime.datetime, int]] = field(default_factory=list)  # (when, pull request number)
    split_fixed: set[str] = field(default_factory=set)  # message ids whose cache-write split was corrected


def when_of(text: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))


def split_cache_writes(total: int, cache: dict) -> tuple[int, int]:
    """(one-hour, five-minute) cache-write tokens that add up to `total`.

    The billed total, cache_creation_input_tokens, is authoritative. Some
    transcript lines carry a split that disagrees with it (seen on 2026-09-30
    and 2026-10-03: every count 0 but a one-hour split of 14,853 or 504),
    and the check rejects a record whose split does not add up. The
    five-minute part is kept up to the total and the rest counts as one-hour,
    the dearer rate, so a correction never lowers the cost. With no split at
    all, the whole total is one-hour, as before.
    """
    w5 = min(max(int(cache.get("ephemeral_5m_input_tokens") or 0), 0), total)
    return total - w5, w5


def read_file(path: Path, session: Session, pr_url: re.Pattern[str]) -> None:
    """Add one transcript file's assistant usage, deduplicated by message id, and the pull requests it opened."""
    by_id: dict[str, Message] = {}
    creates: dict[str, datetime.datetime] = {}
    with path.open(encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                print(f"warning: {path.name} line {n} is not JSON, skipped", file=sys.stderr)
                continue
            msg = d.get("message") if isinstance(d, dict) else None
            if not isinstance(msg, dict) or not d.get("timestamp"):
                continue
            stamp = when_of(d["timestamp"])
            usage, model = msg.get("usage"), msg.get("model")
            if d.get("type") == "assistant" and isinstance(usage, dict) and model and not str(model).startswith("<"):
                cache = usage.get("cache_creation") or {}
                totals = {k: int(usage.get(k) or 0) for k in TOKEN_KEYS}
                cache_1h, cache_5m = split_cache_writes(totals["cache_creation_input_tokens"], cache)
                key = msg.get("id") or d.get("uuid") or f"{path}:{n}"
                if (cache_1h, cache_5m) != (int(cache.get("ephemeral_1h_input_tokens") or 0), int(cache.get("ephemeral_5m_input_tokens") or 0)):
                    session.split_fixed.add(key)
                # A streamed message is written once per content block with the same id; keep the last copy.
                by_id[key] = Message(stamp, str(model), totals, cache_1h, cache_5m, key)
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use" and "gh pr create" in str((block.get("input") or {}).get("command", "")):
                    creates[block.get("id", "")] = stamp
                elif block.get("type") == "tool_result" and block.get("tool_use_id") in creates:
                    for number in pr_url.findall(json.dumps(block.get("content"))):
                        session.opened.append((stamp, int(number)))
    session.messages += by_id.values()


def created(path: Path) -> tuple[float, str]:
    st = path.stat()
    return (getattr(st, "st_birthtime", st.st_mtime), str(path))


def read_sessions(files: list[Path], repo: str) -> list[Session]:
    """Sessions in creation order. A forked or handed-off session's transcript repeats its parent's
    history with the same message ids, so each message counts once, in the earliest-created file that
    has it. Without this, one long session forked twice counted its history three times (seen
    2026-11-30: 9,143 message ids in two to four files)."""
    pr_url = re.compile(r"github\.com/" + re.escape(repo) + r"/pull/(\d+)")
    out = []
    counted: set[str] = set()
    for path in sorted(files, key=created):
        s = Session(path)
        read_file(path, s, pr_url)
        for sub in sorted((path.parent / path.stem / "subagents").glob("*.jsonl")):
            read_file(sub, s, pr_url)
        s.messages = [m for m in s.messages if not m.key or m.key not in counted]
        counted.update(m.key for m in s.messages if m.key)
        s.messages.sort(key=lambda m: m.when)
        # Keep the first time each pull request was opened in this session.
        first: dict[int, datetime.datetime] = {}
        for stamp, number in sorted(s.opened):
            first.setdefault(number, stamp)
        s.opened = sorted((t, n) for n, t in first.items())
        out.append(s)
    return out


def attribute(sessions: list[Session], merged: dict[int, datetime.date]) -> tuple[dict[int, dict[str, dict]], dict[str, int]]:
    """({pr: {model: totals}}, unattributed token counts by reason)."""
    per_pr: dict[int, dict[str, dict]] = defaultdict(dict)
    loose = {"after the last pull request": 0, "before a pull request that did not merge": 0, "in sessions that opened none": 0}
    for s in sessions:
        bounds = [t for t, _ in s.opened]
        for m in s.messages:
            total = sum(m.usage.values())
            i = bisect.bisect_left(bounds, m.when)
            if not bounds:
                loose["in sessions that opened none"] += total
                continue
            if i == len(bounds):
                loose["after the last pull request"] += total
                continue
            pr = s.opened[i][1]
            if pr not in merged:
                loose["before a pull request that did not merge"] += total
                continue
            rec = per_pr[pr].setdefault(m.model, {k: 0 for k in TOKEN_KEYS} | {"num_turns": 0, "cache_1h": 0, "cache_5m": 0, "sessions": set()})
            for k in TOKEN_KEYS:
                rec[k] += m.usage[k]
            rec["num_turns"] += 1
            rec["cache_1h"] += m.cache_1h
            rec["cache_5m"] += m.cache_5m
            rec["sessions"].add(s.path.stem)
    return per_pr, loose


def window(text: str) -> tuple[datetime.date, datetime.date]:
    a, _, b = text.partition("..")
    start, end = datetime.date.fromisoformat(a), datetime.date.fromisoformat(b)
    if end < start:
        raise argparse.ArgumentTypeError(f"window {text} ends before it starts")
    return start, end


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--transcripts", nargs="+", required=True, help="session .jsonl files (top level; subagents are found beside each)")
    ap.add_argument("--repo", required=True, help="owner/name of the repository whose pull requests are tasks")
    ap.add_argument("--prs", required=True, help="JSON from `gh pr list --state merged --json number,mergedAt`")
    ap.add_argument("--feature", required=True, help="feature name for the tasks CSV")
    ap.add_argument("--out", required=True, help="directory for the run records")
    ap.add_argument("--tasks-csv", required=True, help="tasks CSV to write")
    ap.add_argument("--window", type=window, action="append", default=[], help="START..END by merge date, UTC (repeat); records are written only for pull requests merged inside a window")
    ap.add_argument("--summary", help="optional JSON file for the per-pull-request totals and gaps")
    args = ap.parse_args(argv)

    merged = {int(p["number"]): when_of(p["mergedAt"]).date() for p in json.loads(Path(args.prs).read_text(encoding="utf-8")) if p.get("mergedAt")}
    sessions = read_sessions([Path(f) for f in args.transcripts], args.repo)
    per_pr, loose = attribute(sessions, merged)

    out = Path(args.out)
    for pr, models in sorted(per_pr.items()):
        # With windows given, write records only for pull requests merged inside one, so an old model
        # with no row in the price table can't stop the check on a week it isn't part of.
        if args.window and not any(start <= merged[pr] <= end for start, end in args.window):
            continue
        folder = out / merged[pr].isoformat()
        folder.mkdir(parents=True, exist_ok=True)
        body = {}
        for model, t in sorted(models.items()):
            ttl = "1h" if t["cache_5m"] == 0 else ("5m" if t["cache_1h"] == 0 else "mixed")
            body[model] = {
                "model": model,
                "usage": {k: t[k] for k in TOKEN_KEYS} | {"cache_creation": {"ephemeral_1h_input_tokens": t["cache_1h"], "ephemeral_5m_input_tokens": t["cache_5m"]}, "num_turns": t["num_turns"]},
                "pull_request": f"{args.repo}#{pr}",
                "merged": merged[pr].isoformat(),
                "cache_write_ttl": ttl,
                "sessions": sorted(t["sessions"]),
            }
        (folder / f"pr-{pr}.json").write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")

    rows = []
    gaps = {}
    windows: dict[str, dict] = {}
    for start, end in args.window:
        inside = [n for n, d in merged.items() if start <= d <= end]
        counted = sorted(n for n in inside if n in per_pr)
        gaps[f"{start}..{end}"] = sorted(n for n in inside if n not in per_pr)
        totals = {k: sum(t[k] for n in counted for t in per_pr[n].values()) for k in TOKEN_KEYS + ("cache_1h", "cache_5m")}
        every = sum(totals[k] for k in TOKEN_KEYS)
        windows[f"{start}..{end}"] = {
            "merged_pull_requests": len(inside),
            "with_usage": len(counted),
            "tokens": totals | {"all": every},
            "tokens_per_merged_pull_request": round(every / len(counted)) if counted else None,
        }
        rows.append(
            {
                "feature": args.feature,
                "tasks": len(counted),
                "start": start.isoformat(),
                "end": end.isoformat(),
                "source": f"merged pull requests in {args.repo} by merge date (UTC) with a Claude Code session that opened them; gh pr list --state merged",
            }
        )
    with Path(args.tasks_csv).open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["feature", "tasks", "start", "end", "source"])
        w.writeheader()
        w.writerows(rows)

    mixed = sorted(pr for pr, models in per_pr.items() if any(t["cache_5m"] for t in models.values()))
    summary = {
        "sessions_read": len(sessions),
        "sessions_with_pull_requests": sum(1 for s in sessions if s.opened),
        "pull_requests_with_usage": len(per_pr),
        "windows": windows,
        "no_session_found": gaps,
        "unattributed_tokens": loose,
        "pull_requests_with_five_minute_cache_writes": mixed,
        "messages_with_cache_split_corrected": sum(len(s.split_fixed) for s in sessions),
        "models": sorted({m for models in per_pr.values() for m in models}),
    }
    if args.summary:
        Path(args.summary).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
