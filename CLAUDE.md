# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Scrapes new scam reports from chainabuse.com every 5 minutes via GitHub Actions and upserts them into a Postgres database (Supabase). No servers, no local infra — the workflow is the only runtime.

## Commands

Run the scraper locally:
```bash
cd app
pip install -r requirements.txt
DATABASE_URL=postgresql://... python scraper.py
```

Trigger a run manually instead of waiting for cron:
```bash
gh workflow run scrape.yml --repo tf0rs/chainabuse-scraper
```

Special one-off flags (workflow_dispatch inputs, also settable as env vars when running locally):
```bash
# Force a full backfill by clearing the stored pagination checkpoint
gh workflow run scrape.yml --repo tf0rs/chainabuse-scraper -f reset_offset=true

# Drop and recreate scam_report_addresses (only needed after changing its schema)
gh workflow run scrape.yml --repo tf0rs/chainabuse-scraper -f migrate=true
```

Check the most recent run:
```bash
gh run list --repo tf0rs/chainabuse-scraper --limit 1
gh run view <run-id> --repo tf0rs/chainabuse-scraper --log
```

## Architecture

**Data source is an undocumented internal GraphQL API, not the public chainabuse.com/reports HTML page.** The page is a client-rendered Next.js app; the actual data comes from `POST https://chainabuse.com/api/graphql-proxy` with a `GetReports` query (see the `QUERY` constant in `app/scraper.py`). This endpoint is unauthenticated and was found by pulling the site's JS chunks and grepping for GraphQL fragments — there's no public API documentation to refer back to. **The API caps `first` at 50 regardless of what's requested** — this is why the scraper paginates via `pageInfo.endCursor` instead of requesting a larger page.

**Supabase must be reached through its connection pooler, not the direct `db.*.supabase.co` host.** GitHub Actions runners lack outbound IPv6, and the direct host resolves IPv6-only in some regions, causing `Network is unreachable` errors. `DATABASE_URL` (stored in the `CHAINABUSE_SCRAPER_DB` repo secret) must use the pooler form: `postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres`. The password must be percent-encoded if it contains `@ # * %` etc. — a raw `@` in the password will break host parsing.

**Pagination checkpointing is by report `id`, not by timestamp.** `scraper_offsets` stores the newest report id seen on the last run. Each run walks pages newest-first and stops as soon as it sees that id again (or after `MAX_PAGES`, currently 20 — a safety cap so an empty/reset checkpoint doesn't try to walk all ~1.26M historical reports). Timestamp-based checkpointing was tried first and dropped in favor of id comparison to avoid tie/timezone edge cases.

**Schema is three tables, normalized, no ORM relationships beyond simple `relationship()` declarations for convenience:**
- `scam_reports` (id, description, reported_at, scraped_at)
- `scam_report_addresses` (report_id, address, chain) — composite PK `(report_id, address)`
- `scam_report_domains` (report_id, domain) — composite PK `(report_id, domain)`

Addresses and domains were originally one combined table (one row per entry in the API's `addresses` array, which is actually a mix of address-entries and domain-entries) but that produced rows with `EMPTY` placeholders in whichever column didn't apply. They're now split so each table only has rows where that field is genuinely present. All inserts use `INSERT ... ON CONFLICT DO NOTHING`, batched once per page (not per row — per-row execution over the pooler was slow enough to matter across a 1000-row backfill).

**`Base.metadata.create_all()` runs on every invocation** and only creates missing tables — it cannot alter existing ones. Any future column/constraint change to an existing table needs a manual migration step gated behind an env var/workflow input (see the `migrate` flag pattern in `scraper.py` and `scrape.yml`), run once by hand, rather than being part of the normal cron path. This pattern exists because an `ALTER TABLE` was once left in the unconditional path and hit a statement timeout against the pooler, failing every scheduled run until it was removed.

**Cron cadence is 5 minutes, not 1, because GitHub Actions' `schedule` trigger is not reliable at 1-minute granularity** (runs get queued/delayed under GitHub's own load). True 1-minute cadence would require a real crontab on a persistent host instead of GitHub Actions.
