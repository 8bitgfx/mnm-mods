# Compose

`compose .` reads the file as Docker itself does, explains the start order, and compares it with what runs. It starts nothing.

```yaml
services:
  api:
    build: .
    ports: ["127.0.0.1:8000:8000"]      # without 127.0.0.1 the whole network reaches it
    environment:
      DATABASE_URL: postgres://app:${DB_PASSWORD:?set it in .env}@db:5432/app   # "db", not localhost
    depends_on:
      db: { condition: service_healthy }  # started is not ready
    init: true                             # passes on the stop signal
    restart: unless-stopped
    mem_limit: 512m
  db:
    image: postgres:18.7-alpine
    environment: { POSTGRES_USER: app, POSTGRES_PASSWORD: "${DB_PASSWORD:?}" }
    volumes: ["db:/var/lib/postgresql"]
    healthcheck:
      test: ["CMD", "pg_isready", "-U", "app", "-h", "127.0.0.1"]
      interval: 5s
      retries: 10
      start_period: 30s
volumes: { db: {} }
```

- Postgres 18 and later keep data under `/var/lib/postgresql`; before that it was `/var/lib/postgresql/data`. The wrong one loses the data with the container.
- "CHANGED": what runs is not what the file says. `docker compose up -d` makes them equal and restarts those services: ask the user first.
- A job that has to end first (migrations): `condition: service_completed_successfully`.
- `docker compose down` keeps named volumes. `down -v` deletes the data: never without the user's own words.
- Privileged or the Docker socket: only with the reason in a comment right above it, or MnM's check refuses the work.
