# Protocol de comunicare

Aplicatia foloseste TCP sockets si mesaje JSON terminate cu newline (`\n`). O conexiune transporta o singura cerere si un singur raspuns, apoi se inchide.

## Client -> Server: CLIENT_SEND

```json
{
  "type": "CLIENT_SEND",
  "from": "student@alpha.test",
  "recipients": ["ana@alpha.test", "bogdan@beta.test"],
  "subject": "Salut",
  "body": "Mesaj de test"
}
```

Campuri:

- `from`: optional; daca exista, trebuie sa fie adresa de forma `user@domeniu`.
- `recipients`: lista nevida de adrese.
- `subject`: text nevid.
- `body`: text nevid.

Raspuns:

```json
{
  "ok": true,
  "server": "alpha.test",
  "results": [
    {
      "recipient": "ana@alpha.test",
      "status": "delivered",
      "detail": "Livrare locala pe alpha.test.",
      "mailbox_path": "/data/mailboxes/ana/..."
    },
    {
      "recipient": "bogdan@beta.test",
      "status": "delivered",
      "detail": "Rutare prin alpha.test catre beta.test: Salvat pe serverul beta.test.",
      "mailbox_path": "/data/mailboxes/bogdan/..."
    }
  ]
}
```

## Server -> Server: SERVER_DELIVER

Serverul initial trimite cate o cerere pentru fiecare destinatar extern:

```json
{
  "type": "SERVER_DELIVER",
  "trace_id": "uuid",
  "from": "student@alpha.test",
  "recipient": "bogdan@beta.test",
  "subject": "Salut",
  "body": "Mesaj de test",
  "received_at": "2026-05-11T10:00:00+00:00"
}
```

Raspuns pozitiv:

```json
{
  "ok": true,
  "result": {
    "recipient": "bogdan@beta.test",
    "status": "delivered",
    "detail": "Salvat pe serverul beta.test.",
    "mailbox_path": "/data/mailboxes/bogdan/..."
  }
}
```

Raspuns de eroare:

```json
{
  "ok": false,
  "result": {
    "recipient": "cineva@necunoscut.test",
    "status": "error",
    "error": "unknown_domain",
    "detail": "Nu exista ruta configurata pentru domeniul necunoscut.test."
  }
}
```

## Erori tratate

- JSON invalid sau cerere fara newline.
- campuri lipsa sau de tip gresit.
- adrese invalide.
- domeniu necunoscut in mapping.
- server destinatie indisponibil sau timeout.
- conexiune inchisa inainte de raspuns.

Serverul raspunde controlat cu `ok: false` pentru cereri invalide si nu se opreste.
