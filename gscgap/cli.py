"""gscgap CLI — find the content your site is missing.

Commands:
  gscgap login                Authorize this machine with Google
  gscgap logout               Remove saved credentials
  gscgap sites                List properties your account can read
  gscgap gap <property>       Find content gaps (default command)
  gscgap report <property>    Write an HTML report to ./gscgap-report.html
  gscgap export <property>    Write the raw opportunities to ./gscgap-export.json
"""

import argparse
import datetime
import json
import os
import sys

from . import __version__
from . import auth as auth_mod
from . import gaps as gaps_mod
from .gsc import GscClient, GscError
from .report import render_html

USAGE = "usage: gscgap [-h] {login,logout,sites,gap,report,export,auth:login} ..."


class AuthRequired(GscError):
    pass


def _client_or_login():
    # Priority: service account (server-to-server) > saved OAuth token.
    sa_path = os.environ.get("GSCGAP_SERVICE_ACCOUNT")
    if sa_path:
        if not os.path.exists(sa_path):
            raise AuthRequired(
                "GSCGAP_SERVICE_ACCOUNT set but file not found: %s" % sa_path)
        try:
            return GscClient(auth_mod.service_account_token(sa_path))
        except RuntimeError as e:
            raise AuthRequired(str(e)) from e
    tokens = auth_mod.load()
    token = tokens.get("access_token")
    if not token:
        raise AuthRequired(
            "Not authenticated. Run `gscgap login` first "
            "(one-time, opens a browser), or set GSCGAP_SERVICE_ACCOUNT "
            "to a Google service-account JSON key.")
    return GscClient(token)


def _handle_gsc_error(fn):
    """Run a GSC call; on 401 refresh the token once and retry."""
    try:
        return fn()
    except GscError as e:
        if "auth expired" not in str(e):
            raise
        tokens = auth_mod.load()
        refresh_token = tokens.get("refresh_token")
        if not refresh_token:
            raise AuthRequired(
                "Session expired with no refresh token — run `gscgap login`.")
        new_token = auth_mod.refresh(refresh_token)
        tokens["access_token"] = new_token
        auth_mod.save(tokens)
        return fn()


