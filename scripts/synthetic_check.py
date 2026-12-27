#!/usr/bin/env python3
"""Synthetic check for the deployed Hermes inference gateway.

What it checks (a real user capability, not a homepage ping):
- the gateway (port 9119) answers and its auth gate is intact:
  HTTP 302 redirecting to /login
- the dashboard (port 9120) answers with its public login shell:
  HTTP 200 carrying the exact "<title>Hermes</title>" marker, never a
  bare 200. Verified 2026-12-27: the webapp listens on loopback only,
  the hosting proxy exposes that shell, and every data API behind it
  answers 401 unauthenticated, so the shell is a login page, not an
  unauthenticated interface.

Transient failures are retried: network errors, HTTP 409 (the hosting
platform's machine cooldown) and HTTP 5xx get up to 3 attempts with a
short backoff. A 409 is reported as "cooldown" and is never a pass:
after the last attempt it still fails the check. Assertion mismatches
(any other status, or a redirect that does not go to /login) fail
immediately without retry, so a real regression is never masked.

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
import time
import urllib.parse

# (name, url, expected status, required body marker or None)
CHECKS = [
    ("gateway", "https://9119-agqy3wtbcjfymh75rvqw5wz3dq.instabox.tech/", 302, None),
    ("dashboard", "https://9120-agqy3wtbcjfymh75rvqw5wz3dq.instabox.tech/", 200,
     "<title>Hermes</title>"),
]

MAX_ATTEMPTS = 3
BACKOFF_SECONDS = (1, 3)  # waited before attempts 2 and 3


def fetch(url, timeout=15):
    """One GET, no redirect following. Returns (status, location, body)."""
    parts = urllib.parse.urlparse(url)
    conn = http.client.HTTPSConnection(parts.hostname, timeout=timeout)
    try:
        conn.request("GET", parts.path or "/")
        resp = conn.getresponse()
        status = resp.status
        location = resp.getheader("Location") or ""
        body = resp.read(65536).decode("utf-8", "replace")
        return status, location, body
    finally:
        conn.close()


def evaluate(status, location, expect, body="", marker=None):
    if expect == 302:
        return status == 302 and location.startswith("/login")
    if status != expect:
        return False
    # A 200 is only a pass with its exact content marker, never bare.
    return marker is None or marker in body


def is_retryable_status(status):
    """409 = platform cooldown (transient), 5xx = transient server error."""
    return status == 409 or status >= 500


def describe(status):
    if status == 409:
        return "HTTP 409 (cooldown)"
    return f"HTTP {status}"


def check(name, url, expect, marker=None, fetch_fn=fetch, sleep_fn=time.sleep, out=print):
    """Check one target with retries on transient failures only."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        last = attempt == MAX_ATTEMPTS
        try:
            result = fetch_fn(url)
            status, location = result[0], result[1]
            body = result[2] if len(result) > 2 else ""
        except (OSError, http.client.HTTPException) as exc:
            reason = f"network error: {type(exc).__name__}: {exc}"
            if last:
                out(f"{name}: {url} -> {reason} "
                    f"(attempt {attempt}/{MAX_ATTEMPTS}) [FAIL]")
                return False
            out(f"{name}: {url} -> {reason} "
                f"(attempt {attempt}/{MAX_ATTEMPTS}, retrying)")
            sleep_fn(BACKOFF_SECONDS[attempt - 1])
            continue

        ok = evaluate(status, location, expect, body, marker)
        if ok:
            out(f"{name}: {url} -> {describe(status)} "
                f"Location: {location or '-'} [PASS]")
            return True
        if is_retryable_status(status) and not last:
            out(f"{name}: {url} -> {describe(status)} "
                f"Location: {location or '-'} "
                f"(attempt {attempt}/{MAX_ATTEMPTS}, retrying)")
            sleep_fn(BACKOFF_SECONDS[attempt - 1])
            continue
        out(f"{name}: {url} -> {describe(status)} "
            f"Location: {location or '-'} [FAIL]")
        return False
    return False  # unreachable: the loop always returns


def main():
    deliberate_failure = "--expect-200" in sys.argv
    results = []
    for name, url, expect, marker in CHECKS:
        if deliberate_failure and name == "gateway":
            expect, marker = 200, None
        results.append(check(name, url, expect, marker))
    print("SYNTHETIC CHECK: " + ("PASS" if all(results) else "FAIL"))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
