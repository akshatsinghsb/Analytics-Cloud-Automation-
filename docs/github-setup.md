# GitHub setup

You only do this once. Afterwards GitHub runs the automation every day at **10:00 AM IST**.

## 1. Create a private repository

1. Go to <https://github.com/new>.
2. Give it a name, for example `analytics-cloud-automation`.
3. Choose **Private**. The code itself has no secrets, but keep it private anyway.
4. Don't add a README or .gitignore (this folder already has them). Click **Create repository**.

## 2. Push this folder

From this folder, in PowerShell (replace `<your-username>`):

```powershell
git init -b main
```

```powershell
git add .
```

```powershell
git status
```

> Check that **nothing under `credentials/` and no `.json` key file** shows up in
> `git status`. The `.gitignore` blocks them, but it is worth a look before the first commit.

```powershell
git commit -m "Analytics Cloud daily orders automation"
```

```powershell
git remote add origin https://github.com/<your-username>/analytics-cloud-automation.git
```

```powershell
git push -u origin main
```

## 3. Add the secrets

In the repository: **Settings → Secrets and variables → Actions → New repository secret**.

| Secret name | Value |
|-------------|-------|
| `GOOGLE_SERVICE_ACCOUNT_JSON` | The **entire** contents of the service account key file (`credentials/service_account.json`), from `{` to `}` |
| `GMAIL_TOKEN_JSON` | The **entire** contents of `credentials/gmail_token.json` |

Optional, under the **Variables** tab: `SPREADSHEET_ID`, only if you ever point it at a different sheet.

To copy a file's contents to the clipboard:

```powershell
Get-Content credentials\service_account.json -Raw | Set-Clipboard
```

## 4. Test it

1. Open the **Actions** tab. If asked, click **I understand my workflows, go ahead and enable them**.
2. Pick **Analytics Cloud daily orders** → **Run workflow** → mode **dry-run** → **Run workflow**.
3. Open the run and the **Run automation** step. You should see lines like
   `[dry-run] Would append N rows to 'Dec'26'`, or `No new rows … already present`.
4. If that looks right, you are done: the schedule takes over from the next day.

## 5. Turn off the old computer task

Once GitHub has run successfully for a day or two, remove the Windows Task Scheduler job
so only one copy runs. Running both is harmless (duplicates are skipped), just unnecessary.

```powershell
Unregister-ScheduledTask -TaskName "Analytics Cloud Daily Orders Report" -Confirm:$false
```

## Gmail access: keep the token from expiring

The Gmail token comes from an OAuth client in Google Cloud. If that OAuth app's
**Publishing status is "Testing"**, Google expires its tokens after **7 days** and the
workflow will start failing with `invalid_grant`.

To avoid this, in Google Cloud Console → **APIs & Services → OAuth consent screen**, do one of:

- Set **User type = Internal**. This is possible because the mailbox is on a Google Workspace
  domain, and the token then does not expire.
- Or click **Publish app** (status "In production").

Then run `python get_gmail_token.py` once more and update the `GMAIL_TOKEN_JSON` secret
with the new `credentials/gmail_token.json`.

## Notes

- GitHub can start scheduled runs 5–30 minutes late at busy times. That is normal.
- GitHub **pauses scheduled workflows after 60 days with no commits** in the repository.
  It emails you first. Click **Enable workflow** on the Actions tab to resume, or push any
  small commit.