def cmd_login(args):
    """Device authorization flow — prints a URL + code, waits for approval."""
    try:
        import urllib.parse
        import urllib.request
    except ImportError:
        pass

    from . import device

    code = device.start()
    url = ("https://www.google.com/device?user_code=" + code["user_code"])
    print("1. Open this URL in your browser (any device):")
    print()
    print("   " + url)
    print()
    print("2. Enter this code:", code["user_code"])
    print("   (expires in %d minutes)" % (code.get("expires_in", 600) // 60))
    print()
    print("Waiting for authorization...")
    tokens = device.poll(code)
    auth_mod.save(tokens)
    print("✓ Authorized. Tokens saved to %s" % auth_mod.TOKEN_FILE)


def cmd_logout(args):
    auth_mod.delete()
    print("Logged out.")


def cmd_sites(args):
    client = _client_or_login()
    entries = _handle_gsc_error(client.sites)
    if not entries:
        print("No properties. Grant your account access in Google Search "
              "Console, then re-run.")
        return
    print("Properties (%d):" % len(entries))
    for e in sorted(entries, key=lambda x: x.get("siteUrl", "")):
        level = e.get("permissionLevel", "?")
        print("  %-10s %s" % (level, e.get("siteUrl")))


def _resolve_property(client, prop):
    entries = _handle_gsc_error(client.sites)
    if not entries:
        raise GscError(
            "Your account has no Search Console properties. Add it as a user "
            "on the property you want to analyze, then retry.")
    urls = [e["siteUrl"] for e in entries if e.get("siteUrl")]
    if prop in urls:
        return prop
    for url in urls:
        if url.strip("/") == prop.strip("/"):
            return url
    print("Property '%s' not found. Choose one:" % prop)
    for url in sorted(urls):
        print("  " + url)
    raise SystemExit(1)


def _fetch_gaps(client, prop, days, min_impressions, min_position,
                max_position, group, limit):
    start = datetime.date.today() - datetime.timedelta(days=days)
    end = datetime.date.today()
    rows = _handle_gsc_error(
        lambda: client.search_analytics(prop, start, end, "query"))
    gaps = gaps_mod.find_gaps(
        rows, min_impressions=min_impressions,
        min_position=min_position, max_position=max_position)
    if group:
        gaps = gaps_mod.group_variants(gaps)
    return gaps_mod.top_gaps(gaps, limit)


def cmd_gap(args):
    client = _client_or_login()
    prop = _resolve_property(client, args.property)
    gaps = _fetch_gaps(
        client, prop, args.days, args.min_impressions, args.min_position,
        args.max_position, not args.no_group, args.limit)
    print_gaps(prop, gaps, args.days)


def cmd_report(args):
    client = _client_or_login()
    prop = _resolve_property(client, args.property)
    gaps = _fetch_gaps(
        client, prop, args.days, args.min_impressions, args.min_position,
        args.max_position, not args.no_group, args.limit)
    html = render_html(prop, gaps, args.days, __version__)
    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(html)
    print("Report written to %s (%d opportunities)" % (args.output, len(gaps)))


def cmd_export(args):
    client = _client_or_login()
    prop = _resolve_property(client, args.property)
    gaps = _fetch_gaps(
        client, prop, args.days, args.min_impressions, args.min_position,
        args.max_position, not args.no_group, args.limit)
    payload = {
        "property": prop,
        "days": args.days,
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "count": len(gaps),
        "opportunities": gaps,
    }
    with open(args.output, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    print("Export written to %s (%d opportunities)" % (args.output, len(gaps)))


def print_gaps(prop, gaps, days):
    print("# Content opportunities — %s (last %dd)" % (prop, days))
    print("# People searched for these %d times, saw your site, and never "
          "clicked." % sum(g["impressions"] for g in gaps))
    print()
    if not gaps:
        print("No gaps in the default band (position 5-15, 50+ impressions).")
        print("Try a wider band: --min-position 5 --max-position 30, or lower "
              "--min-impressions.")
        return
    for i, g in enumerate(gaps, 1):
        extra = "  (+%d variant)" % (g["variants"] - 1) if g.get("variants", 1) > 1 else ""
        print("%2d. %-55s %6d impr  pos %5.1f%s"
              % (i, g["query"][:55], g["impressions"], g["position"], extra))


def build_parser():
    p = argparse.ArgumentParser(
        prog="gscgap", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version",
                   version="gscgap " + __version__)
    sub = p.add_subparsers(dest="command", metavar="{login,logout,sites,gap,report,export}")

    sub.add_parser("login", help="Authorize this machine with Google")
    sub.add_parser("logout", help="Remove saved credentials")
    sub.add_parser("auth:login", help="Alias for `login`")
    sub.add_parser("sites", help="List properties your account can read")

    def add_gap_args(sp):
        sp.add_argument("property", help="Search Console property, e.g. sc-domain:example.com or https://example.com/")
        sp.add_argument("--days", type=int, default=90, help="Lookback window (default 90)")
        sp.add_argument("--min-impressions", type=int, default=50, help="Minimum impressions (default 50)")
        sp.add_argument("--min-position", type=float, default=5.0, help="Best position to consider (default 5)")
        sp.add_argument("--max-position", type=float, default=15.0, help="Worst position to consider (default 15)")
        sp.add_argument("--no-group", action="store_true", help="Don't merge query variants")
        sp.add_argument("--limit", type=int, default=15, help="Max opportunities (default 15)")

    for name in ("gap", "report", "export"):
        sp = sub.add_parser(name, help=("Find content gaps" if name == "gap"
                                        else ("Write HTML report" if name == "report"
                                              else "Export raw JSON")))
        add_gap_args(sp)
        if name == "report":
            sp.add_argument("--output", default="gscgap-report.html")
        if name == "export":
            sp.add_argument("--output", default="gscgap-export.json")

    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    cmd = args.command
    if cmd in (None, "gap"):
        if cmd is None:
            print(USAGE)
            print("Run `gscgap <command> --help` for details.")
            return
        cmd_gap(args)
        return
    handlers = {
        "login": cmd_login,
        "auth:login": cmd_login,
        "logout": cmd_logout,
        "sites": cmd_sites,
        "report": cmd_report,
        "export": cmd_export,
    }
    handler = handlers.get(cmd)
    if handler is None:
        print(USAGE)
        return
    try:
        handler(args)
    except AuthRequired as e:
        print("✗ " + str(e))
        sys.exit(2)
    except GscError as e:
        print("✗ " + str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
