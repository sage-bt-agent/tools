#!/usr/bin/env bash
# Equity Hammer Mac Mini bootstrap.
#
# Sets up the standard agent-building dev box. In order:
#   1. Homebrew (which pulls in Xcode Command Line Tools as a dep)
#   2. Chrome (brew cask)
#   3. Manual prompt: sign in to (or create) the agent's Google account,
#      then set up Chrome Remote Desktop so the box can be supported remotely
#   4. git user.name / user.email (asks if missing)
#   5. ~/claudeProjects/ folder with claudeDoctor and openClawDoctor subfolders
#   6. thedoc cloned into ~/claudeProjects/thedoc
#   7. ~/claudeProjects/aliases.sh (cdcp, cddoc, cdcd, cdocw, cl) sourced from ~/.zshrc
#   8. Tailscale (optional, asks)
#   9. Claude Code (optional, asks; verifies it lands on PATH)
#  10. OpenClaw (optional, asks; install steps not yet scripted)
#
# Usage on a fresh Mac Terminal:
#   bash <(curl -fsSL https://raw.githubusercontent.com/iamfoehammer/tools/main/mini-bootstrap.sh)
#
# Idempotent: re-running skips anything already in place.
# Reads from /dev/tty so prompts work even when piped from curl.

set -euo pipefail

# === config (edit if URLs change) ===
THEDOC_REPO_URL="https://github.com/iamfoehammer/thedoc.git"
CLAUDE_PROJECTS_DIR="$HOME/claudeProjects"
CONTACT_EMAIL="will@equityhammer.com"
REMOTE_DESKTOP_URL="https://remotedesktop.google.com/access"

# === colors and helpers ===
if [[ -t 2 ]]; then
  BOLD=$'\033[1m'; BLUE=$'\033[0;34m'; GREEN=$'\033[0;32m'
  YELLOW=$'\033[1;33m'; RED=$'\033[0;31m'; NC=$'\033[0m'
else
  BOLD=""; BLUE=""; GREEN=""; YELLOW=""; RED=""; NC=""
fi

say()  { printf "%s\n" "$1" >&2; }
hd()   { printf "\n${BOLD}${BLUE}== %s ==${NC}\n" "$1" >&2; }
ok()   { printf "${GREEN}OK${NC}    %s\n" "$1" >&2; }
warn() { printf "${YELLOW}NOTE${NC}  %s\n" "$1" >&2; }
err()  { printf "${RED}ERR${NC}   %s\n" "$1" >&2; }

press_enter() {
  local prompt="${1:-Press enter to continue}"
  printf "${YELLOW}%s${NC}: " "$prompt" >&2
  IFS= read -r _ </dev/tty || true
}

confirm() {
  local q="$1" ans
  while true; do
    printf "${YELLOW}? %s [Y/n]${NC} " "$q" >&2
    IFS= read -r ans </dev/tty || ans=""
    case "${ans:-y}" in
      [Yy]*|"") return 0 ;;
      [Nn]*)    return 1 ;;
    esac
  done
}

ask() {
  local q="$1" default="${2:-}" ans
  if [[ -n "$default" ]]; then
    printf "${YELLOW}? %s [%s]:${NC} " "$q" "$default" >&2
  else
    printf "${YELLOW}? %s:${NC} " "$q" >&2
  fi
  IFS= read -r ans </dev/tty || ans=""
  printf "%s" "${ans:-$default}"
}

trap 'err "Script aborted on line $LINENO"; exit 1' ERR

# === preflight ===
hd "Equity Hammer Mac Mini bootstrap"
say "Idempotent. Re-running it skips anything already done."
say ""
say "What you will be asked for during the run:"
say "  - Your Mac password (Homebrew install needs sudo)."
say "  - One pause to open Chrome, sign in to the agent's Google account,"
say "    and set up Chrome Remote Desktop so this box can be supported remotely."
say "  - Your name and email (for git commits)."
say "  - Yes/no on Tailscale, Claude Code, OpenClaw."
say ""

if [[ "$(uname -s)" != "Darwin" ]]; then
  err "macOS only. Detected: $(uname -s)"
  exit 1
fi

confirm "Ready to begin?" || { warn "Aborted by user."; exit 0; }

# === 1. Homebrew (auto-installs Xcode CLT as a dep) ===
hd "Step 1: Homebrew"
if command -v brew >/dev/null 2>&1; then
  ok "Already installed at $(command -v brew)"
