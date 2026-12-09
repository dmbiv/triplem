# runs/: the durable run log

Code writes here (never to Notion). The dispatcher syncs `run` records to the Notion Runs database. The
SQLite ledger (`ledger/`, gitignored) is a local index rebuilt from these files, so usage, dedupe state,
and backoffs survive ephemeral machines such as GitHub Actions runners.

## Layout

```
runs/<YYYY-MM-DD>/<source>.jsonl   one file per writer per UTC day (TRIPLEM_SOURCE, e.g. gha-watcher, box, dispatcher)
runs/digests/<YYYY-MM-DD>.md       weekly digests as sent
```

One writer per file means concurrent machines never edit the same file, so `git pull --rebase` never conflicts.
Files are append-only. Write through `core.runs.write()` or the CLIs, never by hand.

## Records (one JSON object per line)

Every record: `v` (schema version, 1), `id` (unique), `kind`, `ts` (UTC ISO-8601), `source`.

| kind | written by | fields |
|------|------------|--------|
| `usage` | `core/claude_runner.py`, once per `claude -p` call | `run_id`, `initiative`, `role`, `model`, `effort`, `input_tokens`, `output_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens`, `cost_usd` (list-price equivalent; nothing is billed), `duration_ms`, `num_turns`, `session_id`, `outcome` (ok, budget, rate_limit, transient, error), `subtype` |
| `run` | `core.runs.run()` / `finish()`, once per job | `run_id`, `initiative`, `job`, `result` (OK, Failed, Blocked, Skipped: the Notion options), `summary`, `started`, `ended`, `commit` (optional URL) |
| `notice` | `core/notify.py` | `key` (dedupe), `rule`, `level` (urgent, digest), `title`, `message`, `status` (sent, deferred, outbox, queued, delivered), `channel`, `due_at`, `error` |
| `checkin` | dispatcher, from Notion Usage check-ins | `week_of`, `weekly_usage` (fraction 0-1), `plan`, `checkin_ts` |
| `backoff` | `core/claude_runner.py` on a plan rate limit | `until`, `reason`, `initiative` |

A notice's state is its latest record for that key. `Blocked` runs (budget, rate limit, kill switch) do
not count toward the "failing twice in a row" alert.

## Notion sync

`python -m core.runs pending --days 14` prints `run` records as Notion Runs rows, with tokens and cost
summed from their `usage` records. The dispatcher creates a Notion row for every `run_id` not yet in the
Runs database's **Run ID** column.
