"""OAuth2 token storage for gscgap.

Tokens are stored in a local JSON file (default: ~/.gscgap/tokens.json) with
0600 permissions. Tokens never leave the machine and are never logged.
"""

import json
import os
import sys

TOKEN_DIR = os.path.join(os.path.expanduser("~"), ".gscgap")
TOKEN_FILE = os.path.join(TOKEN_DIR, "tokens.json")

SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]

# OAuth client credentials. Create your own OAuth client ID at
# https://console.cloud.google.com/apis/credentials and export these two
# variables. The device flow does NOT require a redirect URI.
CLIENT_ID = os.environ.get("GSCGAP_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("GSCGAP_CLIENT_SECRET", "")


def _ensure_dir():
    os.makedirs(TOKEN_DIR, mode=0o700, exist_ok=True)


def load():
    if os.path.exists(TOKEN_FILE):
        try:
            with open(TOKEN_FILE, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save(data):
    _ensure_dir()
    tmp = TOKEN_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.chmod(tmp, 0o600)
    os.replace(tmp, TOKEN_FILE)


def delete():
    if os.path.exists(TOKEN_FILE):
        os.remove(TOKEN_FILE)


def refresh(refresh_token):
    """Exchange a refresh token for a fresh access token."""
    import urllib.parse
    import urllib.request

    body = urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token", data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req) as resp:
        payload = json.loads(resp.read().decode())
    return payload["access_token"]


def service_account_token(creds_path):
    """Exchange a Google service account JSON key for an access token.

    Used when GSCGAP_SERVICE_ACCOUNT is set (server-to-server auth — works
    without any user login). Requires the `google-auth` package, which is
    optional; the device-flow path stays pure stdlib.
    """
    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account
    except ImportError:
        raise RuntimeError(
            "Service-account auth needs google-auth:\n"
            "    pip install google-auth")
    creds = service_account.Credentials.from_service_account_file(
        creds_path, scopes=SCOPES)
    creds.refresh(Request())
    return creds.token