else
  say "Installing Homebrew. You will be asked for your Mac password."
  say "If Xcode Command Line Tools are missing, the Homebrew installer will"
  say "trigger a separate GUI installer for them; click Install in that dialog"
  say "and wait for it to finish before this step continues."
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" </dev/tty
  if   [[ -x /opt/homebrew/bin/brew ]]; then BREW_BIN=/opt/homebrew/bin/brew
  elif [[ -x /usr/local/bin/brew    ]]; then BREW_BIN=/usr/local/bin/brew
  else
    err "Homebrew installed but I cannot find the brew binary. Inspect manually."
    exit 1
  fi
  eval "$($BREW_BIN shellenv)"
  if ! grep -q 'brew shellenv' "$HOME/.zprofile" 2>/dev/null; then
    printf '\n# Homebrew\neval "$(%s shellenv)"\n' "$BREW_BIN" >> "$HOME/.zprofile"
  fi
  ok "Homebrew installed at $BREW_BIN"
fi

# === 2. Chrome ===
hd "Step 2: Google Chrome"
if [[ -d "/Applications/Google Chrome.app" ]]; then
  ok "Google Chrome already installed."
else
  brew install --cask google-chrome
  ok "Installed Google Chrome."
fi

# === 3. Google account + Chrome Remote Desktop (manual) ===
hd "Step 3: Agent Google account and Chrome Remote Desktop"
say "Now open Chrome (Cmd+Space, type 'Chrome', enter) and do these three things:"
say ""
say "  a) Sign in to the Google account this agent will use."
say "     If the agent does not have one yet, create it now."
say "     Gmail (free) or Google Workspace (paid, recommended for client work)."
say ""
say "  b) Once signed in, go to:"
say "       $REMOTE_DESKTOP_URL"
say "     Click 'Turn on' under 'This device' and follow the prompts."
say "     Pick a device name and a 6+ digit PIN you can share with the support person."
say ""
say "  c) Verify it works: from another device signed in to the same Google"
say "     account, you should see this Mac in the list of remote machines."
say ""
press_enter "Press enter once Chrome Remote Desktop is set up and reachable from another device"

# === 4. git config ===
hd "Step 4: git config"
GIT_NAME="$(git config --global user.name 2>/dev/null || true)"
GIT_EMAIL="$(git config --global user.email 2>/dev/null || true)"
if [[ -n "$GIT_NAME" && -n "$GIT_EMAIL" ]]; then
  ok "Already set: $GIT_NAME <$GIT_EMAIL>"
else
  GIT_NAME="$(ask "Your name (for git commits)" "$GIT_NAME")"
  GIT_EMAIL="$(ask "Your email (for git commits)" "$GIT_EMAIL")"
  if [[ -z "$GIT_NAME" || -z "$GIT_EMAIL" ]]; then
    err "Both name and email are required."
    exit 1
  fi
  git config --global user.name  "$GIT_NAME"
  git config --global user.email "$GIT_EMAIL"
  git config --global init.defaultBranch main
  git config --global pull.rebase false
  ok "Configured."
fi

# === 5. claudeProjects folder layout ===
hd "Step 5: ~/claudeProjects layout"
mkdir -p "$CLAUDE_PROJECTS_DIR/claudeDoctor" "$CLAUDE_PROJECTS_DIR/openClawDoctor"
mkdir -p "$HOME/.claude"
[[ -f "$HOME/.claude/CLAUDE.md" ]] || : > "$HOME/.claude/CLAUDE.md"
ok "Created $CLAUDE_PROJECTS_DIR, claudeDoctor/, openClawDoctor/, ~/.claude/CLAUDE.md"

# === 6. Clone thedoc ===
hd "Step 6: thedoc"
if [[ -d "$CLAUDE_PROJECTS_DIR/thedoc/.git" ]]; then
  ok "Already cloned at $CLAUDE_PROJECTS_DIR/thedoc"
else
  say "Cloning $THEDOC_REPO_URL"
  if git clone "$THEDOC_REPO_URL" "$CLAUDE_PROJECTS_DIR/thedoc"; then
    ok "Cloned into $CLAUDE_PROJECTS_DIR/thedoc"
  else
    warn "Clone failed. If thedoc is a private repo, email $CONTACT_EMAIL for access"
    warn "and re-run this script after you have access."
  fi
fi

# === 7. Aliases ===
hd "Step 7: aliases"
ALIASES_FILE="$CLAUDE_PROJECTS_DIR/aliases.sh"
cat > "$ALIASES_FILE" <<'ALIASES_EOF'
# Equity Hammer agent-building aliases.
# Sourced from ~/.zshrc by mini-bootstrap.sh.

alias cdcp='cd ~/claudeProjects'
alias cddoc='cd ~/claudeProjects/thedoc'
alias cdcd='cd ~/claudeProjects/claudeDoctor'
alias cdocw='cd ~/claudeProjects/openClawDoctor'
alias cl='claude'
ALIASES_EOF
ok "Wrote $ALIASES_FILE"

if ! grep -qF "claudeProjects/aliases.sh" "$HOME/.zshrc" 2>/dev/null; then
  printf '\n# Equity Hammer aliases\n[ -f "%s" ] && source "%s"\n' \
    "$ALIASES_FILE" "$ALIASES_FILE" >> "$HOME/.zshrc"
  ok "Sourced from ~/.zshrc"
