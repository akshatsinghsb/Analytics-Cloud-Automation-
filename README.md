# Analytics Cloud Daily Orders Automation

Every day this automation reads the **GoKwik Orders Report** email, picks out the
**Analytics Cloud** orders, and appends them to the Analytics Cloud Google Sheet,
in the tab for the order's month (`Dec'26`, `Jan'27`, `Feb'27`, …).

It runs on **GitHub Actions** at **10:00 AM IST** daily, so your computer does not need to be on.

---

## What it does

```
Gmail: "Gokwik Orders Report" (from no-reply@gokwik.co)
   │   email contains a download link to the CSV report
   ▼
Download CSV ──► keep rows where Utm Medium starts with "Analytics Cloud"
   │            drop cancelled orders, drop orders before 01-12-2026
   ▼
Google Sheet ──► tab for the order's month (created automatically if missing)
                 skip order IDs already in that tab, append the rest
```

| Sheet column       | Taken from report column |
|--------------------|--------------------------|
| Transaction ID     | Shopify Order Name (e.g. `#1537519`) |
| Purchase revenue   | Grand Total |
| Source / medium    | Utm Medium (e.g. `Analytics Clouds_11_776_`) |
| Date               | Created At, written as `07-12-2026 0:11` |

**Rules**

- **Match:** Utm Medium starting with "Analytics Cloud", ignoring case and spaces
  (`Analytics Clouds_11_888`, `Analyticscloud_922`, …).
- **Cancelled orders are skipped.** The sheet has never included them.
- **No duplicates.** An order ID already in the tab is never written again, so a re-run is safe.
- **Monthly tabs.** Orders go to the tab for the month they were created. A new month's tab
  is created with the header row on the first run of that month.
- **Catch-up.** Each scheduled run re-reads the last ~8 report emails, so a missed or
  failed day is filled in on the next run. GoKwik download links expire after **7 days**,
  so anything older than that must be added by hand.

---

## Files

| File | Purpose |
|------|---------|
| `analytics_cloud_daily.py` | The automation |
| `get_gmail_token.py` | One-time Gmail sign-in to create the Gmail token |
| `requirements.txt` | Python packages |
| `.github/workflows/daily.yml` | GitHub Actions schedule (10:00 AM IST) and manual run button |
| `docs/github-setup.md` | Step-by-step GitHub setup |
| `docs/troubleshooting.md` | Common errors and fixes |
| `credentials/` | Local-only secrets. **Ignored by git, never committed.** |

---

## Running it on your computer

```powershell
pip install -r requirements.txt
```

```powershell
python analytics_cloud_daily.py --backfill --dry-run
```

| Command | What it does |
|---------|--------------|
| `python analytics_cloud_daily.py` | Latest report email only |
| `python analytics_cloud_daily.py --backfill` | Last ~8 report emails (what GitHub runs daily) |
| `python analytics_cloud_daily.py --dry-run` | Shows what would be added and writes nothing (combine with `--backfill`) |

Local runs read credentials from the `credentials/` folder:

| File | What it is |
|------|------------|
| `credentials/service_account.json` | Google service account key (writes to the sheet) |
| `credentials/gmail_token.json` | Gmail read-only token (created by `get_gmail_token.py`) |
| `credentials/gmail_oauth.json` | OAuth client, only needed to create the Gmail token |

Logs are written to `logs/run_log.txt`.

---

## Running it on GitHub

See **[docs/github-setup.md](docs/github-setup.md)**. In short:

1. Create a **private** GitHub repository and push this folder.
2. Add two repository secrets: `GOOGLE_SERVICE_ACCOUNT_JSON` and `GMAIL_TOKEN_JSON`.
3. Actions tab → *Analytics Cloud daily orders* → **Run workflow** → `dry-run` to test.

---

## Configuration

These are set at the top of `analytics_cloud_daily.py`:

| Setting | Default | Meaning |
|---------|---------|---------|
| `SPREADSHEET_ID` | `1a9GaAgL…evtd8` | Target Google Sheet. Can be overridden with the `SPREADSHEET_ID` environment variable or GitHub variable. |
| `MEDIUM_PREFIX` | `analyticscloud` | Utm Medium prefix to match (lowercase, no spaces) |
| `EXCLUDE_STATUSES` | `{"cancelled"}` | Merchant Order Status values to skip |
| `START_DATE` | `2026-12-01` | Orders before this date are ignored |
| `BACKFILL_EMAILS` | `8` | How many recent report emails `--backfill` reads |
| `EXCLUDED_ORDER_IDS` | `{"#1534271"}` | Orders never to write (see below) |

### Deleting an order from the sheet

Each run re-reads about a week of reports, so an order you delete by hand **will be added
back** on the next run unless you also add its ID to `EXCLUDED_ORDER_IDS` in
`analytics_cloud_daily.py`, then commit and push. After 7 days the report link expires
and the order can no longer come back, so the entry is only needed for that first week.
Keeping it in the list does no harm.

**Accounts involved**

- The sheet is shared (as **Editor**) with the service account
  `analytics-cloud-automation@analytics-cloud-automation.iam.gserviceaccount.com`.
- Gmail is read (read-only) from the mailbox that receives the GoKwik report.
