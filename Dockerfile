FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1

COPY server ./server
COPY client ./client

CMD ["python", "-m", "server.server"]
