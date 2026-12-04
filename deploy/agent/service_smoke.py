"""Run on a disposable native CI VM with an unused CareLabConnect service name."""

import argparse
import hashlib
import json
import platform
import secrets
import ssl
import subprocess
import tempfile
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent


class SmokeServer(ThreadingHTTPServer):
    secret: str
    token: str
    gateway: str
    enrolled: bool
    called: threading.Event


class Gateway(BaseHTTPRequestHandler):
    server: SmokeServer

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        route = self.path.split("/")[-2]
        if route == "enroll" and body.get("credential") == self.server.secret:
            if self.server.enrolled:
                self.send_error(409)
                return
            self.server.enrolled = True
            reply = {
                "gateway_id": self.server.gateway,
                "token": self.server.token,
                "contract_version": 1,
            }
        elif self.headers.get("Authorization") != "Bearer " + self.server.token:
            self.send_error(403)
            return
        elif route == "config":
            self.server.called.set()
            reply = {"devices": [], "contract_version": 1}
        else:
            self.send_error(404)
            return
        data = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def command(*args):
    subprocess.run([str(a) for a in args], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    opts = parser.parse_args()
    linux = platform.system() == "Linux"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        cert, key = work / "ca.pem", work / "server-key.pem"
        command(
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=synthetic-edge-smoke",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            key,
            "-out",
            cert,
        )
        server = SmokeServer(("127.0.0.1", 0), Gateway)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        server.secret = secrets.token_urlsafe()
        server.token = secrets.token_urlsafe()
        server.gateway = str(uuid.uuid4())
        server.enrolled = False
        server.called = threading.Event()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        enroll = work / "enrollment"
        enroll.write_text(server.secret, encoding="ascii")
        url = f"https://127.0.0.1:{server.server_port}/api/labconnect/v1/edge/"
        if linux:
            command(
                "sudo", "-n", HERE / "install-linux.sh", opts.binary, url, enroll, cert
            )
        else:
            command(
                "pwsh",
                "-File",
                HERE / "install-windows.ps1",
                "-Binary",
                opts.binary,
                "-Server",
                url,
                "-EnrollmentFile",
                enroll,
                "-CaFile",
                cert,
            )
        try:
            if not server.called.wait(30):
                raise RuntimeError(
                    "native service did not fetch configuration over verified TLS"
                )
            if linux:
                command("sudo", "-n", "systemctl", "stop", "care-labconnect")
            else:
                command("pwsh", "-Command", "Stop-Service CareLabConnect")
            server.called.clear()
            if linux:
                command("sudo", "-n", "systemctl", "start", "care-labconnect")
            else:
                command("pwsh", "-Command", "Start-Service CareLabConnect")
            if not server.called.wait(30):
                raise RuntimeError("native service did not reuse its saved credential")
        finally:
            if linux:
                command("sudo", "-n", "systemctl", "stop", "care-labconnect")
            else:
                command("pwsh", "-Command", "Stop-Service CareLabConnect")
            server.shutdown()
            server.server_close()
        print(
            json.dumps(
                {
                    "platform": platform.system(),
                    "enrollment": "pass",
                    "config_tls": "pass",
                    "stop_start": "pass",
                    "sha256": hashlib.sha256(opts.binary.read_bytes()).hexdigest(),
                }
            )
        )


if __name__ == "__main__":
    main()
