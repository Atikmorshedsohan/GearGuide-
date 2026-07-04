#!/bin/sh
# Waits for Postgres to accept connections, then runs migrations and the dev server.
set -e

echo "Waiting for database at ${DB_HOST:-db}:${DB_PORT:-5432}..."
until nc -z "${DB_HOST:-db}" "${DB_PORT:-5432}"; do
  sleep 1
done
echo "Database is up."

echo "Applying migrations..."
python manage.py migrate --noinput

if [ "${SEED:-0}" = "1" ]; then
  echo "Seeding devices (idempotent)..."
  python manage.py seed_devices || echo "Seed skipped"
fi

echo "Starting Django dev server on 0.0.0.0:8000..."
exec python manage.py runserver 0.0.0.0:8000
