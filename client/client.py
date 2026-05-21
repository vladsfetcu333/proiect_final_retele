import argparse
import json
import socket
import sys


def request_delivery(host, port, sender, recipients, subject, body, timeout):
    payload = {
        "type": "CLIENT_SEND",
        "from": sender,
        "recipients": recipients,
        "subject": subject,
        "body": body,
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"

    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        file_obj = sock.makefile("rwb")
        file_obj.write(data)
        file_obj.flush()
        response_line = file_obj.readline()
        if not response_line:
            raise ConnectionError("Serverul a inchis conexiunea fara raspuns.")
        return json.loads(response_line.decode("utf-8"))


def parse_recipients(values):
    recipients = []
    for value in values:
        recipients.extend(part.strip() for part in value.split(",") if part.strip())
    return recipients


def print_response(response):
    print(json.dumps(response, ensure_ascii=False, indent=2))
    results = response.get("results", [])
    if results:
        print("\nRezumat livrare:")
        for item in results:
            marker = "OK" if item.get("status") == "delivered" else "EROARE"
            print(f"- [{marker}] {item.get('recipient')}: {item.get('detail')}")


def main():
    parser = argparse.ArgumentParser(description="Client simplu pentru livrarea mesajelor.")
    parser.add_argument("--host", default="127.0.0.1", help="Host server initial.")
    parser.add_argument("--port", type=int, default=5001, help="Port server initial.")
    parser.add_argument("--from", dest="sender", default="", help="Emitent optional, ex. ion@alpha.test.")
    parser.add_argument("--to", dest="recipients", action="append", required=True, help="Destinatari, separat prin virgula sau repetat.")
    parser.add_argument("--subject", required=True, help="Subiect mesaj.")
    parser.add_argument("--body", required=True, help="Continut mesaj.")
    parser.add_argument("--timeout", type=float, default=5, help="Timeout conexiune in secunde.")
    args = parser.parse_args()

    recipients = parse_recipients(args.recipients)
    if not recipients:
        print("Trebuie introdus cel putin un destinatar.", file=sys.stderr)
        return 2

    try:
        response = request_delivery(args.host, args.port, args.sender, recipients, args.subject, args.body, args.timeout)
    except (OSError, ConnectionError, json.JSONDecodeError) as exc:
        print(f"Eroare client: {exc}", file=sys.stderr)
        return 1

    print_response(response)
    has_errors = any(item.get("status") != "delivered" for item in response.get("results", []))
    return 1 if has_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
