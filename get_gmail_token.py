"""
Run this ONCE on your own computer to authorise Gmail (read-only) access.

It opens a browser window, you sign in with the mailbox that receives the
GoKwik Orders Report, and it saves credentials/gmail_token.json.
Paste the contents of that file into the GitHub secret GMAIL_TOKEN_JSON.

Needs credentials/gmail_oauth.json (an OAuth "Desktop app" client from
Google Cloud Console — see README.md).
"""
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

CREDS_DIR   = Path(__file__).resolve().parent / "credentials"
OAUTH_FILE  = CREDS_DIR / "gmail_oauth.json"
TOKEN_FILE  = CREDS_DIR / "gmail_token.json"
SCOPES      = ["https://www.googleapis.com/auth/gmail.readonly"]

if not OAUTH_FILE.exists():
    raise SystemExit(f"Missing {OAUTH_FILE}. See README.md → 'Gmail access'.")

flow = InstalledAppFlow.from_client_secrets_file(str(OAUTH_FILE), SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")

print(f"\nSaved {TOKEN_FILE}")
print("Copy its full contents into the GitHub secret GMAIL_TOKEN_JSON.")
