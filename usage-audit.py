#!/usr/bin/env python3
"""
Claude Code usage audit — reads local transcripts and reports token spend.

Pure Python, no API calls. Walks ~/.claude/projects/<project>/<session>.jsonl
and aggregates token usage from assistant messages.

Usage:
  usage-audit.py                       # per-project summary, all time
  usage-audit.py --since 2026-05-01    # only messages on/after this date
  usage-audit.py --since 1d            # last 24h (also: 7d, 30d, 12h)
  usage-audit.py --by-day              # daily timeline across all projects
  usage-audit.py --project thedoc      # drill into one project's sessions
  usage-audit.py --top-sessions 20     # top sessions globally
  usage-audit.py --csv > audit.csv     # raw per-message dump for spreadsheets
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

PROJECTS_DIR = Path.home() / ".claude" / "projects"

# Public list pricing (USD per 1M tokens). Approximate — actual billing
# may differ on plans/credits. Cache-write defaults to 1.25x input, cache-read
# to 0.10x input when a model isn't in the table.
# Keys are matched as substrings against the message's `model` field.
PRICING = {
    "opus-4":   {"in": 15.00, "out": 75.00, "cw": 18.75, "cr": 1.50},
    "sonnet-4": {"in":  3.00, "out": 15.00, "cw":  3.75, "cr": 0.30},
    "haiku-4":  {"in":  1.00, "out":  5.00, "cw":  1.25, "cr": 0.10},
    "opus-3":   {"in": 15.00, "out": 75.00, "cw": 18.75, "cr": 1.50},
    "sonnet-3": {"in":  3.00, "out": 15.00, "cw":  3.75, "cr": 0.30},
    "haiku-3":  {"in":  0.80, "out":  4.00, "cw":  1.00, "cr": 0.08},
}


def price_for(model: str) -> dict:
    if not model:
        return PRICING["sonnet-4"]
    m = model.lower()
    for key, p in PRICING.items():
        if key in m:
            return p
    # unknown model — assume sonnet-tier
    return PRICING["sonnet-4"]


@dataclass
class Bucket:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_create: int = 0
    cache_read: int = 0
    cost_usd: float = 0.0
    messages: int = 0
    sessions: set = field(default_factory=set)
    by_model: dict = field(default_factory=lambda: defaultdict(int))  # model -> messages
    first_ts: str | None = None
    last_ts: str | None = None

    def add(self, model: str, usage: dict, ts: str, session: str):
        inp = usage.get("input_tokens", 0) or 0
        out = usage.get("output_tokens", 0) or 0
        cw = usage.get("cache_creation_input_tokens", 0) or 0
        cr = usage.get("cache_read_input_tokens", 0) or 0
        p = price_for(model)
        cost = (inp * p["in"] + out * p["out"] + cw * p["cw"] + cr * p["cr"]) / 1_000_000

        self.input_tokens += inp
        self.output_tokens += out
        self.cache_create += cw
        self.cache_read += cr
        self.cost_usd += cost
        self.messages += 1
        self.sessions.add(session)
        self.by_model[model or "unknown"] += 1
        if ts:
            if self.first_ts is None or ts < self.first_ts:
                self.first_ts = ts
            if self.last_ts is None or ts > self.last_ts:
                self.last_ts = ts


def project_label(folder_name: str) -> str:
    # ~/.claude/projects/-home-wslaccount-GitHub-thedoc -> /home/wslaccount/GitHub/thedoc
    s = folder_name
    if s.startswith("-"):
        s = s[1:]
    return "/" + s.replace("-", "/")


def resolve_tz(tz_name: str | None):
    """Return a tzinfo for the given name. None => system local."""
    if not tz_name:
        return None
    s = tz_name.strip()
    # UTC offset like -7, -7:00, -0700, +05:30
    m = re.fullmatch(r"([+-])(\d{1,2}):?(\d{2})?", s)
    if m:
        sign = 1 if m.group(1) == "+" else -1
        hours = int(m.group(2))
        mins = int(m.group(3)) if m.group(3) else 0
        return timezone(timedelta(minutes=sign * (hours * 60 + mins)))
    # IANA name (America/Denver, UTC, etc.)
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(s)
    except Exception as e:
        print(f"error: cannot resolve --tz {tz_name!r}: {e}\n"
              f"hint: use an IANA name like 'America/Denver' or a UTC offset like '-7' or '-07:00'",
              file=sys.stderr)
        sys.exit(2)


def parse_when(value: str | None, tz=None) -> datetime | None:
    """Parse --since / --until value into a UTC-aware datetime. tz applies to
    'today'/'yesterday' and naive ISO inputs."""
    if not value:
        return None
    v = value.strip().lower()
    if v in ("today", "yesterday"):
        if tz is not None:
            now_in_tz = datetime.now(timezone.utc).astimezone(tz)
        else:
            now_in_tz = datetime.now().astimezone()
        midnight = now_in_tz.replace(hour=0, minute=0, second=0, microsecond=0)
        if v == "yesterday":
            midnight = midnight - timedelta(days=1)
        return midnight.astimezone(timezone.utc)
    m = re.fullmatch(r"(\d+)([dhm])", v)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        delta = {"d": timedelta(days=n), "h": timedelta(hours=n), "m": timedelta(minutes=n)}[unit]
        return datetime.now(timezone.utc) - delta
    # try ISO date / datetime — naive values get the requested tz (or system local)
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            if tz is not None:
                dt = dt.replace(tzinfo=tz)
            else:
                dt = dt.astimezone()  # treat as local
        return dt.astimezone(timezone.utc)
    except ValueError:
        print(f"error: cannot parse time value {value!r}", file=sys.stderr)
        sys.exit(2)


# back-compat alias used elsewhere
parse_since = parse_when


def fmt_ts(ts: str, tz=None, fmt: str = "%Y-%m-%d %H:%M") -> str:
    """Format a stored UTC ISO timestamp in the requested tz (or system local)."""
    if not ts:
        return ""
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        dt = dt.astimezone(tz) if tz is not None else dt.astimezone()
        return dt.strftime(fmt)
    except Exception:
        return ts[:16].replace("T", " ")


def ts_in_window(ts: str, since: datetime | None, until: datetime | None) -> bool:
    if not (since or until):
        return True
    if not ts:
        return True
    try:
        t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return True
    if since and t < since:
        return False
    if until and t >= until:
        return False
    return True


def iter_messages(since: datetime | None, project_filter: str | None,
                  until: datetime | None = None) -> Iterable[tuple[str, str, str, str, dict]]:
    """Yield (project_folder, session_id, timestamp, model, usage_dict)."""
    if not PROJECTS_DIR.exists():
        return
    for project_dir in sorted(PROJECTS_DIR.iterdir()):
        if not project_dir.is_dir():
            continue
        if project_filter and project_filter.lower() not in project_dir.name.lower():
            continue
        for jsonl in project_dir.glob("*.jsonl"):
            session_id = jsonl.stem
            try:
                with jsonl.open("r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            d = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        msg = d.get("message")
                        if not isinstance(msg, dict):
                            continue
                        usage = msg.get("usage")
                        if not isinstance(usage, dict):
                            continue
                        ts = d.get("timestamp", "")
                        if not ts_in_window(ts, since, until):
                            continue
                        model = msg.get("model", "") or ""
                        yield project_dir.name, session_id, ts, model, usage
            except OSError:
                continue


def fmt_int(n: int) -> str:
    return f"{n:>14,}"


def fmt_money(n: float) -> str:
    return f"${n:>10,.2f}"


def print_table(rows: list[tuple], headers: list[str]):
    widths = [len(h) for h in headers]
    str_rows = []
    for row in rows:
        sr = [str(c) for c in row]
        str_rows.append(sr)
        for i, c in enumerate(sr):
            widths[i] = max(widths[i], len(c))
    sep = "  "
    print(sep.join(h.ljust(widths[i]) for i, h in enumerate(headers)))
    print(sep.join("-" * w for w in widths))
    for sr in str_rows:
        print(sep.join(c.ljust(widths[i]) for i, c in enumerate(sr)))


def window_label(since: datetime | None, until: datetime | None, tz) -> str:
    """Human-readable description of the active time window for the report header."""
    tzname = ""
    if tz is not None:
        # zoneinfo objects have str() like 'America/Denver'; offset tz has 'UTC-07:00'
        tzname = f" {tz}" if not str(tz).startswith("UTC") else f" {tz}"
    if since is None and until is None:
        return f"all time (display {tz or 'system local'})"
    bits = []
    if since:
        bits.append(f"from {fmt_ts(since.isoformat(), tz)}")
    if until:
        bits.append(f"until {fmt_ts(until.isoformat(), tz)}")
    return " ".join(bits) + f" ({tz or 'system local'})"


def report_by_project(since, until, project_filter, tz):
    buckets: dict[str, Bucket] = defaultdict(Bucket)
    grand = Bucket()
    for proj, session, ts, model, usage in iter_messages(since, project_filter, until):
        buckets[proj].add(model, usage, ts, session)
        grand.add(model, usage, ts, session)

    rows = []
    for proj, b in sorted(buckets.items(), key=lambda kv: kv[1].cost_usd, reverse=True):
        top_model = max(b.by_model.items(), key=lambda kv: kv[1])[0] if b.by_model else "?"
        rows.append((
            project_label(proj),
            fmt_money(b.cost_usd),
            fmt_int(b.input_tokens),
            fmt_int(b.output_tokens),
            fmt_int(b.cache_read),
            fmt_int(b.cache_create),
            f"{b.messages:>6,}",
            f"{len(b.sessions):>4,}",
            top_model.split("/")[-1][:24],
            fmt_ts(b.last_ts or "", tz, "%Y-%m-%d"),
        ))

    print(f"# Window: {window_label(since, until, tz)}")
    print_table(rows, ["PROJECT", "COST(est)", "INPUT", "OUTPUT", "CACHE_READ", "CACHE_WRITE", "MSGS", "SESS", "TOP_MODEL", "LAST"])
    print()
    print(f"TOTAL: {fmt_money(grand.cost_usd)}  in={grand.input_tokens:,}  out={grand.output_tokens:,}  "
          f"cache_read={grand.cache_read:,}  cache_write={grand.cache_create:,}  "
          f"msgs={grand.messages:,}  sessions={len(grand.sessions):,}")
    print("Note: cost is estimated from public per-token list pricing; actual billing may differ.")


def report_by_day(since, until, project_filter, tz):
    days: dict[str, Bucket] = defaultdict(Bucket)
    for proj, session, ts, model, usage in iter_messages(since, project_filter, until):
        day = fmt_ts(ts, tz, "%Y-%m-%d") if ts else "unknown"
        days[day].add(model, usage, ts, session)

    rows = []
    for day, b in sorted(days.items()):
        rows.append((
            day,
            fmt_money(b.cost_usd),
            fmt_int(b.input_tokens),
            fmt_int(b.output_tokens),
            fmt_int(b.cache_read),
            fmt_int(b.cache_create),
            f"{b.messages:>6,}",
            f"{len(b.sessions):>4,}",
        ))
    print(f"# Window: {window_label(since, until, tz)}")
    print_table(rows, ["DATE", "COST(est)", "INPUT", "OUTPUT", "CACHE_READ", "CACHE_WRITE", "MSGS", "SESS"])


def report_top_sessions(since, until, project_filter, limit, tz):
    sessions: dict[tuple[str, str], Bucket] = defaultdict(Bucket)
    for proj, session, ts, model, usage in iter_messages(since, project_filter, until):
        sessions[(proj, session)].add(model, usage, ts, session)

    ranked = sorted(sessions.items(), key=lambda kv: kv[1].cost_usd, reverse=True)[:limit]
    rows = []
    for (proj, session), b in ranked:
        top_model = max(b.by_model.items(), key=lambda kv: kv[1])[0] if b.by_model else "?"
        rows.append((
            project_label(proj),
            session[:8],
            fmt_money(b.cost_usd),
            fmt_int(b.input_tokens),
            fmt_int(b.output_tokens),
            fmt_int(b.cache_read),
            f"{b.messages:>6,}",
            top_model.split("/")[-1][:20],
            fmt_ts(b.first_ts or "", tz),
        ))
    print(f"# Window: {window_label(since, until, tz)}")
    print_table(rows, ["PROJECT", "SESSION", "COST(est)", "INPUT", "OUTPUT", "CACHE_READ", "MSGS", "TOP_MODEL", "STARTED"])


def dump_csv(since, until, project_filter, tz):
    w = csv.writer(sys.stdout)
    w.writerow(["timestamp_utc", "timestamp_local", "project", "session", "model",
                "input_tokens", "output_tokens", "cache_read_tokens", "cache_create_tokens",
                "est_cost_usd"])
    for proj, session, ts, model, usage in iter_messages(since, project_filter, until):
        p = price_for(model)
        inp = usage.get("input_tokens", 0) or 0
        out = usage.get("output_tokens", 0) or 0
        cw = usage.get("cache_creation_input_tokens", 0) or 0
        cr = usage.get("cache_read_input_tokens", 0) or 0
        cost = (inp * p["in"] + out * p["out"] + cw * p["cw"] + cr * p["cr"]) / 1_000_000
        w.writerow([ts, fmt_ts(ts, tz, "%Y-%m-%dT%H:%M:%S%z"),
                    project_label(proj), session, model, inp, out, cr, cw, f"{cost:.6f}"])


def report_whodunit(since, until, project_filter, tz, limit: int = 30):
    """Combined per-project + per-session view answering 'who burned the tokens?'"""
    proj_buckets: dict[str, Bucket] = defaultdict(Bucket)
    sess_buckets: dict[tuple[str, str], Bucket] = defaultdict(Bucket)
    grand = Bucket()
    for proj, session, ts, model, usage in iter_messages(since, project_filter, until):
        proj_buckets[proj].add(model, usage, ts, session)
        sess_buckets[(proj, session)].add(model, usage, ts, session)
        grand.add(model, usage, ts, session)

    print(f"# Window: {window_label(since, until, tz)}")
    if not proj_buckets:
        print("No usage in this window.")
        return

    print()
    print("=== BY PROJECT (sorted by cost) ===")
    rows = []
    for proj, b in sorted(proj_buckets.items(), key=lambda kv: kv[1].cost_usd, reverse=True):
        top_model = max(b.by_model.items(), key=lambda kv: kv[1])[0] if b.by_model else "?"
        share = (b.cost_usd / grand.cost_usd * 100) if grand.cost_usd else 0
        rows.append((
            project_label(proj),
            fmt_money(b.cost_usd),
            f"{share:>5.1f}%",
            f"{b.messages:>6,}",
            f"{len(b.sessions):>4,}",
            top_model.split("/")[-1][:24],
        ))
    print_table(rows, ["PROJECT", "COST(est)", "SHARE", "MSGS", "SESS", "TOP_MODEL"])

    print()
    print(f"=== TOP {limit} SESSIONS (sorted by cost) ===")
    ranked = sorted(sess_buckets.items(), key=lambda kv: kv[1].cost_usd, reverse=True)[:limit]
    rows = []
    for (proj, session), b in ranked:
        top_model = max(b.by_model.items(), key=lambda kv: kv[1])[0] if b.by_model else "?"
        share = (b.cost_usd / grand.cost_usd * 100) if grand.cost_usd else 0
        rows.append((
            project_label(proj),
            session[:8],
            fmt_money(b.cost_usd),
            f"{share:>5.1f}%",
            f"{b.messages:>5,}",
            top_model.split("/")[-1][:20],
            fmt_ts(b.first_ts or "", tz),
            fmt_ts(b.last_ts or "", tz, "%H:%M"),
        ))
    print_table(rows, ["PROJECT", "SESSION", "COST(est)", "SHARE", "MSGS", "TOP_MODEL", "STARTED", "LAST"])

    print()
    print(f"TOTAL in window: {fmt_money(grand.cost_usd)}  msgs={grand.messages:,}  sessions={len(grand.sessions):,}")
    print("Note: cost is estimated from public per-token list pricing; actual billing may differ.")


def main():
    ap = argparse.ArgumentParser(description="Audit Claude Code token usage from local transcripts.")
    ap.add_argument("--since", help="Filter messages on/after this time. ISO date/datetime, relative (1d, 12h, 30m), or 'today' / 'yesterday'.")
    ap.add_argument("--until", help="Filter messages strictly before this time. Same formats as --since. Pair with --since to scope a window.")
    ap.add_argument("--today", action="store_true", help="Shortcut: --since today + whodunit report. 'Today' is in --tz (or system local).")
    ap.add_argument("--yesterday", action="store_true", help="Shortcut: --since yesterday --until today + whodunit report. Yesterday only.")
    ap.add_argument("--tz", help="Timezone for 'today'/'yesterday', naive ISO inputs, day grouping, and displayed times. IANA name (America/Denver) or UTC offset (-7, -07:00). Defaults to system local.")
    ap.add_argument("--project", help="Only look at projects whose folder name contains this string.")
    ap.add_argument("--by-day", action="store_true", help="Show daily timeline instead of per-project.")
    ap.add_argument("--top-sessions", type=int, metavar="N", help="Show top N most expensive sessions.")
    ap.add_argument("--whodunit", action="store_true", help="Combined per-project + per-session view in one report.")
    ap.add_argument("--csv", action="store_true", help="Dump per-message rows as CSV to stdout.")
    args = ap.parse_args()

    tz = resolve_tz(args.tz)

    if args.yesterday:
        if not args.since:
            args.since = "yesterday"
        if not args.until:
            args.until = "today"
    if args.today and not args.since:
        args.since = "today"

    since = parse_when(args.since, tz)
    until = parse_when(args.until, tz)

    if args.csv:
        dump_csv(since, until, args.project, tz)
    elif args.by_day:
        report_by_day(since, until, args.project, tz)
    elif args.top_sessions:
        report_top_sessions(since, until, args.project, args.top_sessions, tz)
    elif args.whodunit or args.today or args.yesterday:
        report_whodunit(since, until, args.project, tz)
    else:
        report_by_project(since, until, args.project, tz)


if __name__ == "__main__":
    main()
