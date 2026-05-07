# cc-tools

Small, local-only tools for auditing and tuning a Claude Code install. No API calls, no LLM dependency, nothing leaves the machine.

## usage-audit.py

Reads your local Claude Code transcripts in `~/.claude/projects/` and reports token spend by project, by day, or by session. Pure Python stdlib — works on any machine that has `python3`.

### Quick run (no install)

**Who burned today's tokens?** (most common question — projects and sessions in one report, since local midnight). Pass `--tz` if you want the day boundaries computed in a specific timezone instead of system local:

```bash
# Today, in Mountain Time (handles DST automatically)
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 - --today --tz America/Denver

# Yesterday only — exactly the previous day in MT, nothing from today
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 - --yesterday --tz America/Denver
```

All-time per-project totals:

```bash
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 -
```

Other useful drills (args go *after* `python3 -`):

```bash
# Last 7 days as a daily timeline, MT day boundaries
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 - --since 7d --by-day --tz America/Denver

# Top 10 most expensive sessions ever
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 - --top-sessions 10

# A specific window, MT
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 - --since "2026-05-06 14:00" --until "2026-05-06 18:00" --tz America/Denver --whodunit

# Dump every assistant message as CSV for a spreadsheet (UTC + local timestamps)
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 - --csv --tz America/Denver > spend.csv
```

**Cache busting after script updates.** GitHub's `raw.githubusercontent.com` caches per-edge for up to 5 minutes. If you just updated the script and the client is hitting an old version, append a query string:

```bash
curl -fsSL "https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py?$(date +%s)" | python3 - --today --tz America/Denver
```

### Save locally for repeated use

```bash
mkdir -p ~/.claude/scripts
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py \
  -o ~/.claude/scripts/usage-audit.py
chmod +x ~/.claude/scripts/usage-audit.py

python3 ~/.claude/scripts/usage-audit.py --help
```

### What it shows

Per-project totals sorted by estimated cost:

```
PROJECT                           COST(est)    INPUT      OUTPUT     CACHE_READ      MSGS  SESS  TOP_MODEL        LAST
/home/user/GitHub/some-project    $  1,337.48      2,027  2,057,346  643,191,175    1,174     1  claude-opus-4-7  2026-05-07
...
TOTAL: $5,925.65 ...
```

### Caveats

- Cost is **estimated from public list pricing**. Actual billing may differ on plans, credits, or promotional rates. Ratios between projects/sessions are reliable; absolute dollars are approximate.
- Reads only `~/.claude/projects/`. If you've cleared transcripts or run on a fresh machine, there's nothing to audit.
- Cache-write defaults to 1.25× input and cache-read to 0.10× input for unknown models — extend `PRICING` in the script for accuracy on new models.

### Options

```
--today            Shortcut for --since today + whodunit report.
--yesterday        Shortcut for --since yesterday --until today + whodunit report.
                   Yesterday only, nothing from today.
--whodunit         Combined per-project + per-session view in one report.
                   Pair with any --since/--until to scope the window.
--since <when>     Filter messages on/after this point. Accepts:
                   - ISO date or datetime (2026-05-01, 2026-05-01T14:00)
                   - relative (1d, 12h, 30m)
                   - 'today' or 'yesterday'
--until <when>     Filter messages strictly before this point. Same formats.
--tz <zone>        Timezone for 'today'/'yesterday', naive ISO inputs,
                   day grouping, and displayed times. Accepts:
                   - IANA name: America/Denver, America/New_York, UTC
                   - UTC offset: -7, -07:00, +05:30
                   Defaults to system local.
--project <name>   Substring filter on the project folder name.
--by-day           Daily timeline instead of per-project.
--top-sessions N   Top N most expensive sessions across all projects.
--csv              Per-message CSV dump to stdout (with both UTC + local timestamps).
```
