"""
Analytics Cloud Daily Orders Automation
=======================================

Reads the daily "Gokwik Orders Report" email from Gmail, downloads the CSV
report it links to, keeps the Analytics Cloud orders (UTM Medium starting with
"Analytics Cloud", e.g. "Analytics Clouds_11_888" or "Analyticscloud_922"),
and appends them to the monthly tab (Dec'26, Jan'27, Feb'27, ...) of the
Analytics Cloud Google Sheet.

Columns written:  Transaction ID | Purchase revenue | Source / medium | Date
                  (= Shopify Order Name | Grand Total | Utm Medium | Created At)

Safe to re-run: order IDs already present in the target tab are skipped.

Usage
-----
  python analytics_cloud_daily.py              # latest report email only
  python analytics_cloud_daily.py --backfill   # last ~week of report emails
  python analytics_cloud_daily.py --dry-run    # show what would be written

Credentials (environment variable first, then local file):
  GOOGLE_SERVICE_ACCOUNT_JSON  or credentials/service_account.json
  GMAIL_TOKEN_JSON             or credentials/gmail_token.json
  (credentials/gmail_oauth.json is only needed locally, to create the token)
See README.md for the full setup.
"""

import base64
import csv
import io
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import gspread
import requests
from bs4 import BeautifulSoup
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google.oauth2.service_account import Credentials as SACredentials
from googleapiclient.discovery import build

# ── Configuration ─────────────────────────────────────────────────────────────
BASE_DIR        = Path(__file__).resolve().parent
CREDS_DIR       = BASE_DIR / "credentials"
SERVICE_ACCOUNT = CREDS_DIR / "service_account.json"
GMAIL_OAUTH     = CREDS_DIR / "gmail_oauth.json"
GMAIL_TOKEN     = CREDS_DIR / "gmail_token.json"
LOG_FILE        = BASE_DIR / "logs" / "run_log.txt"

SPREADSHEET_ID = os.environ.get("SPREADSHEET_ID", "1a9GaAgLNnE0iouKsV1JGFF88Pc3F0jOOVPaSv0evtd8")
GMAIL_QUERY    = 'from:no-reply@gokwik.co subject:"Gokwik Orders Report"'
GMAIL_SCOPES   = ["https://www.googleapis.com/auth/gmail.readonly"]
SHEETS_SCOPES  = ["https://www.googleapis.com/auth/spreadsheets"]

# UTM Medium is matched case-insensitively with spaces/underscores removed.
MEDIUM_PREFIX = "analyticscloud"
# Orders created before this date are ignored (earlier months were filled manually).
START_DATE = datetime(2026, 12, 1)
# Merchant Order Status values to leave out (the sheet has never included cancelled orders).
EXCLUDE_STATUSES = {"cancelled"}
# GoKwik download links expire after 7 days, so a backfill only reaches back ~a week.
BACKFILL_EMAILS = 8
# Orders removed from the sheet on purpose. They are never written again.
# Add an order ID here (with the #) when you delete one so the backfill doesn't put it back.
EXCLUDED_ORDER_IDS = {
    "#1534271",  # 05-12-2026, removed manually on 10-12-2026
}

HEADER = ["Transaction ID", "Purchase revenue", "Source / medium", "Date"]
MONTH_ABBR = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DT_FORMATS = (
    "%d/%m/%Y %I:%M %p", "%d/%m/%Y %I:%M:%S %p", "%d-%m-%Y %H:%M", "%d-%m-%Y %H:%M:%S",
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d",
)


