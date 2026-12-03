#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_DIR="${CYCLEMARK_DIR:-$HOME/simon/cyclemark-btc}"
if [[ ! -d "$PROJECT_DIR/.git" ]]; then
  echo "CycleMark project not found at $PROJECT_DIR. Set CYCLEMARK_DIR or clone the repo there." >&2
  exit 1
fi
cd "$PROJECT_DIR"

# Prevent overlapping cron/systemd invocations on this host.
exec 9>"${TMPDIR:-/tmp}/cyclemark-daily-${USER:-cyclemark}.lock"
if ! flock -n 9; then
  echo "Another CycleMark daily run is already active; exiting."
  exit 0
fi

if [[ -n "$(git status --porcelain)" ]]; then
  echo "Working tree is not clean; refusing to overwrite local changes."
  git status --short
  exit 1
fi

git pull --rebase origin main

if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
python -m pip install -e .

# Run the daily refresh and capture its full stdout + exit code.
DAILY_OUTPUT="$(python scripts/run_daily.py 2>&1)"
DAILY_EXIT=$?
echo "$DAILY_OUTPUT"

# Refresh the CMCI research database incrementally, then rebuild the public
# payload from it. The database lives only on this host, so the website never
# computes numbers in the browser. Without this step the public payload would
# stay frozen at the last manual batch run.
if [[ -f data/cmci/cmci.db ]]; then
  ONCHAIN_FLAG=""
  if [[ "$(date -u +%u)" == "7" ]]; then
    ONCHAIN_FLAG="--weekly-onchain"
  fi
  python scripts/cmci_daily_update.py $ONCHAIN_FLAG \
    || echo "CMCI daily data update failed (non-fatal)." >&2
  python scripts/cmci_export_web.py || echo "CMCI web export failed (non-fatal)." >&2
fi

# Build a run marker that is ALWAYS written — so every cron trigger leaves
# a trace in the repo, even when the data files don't change.
RUN_AT_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
RUN_HOST="$(hostname)"
HEAD_COMMIT="$(git rev-parse HEAD 2>/dev/null || echo unknown)"
RUN_OUTCOME="success"
[[ $DAILY_EXIT -ne 0 ]] && RUN_OUTCOME="failed"

# Try to extract date / revision / BFS from the Python output (best-effort regex).
RECORD_DATE="null"; REVISION="null"; PRICE="null"; BFS_VAL="null"; COVERAGE="null"
if [[ $DAILY_OUTPUT =~ Daily\ refresh\ (unchanged|published)\ for\ ([0-9]{4}-[0-9]{2}-[0-9]{2})\ \(revision\ ([0-9]+)\) ]]; then
  RECORD_DATE="${BASH_REMATCH[2]}"
  REVISION="${BASH_REMATCH[3]}"
fi
if [[ $DAILY_OUTPUT =~ Price:\ USD\ ([0-9,]+\.[0-9]{2}) ]]; then
  PRICE="${BASH_REMATCH[1]//,/}"
fi
if [[ $DAILY_OUTPUT =~ Provisional\ BFS:\ ([0-9]+\.[0-9]+) ]]; then
  BFS_VAL="${BASH_REMATCH[1]}"
fi
if [[ $DAILY_OUTPUT =~ \(([0-9]+\.[0-9]+)%\ configured-weight\ coverage ]]; then
  COVERAGE="${BASH_REMATCH[1]}"
fi

mkdir -p data
cat > data/last_run.json <<MARKER
{
  "run_at_utc": "${RUN_AT_UTC}",
  "host": "${RUN_HOST}",
  "repo_commit": "${HEAD_COMMIT}",
  "exit_code": ${DAILY_EXIT},
  "outcome": "${RUN_OUTCOME}",
  "record_date": ${RECORD_DATE},
  "revision": ${REVISION},
  "price_usd": ${PRICE},
  "bfs": ${BFS_VAL},
  "configured_weight_coverage_pct": ${COVERAGE}
}
MARKER

git add data/signals data/last_run.json
if [[ -d data/market ]]; then
  git add data/market
fi
if [[ -f web/data/cmci.json ]]; then
  git add web/data/cmci.json
fi

# Always commit + push — the last_run.json marker guarantees a diff every run.
git config user.name "${GIT_AUTHOR_NAME:-CycleMark Daily Bot}"
git config user.email "${GIT_AUTHOR_EMAIL:-cyclemark-bot@users.noreply.github.com}"
git commit -m "data: refresh daily BTC market context" || true
git push origin main || { echo "Push failed (non-fatal); marker written locally." >&2; }

# Publish the public one-page dashboard plus its JSON to the web root read by
# nginx. Copying the already-written files keeps the site in sync with every
# run; the step is skipped on hosts that do not host the site.
WEB_ROOT="${CYCLEMARK_WEB_ROOT:-/srv/cyclemark}"
if [[ -d "$WEB_ROOT" && -w "$WEB_ROOT" ]]; then
  # CMCI is the primary research program at the site root; the existing BTC
  # dashboard is published as the secondary product under /cyclemark/.
  install -m 644 web/index.html "$WEB_ROOT/index.html"
  install -d "$WEB_ROOT/cyclemark/i18n"
  install -m 644 web/cyclemark/index.html "$WEB_ROOT/cyclemark/index.html"
  install -m 644 web/i18n/*.json "$WEB_ROOT/cyclemark/i18n/"
  install -d "$WEB_ROOT/data/signals"
  install -m 644 data/signals/latest.json "$WEB_ROOT/data/signals/latest.json"
  install -m 644 data/signals/history.json "$WEB_ROOT/data/signals/history.json"
  install -d "$WEB_ROOT/data"
  if [[ -f web/data/cmci.json ]]; then
    install -m 644 web/data/cmci.json "$WEB_ROOT/data/cmci.json"
  fi
  echo "Published CMCI at $WEB_ROOT and CycleMark BTC at $WEB_ROOT/cyclemark"
else
  echo "Web root $WEB_ROOT is missing or not writable; dashboard not published." >&2
fi

# Telegram notification (optional, non-fatal). Credentials live in an env file
# on the host, never in the repo.
#
# Data refreshes every day, but the message goes out weekly on Friday
# (UTC 00:30 == Beijing 08:30). `date -u +%u` gives 1-7 with Friday as 5, which
# stays correct across month and year boundaries without any stored state.
NOTIFY_WEEKDAY="${CYCLEMARK_TELEGRAM_WEEKDAY:-5}"
[[ "$NOTIFY_WEEKDAY" =~ ^[1-7]$ ]] || NOTIFY_WEEKDAY=5
NOTIFY_WEEKDAY_NOW=$(date -u +%u)

if [[ $DAILY_EXIT -eq 0 && -f "${CYCLEMARK_TELEGRAM_ENV:-$HOME/simon/cyclemark-telegram.env}" ]]; then
  if [[ "$NOTIFY_WEEKDAY_NOW" == "$NOTIFY_WEEKDAY" ]]; then
    set -a; source "${CYCLEMARK_TELEGRAM_ENV:-$HOME/simon/cyclemark-telegram.env}"; set +a
    python scripts/notify_telegram.py || echo "Telegram notification failed (non-fatal)." >&2
  else
    echo "Telegram notification not due today (weekly, weekday ${NOTIFY_WEEKDAY}); data still refreshed and published."
  fi
fi

exit $DAILY_EXIT
