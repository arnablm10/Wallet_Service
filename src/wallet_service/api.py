"""HTTP interface for the wallet service."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .service import Wallet, WalletError


class Handler(BaseHTTPRequestHandler):
    wallet = None

    def send_json(self, status, value):
        body = json.dumps(value).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                raise ValueError()
            value = json.loads(self.rfile.read(length))
            if not isinstance(value, dict):
                raise ValueError()
            return value
        except (ValueError, json.JSONDecodeError):
            raise WalletError(400, "Request body must be a JSON object")

    def do_GET(self):
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        try:
            if len(parts) == 3 and parts[0] == "accounts" and parts[2] == "balance":
                return self.send_json(200, self.wallet.balance(parts[1]))
            self.send_json(404, {"error": "Not found"})
        except WalletError as error:
            self.send_json(error.status, {"error": str(error)})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            body = self.read_json()
            key = self.headers.get("Idempotency-Key")
            if path == "/accounts":
                result, status = self.wallet.create_account(), 201
            elif path.startswith("/accounts/") and path.endswith("/deposit"):
                account_id = path.split("/")[2]
                result, status = self.wallet.deposit(account_id, body.get("amount_paise"), key), 200
            elif path == "/transfers":
                result, status = self.wallet.transfer(
                    body.get("from_account_id"), body.get("to_account_id"), body.get("amount_paise"), key
                ), 200
            else:
                return self.send_json(404, {"error": "Not found"})
            self.send_json(status, result)
        except WalletError as error:
            self.send_json(error.status, {"error": str(error)})

    def log_message(self, fmt, *args):
        pass


def serve():
    Handler.wallet = Wallet()
    host = os.environ.get("WALLET_HOST", "127.0.0.1")
    port = int(os.environ.get("WALLET_PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Handler)
    print("Wallet API listening on http://%s:%s" % server.server_address)
    server.serve_forever()


if __name__ == "__main__":
    serve()
