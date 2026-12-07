"""Serve the separate, unmodified CARE staff website in the loopback synthetic lab."""

import http.client
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


class StaffWebsite(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def serve(self):
        path = unquote(urlsplit(self.path).path)
        if path.startswith("/api/"):
            self.forward_api()
            return
        if self.command not in {"GET", "HEAD"}:
            self.send_error(405)
            return
        root = Path(self.directory)
        target = (root / path.lstrip("/")).resolve()
        if path.startswith("/plugs/") or not target.is_relative_to(root):
            self.send_error(404)
            return
        if not target.is_file():
            if target.suffix:
                self.send_error(404)
                return
            self.path = "/index.html"
        if self.command == "HEAD":
            super().do_HEAD()
        else:
            super().do_GET()

    def forward_api(self):
        connection = http.client.HTTPConnection("127.0.0.1", 9000, timeout=30)
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else None
            headers = {
                k: v
                for k, v in self.headers.items()
                if k.lower() not in {"host", "connection", "transfer-encoding"}
            }
            connection.request(self.command, self.path, body, headers)
            response = connection.getresponse()
            content = response.read()
            self.send_response(response.status)
            for name, value in response.getheaders():
                if name.lower() not in {
                    "connection",
                    "transfer-encoding",
                    "content-length",
                }:
                    self.send_header(name, value)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(content)
        except (OSError, http.client.HTTPException):
            self.send_error(502)
        finally:
            connection.close()

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = serve


if __name__ == "__main__":
    from functools import partial

    build = (Path(os.environ["CARE_FE_SRC"]) / "build").resolve()
    if (
        os.environ.get("LABCONNECT_DEMO", "").lower() != "true"
        or not (build / "index.html").is_file()
    ):
        raise SystemExit(
            "Build the synthetic stock CARE staff website with make stock."
        )
    ThreadingHTTPServer(
        ("127.0.0.1", 3001), partial(StaffWebsite, directory=build)
    ).serve_forever()
