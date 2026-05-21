import json
import os
import re
import socket
import socketserver
import uuid
from datetime import datetime, timezone
from pathlib import Path


MAX_LINE_BYTES = 1024 * 1024
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+$")
SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9_.-]")


def utc_now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def split_email(address):
    if not isinstance(address, str) or not EMAIL_RE.match(address):
        raise ValueError(f"Adresa invalida: {address!r}")
    username, domain = address.rsplit("@", 1)
    if not username or not domain:
        raise ValueError(f"Adresa invalida: {address!r}")
    return username, domain.lower()


def safe_filename_part(value):
    cleaned = SAFE_NAME_RE.sub("_", value.strip())
    return cleaned[:80] or "unknown"


def read_json_line(file_obj):
    line = file_obj.readline(MAX_LINE_BYTES + 1)
    if not line:
        raise ConnectionError("Conexiunea a fost inchisa inainte de primirea cererii.")
    if len(line) > MAX_LINE_BYTES:
        raise ValueError("Mesaj prea mare.")
    try:
        return json.loads(line.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON invalid: {exc.msg}") from exc


def write_json_line(file_obj, payload):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"
    file_obj.write(data)
    file_obj.flush()


class MessageServer:
    def __init__(self):
        self.domain = os.environ.get("DOMAIN", "alpha.test").lower()
        self.host = os.environ.get("HOST", "0.0.0.0")
        self.port = int(os.environ.get("PORT", "5000"))
        self.mailbox_dir = Path(os.environ.get("MAILBOX_DIR", "mailboxes"))
        self.connect_timeout = float(os.environ.get("CONNECT_TIMEOUT", "3"))
        self.routes = self._load_routes(os.environ.get("ROUTES", "{}"))

    def _load_routes(self, raw_routes):
        try:
            parsed = json.loads(raw_routes)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"ROUTES trebuie sa fie JSON valid: {exc}") from exc

        routes = {}
        for domain, target in parsed.items():
            host, port = self._parse_target(target)
            routes[domain.lower()] = (host, port)
        return routes

    @staticmethod
    def _parse_target(target):
        if isinstance(target, str) and ":" in target:
            host, port_text = target.rsplit(":", 1)
            return host, int(port_text)
        if isinstance(target, dict) and "host" in target and "port" in target:
            return str(target["host"]), int(target["port"])
        raise ValueError(f"Ruta invalida: {target!r}")

    def serve_forever(self):
        handler = self._build_handler()
        with ThreadedTcpServer((self.host, self.port), handler) as tcp_server:
            tcp_server.app = self
            print(
                f"[{self.domain}] asculta pe {self.host}:{self.port}; "
                f"rute: {', '.join(sorted(self.routes)) or 'niciuna'}",
                flush=True,
            )
            tcp_server.serve_forever()

    def _build_handler(self):
        class RequestHandler(socketserver.StreamRequestHandler):
            def setup(self):
                super().setup()
                self.request.settimeout(10)

            def handle(self):
                app = self.server.app
                try:
                    request = read_json_line(self.rfile)
                    response = app.handle_request(request)
                except Exception as exc:
                    response = {"ok": False, "error": type(exc).__name__, "detail": str(exc)}
                write_json_line(self.wfile, response)

        return RequestHandler

    def handle_request(self, request):
        request_type = request.get("type")
        if request_type == "CLIENT_SEND":
            return self.handle_client_send(request)
        if request_type == "SERVER_DELIVER":
            return self.handle_server_deliver(request)
        return {"ok": False, "error": "unknown_request_type", "detail": f"Tip necunoscut: {request_type!r}"}

    def handle_client_send(self, request):
        message = self._normalize_message(request, require_single_recipient=False)
        results = []
        for recipient in message["recipients"]:
            results.append(self.deliver_for_recipient(message, recipient))
        return {"ok": True, "server": self.domain, "results": results}

    def handle_server_deliver(self, request):
        message = self._normalize_message(request, require_single_recipient=True)
        recipient = message["recipients"][0]
        try:
            username, recipient_domain = split_email(recipient)
        except ValueError as exc:
            return self.delivery_error(recipient, "invalid_recipient", str(exc))

        if recipient_domain != self.domain:
            return self.delivery_error(
                recipient,
                "domain_not_handled",
                f"Serverul {self.domain} nu gestioneaza domeniul {recipient_domain}.",
            )

        saved_path = self.save_message(username, recipient, message, source="server")
        return {
            "ok": True,
            "result": {
                "recipient": recipient,
                "status": "delivered",
                "detail": f"Salvat pe serverul {self.domain}.",
                "mailbox_path": saved_path,
            },
        }

    def _normalize_message(self, request, require_single_recipient):
        recipients = request.get("recipients")
        if recipients is None and request.get("recipient") is not None:
            recipients = [request.get("recipient")]
        if not isinstance(recipients, list) or not recipients:
            raise ValueError("Campul recipients trebuie sa fie o lista nevida.")
        if require_single_recipient and len(recipients) != 1:
            raise ValueError("SERVER_DELIVER accepta exact un destinatar.")

        normalized_recipients = []
        for recipient in recipients:
            _, domain = split_email(recipient)
            normalized_recipients.append(f"{recipient.rsplit('@', 1)[0]}@{domain}")

        sender = request.get("from") or ""
        if sender:
            split_email(sender)

        subject = request.get("subject")
        body = request.get("body")
        if not isinstance(subject, str) or not subject.strip():
            raise ValueError("Campul subject este obligatoriu.")
        if not isinstance(body, str) or not body.strip():
            raise ValueError("Campul body este obligatoriu.")

        return {
            "trace_id": request.get("trace_id") or str(uuid.uuid4()),
            "from": sender,
            "recipients": normalized_recipients,
            "subject": subject.strip(),
            "body": body,
            "received_at": request.get("received_at") or utc_now_iso(),
        }

    def deliver_for_recipient(self, message, recipient):
        try:
            username, domain = split_email(recipient)
        except ValueError as exc:
            return self.delivery_error(recipient, "invalid_recipient", str(exc))["result"]

        if domain == self.domain:
            saved_path = self.save_message(username, recipient, message, source="client")
            return {
                "recipient": recipient,
                "status": "delivered",
                "detail": f"Livrare locala pe {self.domain}.",
                "mailbox_path": saved_path,
            }

        if domain not in self.routes:
            return {
                "recipient": recipient,
                "status": "error",
                "error": "unknown_domain",
                "detail": f"Nu exista ruta configurata pentru domeniul {domain}.",
            }

        host, port = self.routes[domain]
        return self.forward_to_server(host, port, domain, message, recipient)

    def forward_to_server(self, host, port, domain, message, recipient):
        payload = {
            "type": "SERVER_DELIVER",
            "trace_id": message["trace_id"],
            "from": message["from"],
            "recipient": recipient,
            "subject": message["subject"],
            "body": message["body"],
            "received_at": message["received_at"],
        }
        try:
            with socket.create_connection((host, port), timeout=self.connect_timeout) as sock:
                sock.settimeout(self.connect_timeout)
                file_obj = sock.makefile("rwb")
                write_json_line(file_obj, payload)
                response = read_json_line(file_obj)
        except (OSError, ConnectionError, TimeoutError) as exc:
            return {
                "recipient": recipient,
                "status": "error",
                "error": "destination_unavailable",
                "detail": f"Serverul pentru {domain} nu raspunde ({host}:{port}): {exc}",
            }

        if response.get("ok") and isinstance(response.get("result"), dict):
            result = response["result"]
            result["detail"] = f"Rutare prin {self.domain} catre {domain}: {result.get('detail', '')}"
            return result

        return {
            "recipient": recipient,
            "status": "error",
            "error": response.get("error", "delivery_failed"),
            "detail": response.get("detail", "Serverul destinatie a refuzat mesajul."),
        }

    def save_message(self, username, recipient, message, source):
        mailbox = self.mailbox_dir / safe_filename_part(username)
        mailbox.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        filename = f"{timestamp}_{safe_filename_part(message['trace_id'])}.json"
        path = mailbox / filename
        persisted = {
            "trace_id": message["trace_id"],
            "stored_at": utc_now_iso(),
            "stored_by_domain": self.domain,
            "source": source,
            "from": message["from"],
            "to": recipient,
            "subject": message["subject"],
            "body": message["body"],
        }
        path.write_text(json.dumps(persisted, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)

    @staticmethod
    def delivery_error(recipient, code, detail):
        return {"ok": False, "result": {"recipient": recipient, "status": "error", "error": code, "detail": detail}}


class ThreadedTcpServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    MessageServer().serve_forever()
