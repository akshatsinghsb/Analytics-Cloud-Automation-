# Troubleshooting

Check the log first:
- **GitHub:** Actions tab → the failed run → *Run automation* step.
- **Local:** `logs/run_log.txt`.

| Message | Cause | Fix |
|---------|-------|-----|
| `APIError: [403]: The caller does not have permission` | The service account can't edit the sheet | Share the sheet with `analytics-cloud-automation@analytics-cloud-automation.iam.gserviceaccount.com` as **Editor** |
| `APIError: [404]` / `SpreadsheetNotFound` | Wrong `SPREADSHEET_ID`, or the sheet isn't shared at all | Check the ID in the sheet URL and the sharing |
| `invalid_grant` / `Token has been expired or revoked` | Gmail token expired (OAuth app in "Testing" mode) or access was revoked | See *Gmail access* in [github-setup.md](github-setup.md). Run `python get_gmail_token.py`, then update the `GMAIL_TOKEN_JSON` secret |
| `Gmail token is invalid and cannot be refreshed` | The `GMAIL_TOKEN_JSON` secret is missing a `refresh_token` | Re-create it with `get_gmail_token.py` |
| `No credentials: set GOOGLE_SERVICE_ACCOUNT_JSON …` | Secret missing or misspelled | Add the secret with exactly that name |
| `Download link expired … skipped` | GoKwik links last 7 days | Normal for older emails. Add older orders by hand |
| `No GoKwik Orders Report emails found` | Email not delivered, or subject/sender changed | Check the inbox. Update `GMAIL_QUERY` in the script if GoKwik changed the subject |
| `Missing column ('utmmedium',)` | GoKwik changed the CSV columns | Compare the column list in the error with the script and update `col(...)` |
| `Unparseable Created At …` | New date format in the report | Add the format to `DT_FORMATS` |
| An order I deleted came back | The backfill re-reads ~7 days of reports | Add its ID to `EXCLUDED_ORDER_IDS` in the script, delete the row again, then commit and push |
| Run shows `Analytics Cloud rows: 0` every day | The Utm Medium naming changed | Check how the medium looks in the CSV and update `MEDIUM_PREFIX` |

## Re-running safely

Any run can be repeated: order IDs already in the tab are skipped. To fill in the past week,
run the workflow manually with mode **backfill**, or run this locally:

```powershell
python analytics_cloud_daily.py --backfill
```
