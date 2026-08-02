"""Google Search Console API client — stdlib only, no third-party deps.

Talks to the legacy webmasters.v3 API which still powers Search Console.
Requires only an OAuth access token.
"""

import json
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://www.googleapis.com/webmasters/v3"


class GscError(Exception):
    pass


class GscClient:
    def __init__(self, access_token):
        self.access_token = access_token
        self._last_request = 0.0

    def _headers(self):
        return {
            "Authorization": "Bearer " + self.access_token,
            "Content-Type": "application/json",
        }

    def _throttle(self):
        """Stay under the Search Console quota (~2.5k queries/day)."""
        wait = 0.4 - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def _request(self, method, path, body=None):
        self._throttle()
        url = BASE + path
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers=self._headers())
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                return json.loads(raw.decode()) if raw else None
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")
            if e.code == 401:
                raise GscError("auth expired — run `gscgap login` again") from e
            if e.code == 403:
                raise GscError(
                    "permission denied for this property (403). Add your "
                    "Google account as a user in Search Console, or use "
                    "`gscgap auth:login` with an account that has access.") from e
            raise GscError(f"HTTP {e.code}: {detail[:300]}") from e
        except urllib.error.URLError as e:
            raise GscError(f"network error: {e.reason}") from e

    # -- endpoints ---------------------------------------------------------

    def sites(self):
        data = self._request("GET", "/sites")
        return data.get("siteEntry", [])

    def search_analytics(self, site, start, end, dim, row_limit=25000):
        body = {
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
            "dimensions": [dim],
            "rowLimit": row_limit,
        }
        url = "/sites/%s/searchAnalytics/query" % urllib.parse.quote(site, safe="")
        data = self._request("POST", url, body=body)
        return data.get("rows", []) if data else []
