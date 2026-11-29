#!/usr/bin/env python3
"""Synthetic check for the deployed Hermes inference gateway.

What it checks (a real user capability, not a homepage ping):
- the gateway (port 9119) answers and its auth gate is intact:
  HTTP 302 redirecting to /login
- the dashboard (port 9120) answers the same way

Usage:
    python3 scripts/synthetic_check.py [--expect-200]

--expect-200 is the deliberate-failure switch: it asserts HTTP 200 where
the gateway really returns 302. It exists only for the temporary
controlled-failure test monitor (Day 20) and must never be used by the
scheduled check.

Exit code: 0 when every assertion passes, 1 otherwise.
"""

import http.client
import sys
import urllib.parse

CHECKS = [
    ("gateway", "https://9119-agqy3wtbcjfymh75rvqw5wz3dq.instabox.tech/"),
    ("dashboard", "https://9120-agqy3wtbcjfymh75rvqw5wz3dq.instabox.tech/"),
]


def check(name, url, expect):
    parts = urllib.parse.urlparse(url)
    conn = http.client.HTTPSConnection(parts.hostname, timeout=15)
    conn.request("GET", parts.path or "/")
    resp = conn.getresponse()
    status = resp.status
    location = resp.getheader("Location") or ""
    resp.read()
    conn.close()
    if expect == 302:
        ok = status == 302 and location.startswith("/login")
    else:
        ok = status == expect
    print(f"{name}: {url} -> HTTP {status} Location: {location or '-'} "
          f"[{'PASS' if ok else 'FAIL'}]")
    return ok


def main():
    expect = 200 if "--expect-200" in sys.argv else 302
    results = [check(name, url, expect) for name, url in CHECKS]
    print("SYNTHETIC CHECK: " + ("PASS" if all(results) else "FAIL"))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