# ── Helpers ───────────────────────────────────────────────────────────────────
def log(msg):
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    try:
        LOG_FILE.parent.mkdir(exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def parse_dt(val):
    s = str(val).strip()
    for fmt in DT_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    try:  # ISO strings with timezone / milliseconds
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def sheet_name_for(dt):
    return f"{MONTH_ABBR[dt.month]}'{dt.year % 100:02d}"


def fmt_dt(dt):
    # Matches the existing sheet style: 06-12-2026 23:39 / 01-12-2026 0:22
    return f"{dt:%d-%m-%Y} {dt.hour}:{dt:%M}"


def norm(s):
    return str(s).lower().replace(" ", "").replace("_", "")


def to_number(v):
    try:
        f = float(v)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return v


def load_json(env_var, path):
    raw = os.environ.get(env_var)
    if raw:
        return json.loads(raw)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    raise RuntimeError(f"No credentials: set {env_var} or create {path}")


# ── Gmail ─────────────────────────────────────────────────────────────────────
def gmail_service():
    from_env = bool(os.environ.get("GMAIL_TOKEN_JSON"))
    creds = None
    if from_env or GMAIL_TOKEN.exists():
        creds = Credentials.from_authorized_user_info(load_json("GMAIL_TOKEN_JSON", GMAIL_TOKEN), GMAIL_SCOPES)

    if not creds or not creds.valid:
        if creds and creds.refresh_token:
            creds.refresh(Request())
        elif from_env or os.environ.get("CI"):
            raise RuntimeError("Gmail token is invalid and cannot be refreshed. "
                               "Run get_gmail_token.py locally and update the GMAIL_TOKEN_JSON secret.")
        else:
            from google_auth_oauthlib.flow import InstalledAppFlow
            flow = InstalledAppFlow.from_client_secrets_file(str(GMAIL_OAUTH), GMAIL_SCOPES)
            creds = flow.run_local_server(port=0)
        if not from_env:
            GMAIL_TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def get_report_messages(svc, max_results):
    return svc.users().messages().list(
        userId="me", q=GMAIL_QUERY, maxResults=max_results
    ).execute().get("messages", [])


def extract_download_url(svc, msg_id):
    msg = svc.users().messages().get(userId="me", id=msg_id, format="full").execute()
    headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
    log(f"Email: {headers.get('Subject', '')}")

    def walk(payload):
        if payload.get("mimeType") == "text/html":
            data = payload.get("body", {}).get("data", "")
            return base64.urlsafe_b64decode(data).decode("utf-8", errors="ignore") if data else ""
        for part in payload.get("parts", []):
            r = walk(part)
            if r:
                return r
        return ""

    soup = BeautifulSoup(walk(msg["payload"]), "html.parser")
    for a in soup.find_all("a", href=True):
        if "s3.ap-south-1.amazonaws.com" in a["href"]:
            return a["href"]
    raise RuntimeError("Download URL not found in email.")


# ── Report processing ─────────────────────────────────────────────────────────
def process(url):
    resp = requests.get(url, timeout=120)
    if resp.status_code == 403:
        log("  Download link expired (GoKwik links last 7 days) — skipped")
        return []
    resp.raise_for_status()
    reader = csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig", errors="replace")))
    cols = {norm(c): c for c in reader.fieldnames or []}

    def col(*keys):
        for k in keys:
            if k in cols:
                return cols[k]
        raise RuntimeError(f"Missing column {keys}. Available: {reader.fieldnames}")

    c_id, c_total = col("shopifyordername", "ordernumber"), col("grandtotal")
    c_medium, c_created = col("utmmedium"), col("createdat")
    c_status = cols.get("merchantorderstatus")

    out, total, skipped_old, cancelled = [], 0, 0, 0
    for r in reader:
        total += 1
        medium = (r.get(c_medium) or "").strip()
        if not norm(medium).startswith(MEDIUM_PREFIX):
            continue
        if c_status and (r.get(c_status) or "").strip().lower() in EXCLUDE_STATUSES:
            cancelled += 1
            continue
        dt = parse_dt(r.get(c_created, ""))
        if dt is None:
            log(f"  Unparseable Created At '{r.get(c_created)}' for {r.get(c_id)} — skipped")
            continue
        if dt < START_DATE:
            skipped_old += 1
            continue
        oid = (r.get(c_id) or "").strip()
        if oid and not oid.startswith("#"):
            oid = "#" + oid
        if oid in EXCLUDED_ORDER_IDS:
            log(f"  {oid} is in EXCLUDED_ORDER_IDS — skipped")
            continue
        out.append({"id": oid, "total": (r.get(c_total) or "").strip(),
                    "medium": medium, "dt": dt})
    log(f"  Report rows: {total}, Analytics Cloud rows: {len(out)}"
        + (f" (+{cancelled} cancelled skipped)" if cancelled else "")
        + (f" (+{skipped_old} before {START_DATE:%d-%m-%Y} ignored)" if skipped_old else ""))
    return out


# ── Google Sheets ─────────────────────────────────────────────────────────────
def open_spreadsheet():
    info = load_json("GOOGLE_SERVICE_ACCOUNT_JSON", SERVICE_ACCOUNT)
    creds = SACredentials.from_service_account_info(info, scopes=SHEETS_SCOPES)
    return gspread.authorize(creds).open_by_key(SPREADSHEET_ID)


def get_or_create_sheet(ss, name, dry_run):
    for ws in ss.worksheets():
        if ws.title == name:
            return ws
    if dry_run:
        log(f"[dry-run] Would create sheet '{name}'")
        return None
    ws = ss.add_worksheet(title=name, rows=5000, cols=10)
    ws.update(values=[HEADER], range_name="A1")
    log(f"Created new sheet: {name}")
    return ws


def append_rows(rows, dry_run):
    ss = open_spreadsheet()
    groups = {}
    for r in sorted(rows, key=lambda x: x["dt"]):
        groups.setdefault(sheet_name_for(r["dt"]), []).append(r)

    added = 0
    for sname, group in groups.items():
        ws = get_or_create_sheet(ss, sname, dry_run)
        existing = set()
        if ws is not None:
            existing = {row[0].strip() for row in ws.get_all_values()[1:] if row and row[0].strip()}

        new_rows = []
        for r in group:
            if r["id"] in existing:
                continue
            existing.add(r["id"])
            new_rows.append([r["id"], to_number(r["total"]), r["medium"], fmt_dt(r["dt"])])

        dup = len(group) - len(new_rows)
        if not new_rows:
            log(f"No new rows for '{sname}' — all {len(group)} already present")
        elif dry_run:
            log(f"[dry-run] Would append {len(new_rows)} rows to '{sname}' (skip {dup} duplicates)")
            for nr in new_rows[:5]:
                log(f"    {nr}")
        else:
            ws.append_rows(new_rows, value_input_option="USER_ENTERED",
                           insert_data_option="INSERT_ROWS", table_range="A1:D1")
            added += len(new_rows)
            log(f"Appended {len(new_rows)} rows to '{sname}' (skipped {dup} duplicates)")
    return added


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    backfill = "--backfill" in sys.argv
    dry_run = "--dry-run" in sys.argv
    log("=== Analytics Cloud automation started"
        + (" [BACKFILL]" if backfill else "") + (" [DRY-RUN]" if dry_run else "") + " ===")
    try:
        svc = gmail_service()
        msgs = get_report_messages(svc, BACKFILL_EMAILS if backfill else 1)
        if not msgs:
            log("No GoKwik Orders Report emails found.")
            return

        by_id = {}
        for m in msgs:
            try:
                for r in process(extract_download_url(svc, m["id"])):
                    by_id.setdefault(r["id"], r)
            except Exception as e:
                log(f"Error processing message {m['id']}: {e}")

        if not by_id:
            log("No Analytics Cloud rows found.")
        else:
            log(f"Unique Analytics Cloud orders to check: {len(by_id)}")
            append_rows(list(by_id.values()), dry_run)
    except Exception as e:
        log(f"FAILED: {type(e).__name__}: {e}")
        raise
    finally:
        log("=== Done ===")


if __name__ == "__main__":
    main()
