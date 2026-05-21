# Livrarea mesajelor intre domenii

Proiect pentru Retele de Calculatoare, tema 26. Aplicatia implementeaza un sistem distribuit simplificat de tip e-mail: clientul trimite mesaje catre un server, iar serverele le livreaza local sau le ruteaza catre serverul responsabil de domeniul destinatarului.

Tehnologii: Python 3, TCP sockets, JSON pe linie, server concurent cu thread-uri, Docker Compose.

## Structura

```text
server/server.py        server TCP concurent
client/client.py        client CLI pentru trimitere mesaje
docker-compose.yml      doua servere: alpha.test si beta.test
PROTOCOL.md             formatul mesajelor si erorilor
data/                   apare dupa rulare; contine mailbox-urile
```

## Pornire servere in Docker

```bash
docker compose up --build
```

Compose porneste doua servere:

- `mail-alpha`, domeniu `alpha.test`, expus local pe portul `5001`.
- `mail-beta`, domeniu `beta.test`, expus local pe portul `5002`.

Mapping-ul de domenii este in `docker-compose.yml` prin variabila `ROUTES`.

## Trimitere mesaj local + extern

Cu serverele pornite, ruleaza clientul intr-un alt terminal:

```bash
python -m client.client --host 127.0.0.1 --port 5001 --from student@alpha.test --to ana@alpha.test,bogdan@beta.test --subject "Salut" --body "Mesaj de test pentru doua domenii."
```

Rezultat asteptat:

- `ana@alpha.test` este salvat local pe serverul `alpha.test`.
- `bogdan@beta.test` este rutat catre `mail-beta` si salvat acolo.
- clientul primeste confirmari separate pentru fiecare destinatar.

Fisierele salvate apar in:

```text
data/alpha/mailboxes/ana/
data/beta/mailboxes/bogdan/
```

## Domeniu necunoscut

```bash
python -m client.client --host 127.0.0.1 --port 5001 --from student@alpha.test --to ana@alpha.test,ion@necunoscut.test --subject "Test eroare" --body "Un destinatar este pe domeniu necunoscut."
```

Rezultat asteptat:

- `ana@alpha.test` este livrat.
- `ion@necunoscut.test` primeste eroare `unknown_domain`.

## Server destinatie indisponibil

Opreste serverul `mail-beta`:

```bash
docker compose stop mail-beta
```

Trimite mesaj catre domeniul `beta.test` prin `mail-alpha`:

```bash
python -m client.client --host 127.0.0.1 --port 5001 --from student@alpha.test --to bogdan@beta.test --subject "Server oprit" --body "Acest mesaj testeaza timeout-ul."
```

Rezultat asteptat: clientul primeste eroare `destination_unavailable`, iar serverul `mail-alpha` ramane pornit.

Pornire la loc:

```bash
docker compose start mail-beta
```

## Rulare client in Docker

Optional, clientul poate fi rulat si in reteaua Docker:

```bash
docker compose --profile tools run --rm client
```

Sau cu argumente custom:

```bash
docker compose --profile tools run --rm client python -m client.client --host mail-alpha --port 5000 --from student@alpha.test --to ana@alpha.test,bogdan@beta.test --subject "Salut" --body "Mesaj din container."
```

## Protocol

Protocolul este documentat in [PROTOCOL.md](PROTOCOL.md). Pe scurt:

- transport TCP;
- JSON terminat cu newline;
- o cerere si un raspuns pe conexiune;
- `CLIENT_SEND` pentru client -> server;
- `SERVER_DELIVER` pentru server -> server;
- raspunsuri per destinatar, cu `delivered` sau `error`.

## Scenariu recomandat pentru prezentare

1. Arata repository-ul si fisierele principale.
2. Porneste serverele cu `docker compose up --build`.
3. Trimite un mesaj catre `ana@alpha.test` si `bogdan@beta.test`.
4. Arata raspunsul clientului si fisierele din `data/alpha/mailboxes/ana/` si `data/beta/mailboxes/bogdan/`.
5. Trimite un mesaj catre `ion@necunoscut.test` si arata eroarea `unknown_domain`.
6. Opreste `mail-beta`, trimite mesaj catre `bogdan@beta.test` si arata eroarea `destination_unavailable`.

## Decizii de implementare

- Serverul este concurent: fiecare conexiune este tratata intr-un thread separat.
- Fiecare destinatar este procesat separat, deci un mesaj poate avea livrari partiale.
- Serverele nu implementeaza SMTP real; protocolul este intentionat simplu si usor de explicat.
- Mesajele sunt persistate ca fisiere JSON in `mailboxes/<username>/`.
- Daca un server extern nu raspunde, eroarea este raportata doar pentru destinatarul afectat.