else
  ok "~/.zshrc already sources $ALIASES_FILE"
fi

# === 8. Tailscale (optional) ===
hd "Step 8: Tailscale"
if confirm "Install Tailscale now?"; then
  if [[ -d "/Applications/Tailscale.app" ]]; then
    ok "Tailscale.app already in /Applications"
  else
    brew install --cask tailscale
    ok "Installed Tailscale"
  fi
  warn "Open Tailscale.app. Three things to do:"
  warn "  1. Create your OWN Tailscale account (free tier is fine). Do not"
  warn "     join someone else's tailnet."
  warn "  2. Sign in on this Mac with that new account."
  warn "  3. From https://login.tailscale.com/admin/users, invite"
  warn "     will@equityhammer.com so the team can SSH in for support."
  warn "  4. On your other devices (laptop, work machine, etc.) that need"
  warn "     to reach this Mac, sign in to Tailscale with the SAME account."
  press_enter "Press enter once this Mac is connected to your tailnet"
else
  warn "Skipping Tailscale. Install later: brew install --cask tailscale"
fi

# === 9. Claude Code (optional, with PATH verification) ===
hd "Step 9: Claude Code"
if confirm "Install Claude Code now?"; then
  if ! command -v node >/dev/null 2>&1; then
    say "Node not found; installing via Homebrew."
    brew install node
  fi
  ok "Node $(node --version) at $(command -v node)"

  if command -v claude >/dev/null 2>&1; then
    ok "Claude Code already installed: $(claude --version 2>&1 | head -1)"
    if confirm "Update to latest?"; then
      npm install -g @anthropic-ai/claude-code
    fi
  else
    say "Installing Claude Code globally via npm."
    npm install -g @anthropic-ai/claude-code
  fi

  # Refresh shell command cache and verify PATH
  hash -r 2>/dev/null || true
  if command -v claude >/dev/null 2>&1; then
    ok "claude on PATH at: $(command -v claude)"
  else
    NPM_PREFIX="$(npm config get prefix 2>/dev/null || echo '')"
    if [[ -n "$NPM_PREFIX" && -x "$NPM_PREFIX/bin/claude" ]]; then
      warn "claude installed at $NPM_PREFIX/bin/claude but not on PATH yet."
      warn "Adding $NPM_PREFIX/bin to PATH in ~/.zprofile so it sticks."
      if ! grep -qF "$NPM_PREFIX/bin" "$HOME/.zprofile" 2>/dev/null; then
        printf '\n# npm global bin\nexport PATH="%s/bin:$PATH"\n' "$NPM_PREFIX" >> "$HOME/.zprofile"
      fi
      export PATH="$NPM_PREFIX/bin:$PATH"
      if command -v claude >/dev/null 2>&1; then
        ok "claude now resolves to: $(command -v claude)"
        warn "Open a fresh Terminal window so the PATH update applies globally."
      else
        err "Could still not find claude after PATH fix. Inspect: npm config get prefix"
      fi
    else
      err "Could not locate claude after install. Run: npm config get prefix"
      err "Then check that <prefix>/bin/claude exists and is on PATH."
    fi
  fi
else
  warn "Skipping Claude Code. Install later with:"
  warn "  npm install -g @anthropic-ai/claude-code"
fi

# === 10. OpenClaw (optional, install not yet scripted) ===
hd "Step 10: OpenClaw"
if confirm "Install OpenClaw now?"; then
  warn "OpenClaw install is not yet scripted in this bootstrap."
  warn "Email $CONTACT_EMAIL for the install command, then run it after this script finishes."
else
  warn "Skipping OpenClaw."
fi

# === Done ===
hd "Done"
say "Layout ready under: $CLAUDE_PROJECTS_DIR"
say "  - claudeDoctor/"
say "  - openClawDoctor/"
[[ -d "$CLAUDE_PROJECTS_DIR/thedoc" ]] && say "  - thedoc/  (cloned)"
say ""
say "Aliases (open a new Terminal window first, then try):"
say "  cdcp    -> cd ~/claudeProjects"
say "  cddoc   -> cd ~/claudeProjects/thedoc"
say "  cdcd    -> cd ~/claudeProjects/claudeDoctor"
say "  cdocw   -> cd ~/claudeProjects/openClawDoctor"
say "  cl      -> claude"
say ""
say "Chrome Remote Desktop: this Mac should now be reachable from any device"
say "signed in to the agent's Google account, at $REMOTE_DESKTOP_URL"
say ""
if command -v claude >/dev/null 2>&1; then
  say "Next: open a new Terminal, type 'cdcp' to enter the workspace, then 'cl' to launch Claude Code."
else
  say "Next: install Claude Code (re-run this script and answer Y to step 9) when you are ready."
fi
say ""
ok "All set."
