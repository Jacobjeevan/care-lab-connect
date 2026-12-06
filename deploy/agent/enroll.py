"""Issue a gateway's single-use credential from the standalone Lab Connect manager API."""

import argparse
import getpass
import http.cookiejar
import ipaddress
import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def require_origin(url):
    parsed = urlsplit(url)
    host = parsed.hostname
    if (
        not host
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ValueError(
            "Supply the standalone server origin, for example https://lab.example.org"
        )
    if parsed.scheme == "https":
        return f"https://{parsed.netloc}"
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host.lower() == "localhost"
    if parsed.scheme == "http" and loopback:
        return f"http://{parsed.netloc}"
    raise ValueError("Use HTTPS for the standalone Lab Connect server")


def create_credential(origin, username, password, gateway_name, ca_file=None):
    tls = ssl.create_default_context()
    if ca_file:
        tls.load_verify_locations(cafile=ca_file)
    client = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        urllib.request.HTTPSHandler(context=tls),
        NoRedirect(),
    )
    base = origin + "/api/labconnect/v1/"

    def request(route, payload=None, csrf_token=None):
        headers = {"Accept": "application/json"}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers.update(
                {
                    "Content-Type": "application/json",
                    "Origin": origin,
                    "X-CSRFToken": csrf_token,
                }
            )
        req = urllib.request.Request(base + route, data=body, headers=headers)
        try:
            with client.open(req, timeout=15) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(
                f"Lab Connect refused {route} (HTTP {exc.code})"
            ) from None

    boot = request("auth/session/")
    session = request(
        "auth/login/", {"username": username, "password": password}, boot["csrf_token"]
    )
    if not session.get("permissions", {}).get("manage"):
        raise ValueError("A manager for this facility must issue gateway credentials")
    facility = str(UUID(session["facility_id"]))
    return request(
        f"facilities/{facility}/enroll/", {"name": gateway_name}, session["csrf_token"]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True, help="standalone Lab Connect origin")
    parser.add_argument(
        "--username", required=True, help="standalone facility manager account"
    )
    parser.add_argument("--name", required=True, help="new gateway name")
    parser.add_argument(
        "--output", required=True, type=Path, help="new file in a private directory"
    )
    parser.add_argument(
        "--ca-file", type=Path, help="additional trusted CA in PEM format"
    )
    parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="read manager password from standard input",
    )
    args = parser.parse_args()
    try:
        origin = require_origin(args.server)
        password = (
            sys.stdin.readline().rstrip("\r\n")
            if args.password_stdin
            else getpass.getpass("Lab Connect password: ")
        )
        if not password:
            raise ValueError("Enter the standalone manager password")
        # Reserve the destination before issuing the secret. Never overwrite a prior code.
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as output:
                issued = create_credential(
                    origin, args.username, password, args.name, args.ca_file
                )
                code = issued["credential"]
                if not isinstance(code, str) or not code:
                    raise ValueError("Server returned an invalid enrollment credential")
                output.write(code + "\n")
                output.flush()
                os.fsync(output.fileno())
        except BaseException:
            args.output.unlink(missing_ok=True)
            raise
    except (KeyError, ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f"Enrollment failed: {exc}\n")
    print(
        f"Gateway {issued['gateway_id']}. Credential in {args.output} is valid until {issued['expires_at']}."
    )


if __name__ == "__main__":
    main()
