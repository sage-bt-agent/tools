# cc-tools

Small, local-only tools for auditing and tuning a Claude Code install. No API calls, no LLM dependency, nothing leaves the machine.

## usage-audit.py

Reads your local Claude Code transcripts in `~/.claude/projects/` and reports token spend by project, by day, or by session. Pure Python stdlib — works on any machine that has `python3`.

### Quick run (no install)

**Who burned today's tokens?** (most common question — projects and sessions in one report, since local midnight):

```bash
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 - --today
```

All-time per-project totals:

```bash
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 -
```

Other useful drills (args go *after* `python3 -`):

```bash
# yesterday's whodunit
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 - --since yesterday --whodunit

# last 7 days as a daily timeline
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 - --since 7d --by-day

# top 10 most expensive sessions ever
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 - --top-sessions 10

# dump every assistant message as CSV for a spreadsheet
curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/usage-audit.py | python3 - --csv > spend.csv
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
--today            Shortcut for --since today and the whodunit report.
                   Answers: who burned today's tokens?
--whodunit         Combined per-project + per-session view in one report.
                   Pair with any --since to scope the window.
--since <when>     Filter messages on/after this point. Accepts:
                   - ISO date or datetime (2026-05-01, 2026-05-01T14:00)
                   - relative (1d, 12h, 30m)
                   - 'today' or 'yesterday' (local midnight)
--project <name>   Substring filter on the project folder name.
--by-day           Daily timeline instead of per-project.
--top-sessions N   Top N most expensive sessions across all projects.
--csv              Per-message CSV dump to stdout.
```
