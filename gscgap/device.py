"""Device authorization flow (OAuth2) — stdlib only.

Implements https://developers.google.com/identity/protocols/oauth2/limited-input-device
Prints a verification URL and code, then polls until the user approves.
"""

import json
import time
import urllib.error
import urllib.parse
import urllib.request

from .auth import CLIENT_ID, CLIENT_SECRET, SCOPES


class DeviceFlowError(Exception):
    pass


def start():
    if not CLIENT_ID or not CLIENT_SECRET:
        raise DeviceFlowError(
            "OAuth credentials not configured. Create a desktop OAuth client "
            "at https://console.cloud.google.com/apis/credentials and export "
            "GSCGAP_CLIENT_ID and GSCGAP_CLIENT_SECRET.")
    body = urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "scope": " ".join(SCOPES),
    }).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/device/code",
                                 data=body,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def poll(code, max_wait=900):
    """Poll for the user's approval. `code` is the device/code response dict."""
    interval = int(code.get("interval", 5))
    deadline = time.monotonic() + max_wait
    body = urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "device_code": code["device_code"],
        "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
    }).encode()
    while time.monotonic() < deadline:
        time.sleep(interval)
        req = urllib.request.Request("https://oauth2.googleapis.com/token",
                                     data=body,
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            err = json.loads(e.read().decode(errors="replace"))
            err_code = err.get("error", "")
            if err_code == "authorization_pending":
                continue
            if err_code == "slow_down":
                interval += 5
                continue
            if err_code == "access_denied":
                raise DeviceFlowError("Authorization denied by user.")
            if err_code == "expired_token":
                raise DeviceFlowError("Code expired — run `gscgap login` again.")
            raise DeviceFlowError("OAuth error: %s" % err_code)
    raise DeviceFlowError("Timed out waiting for authorization.")
