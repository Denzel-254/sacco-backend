#!/usr/bin/env bash
# One-shot dev environment setup. Safe to re-run.
set -e

cd "$(dirname "$0")/.."

echo "▶ Starting containers..."
docker compose up -d --build

echo "▶ Waiting for Postgres..."
until docker compose exec -T db pg_isready -U sacco -d sacco > /dev/null 2>&1; do
  echo "  waiting..."
  sleep 2
done

echo "▶ Applying migrations..."
docker compose exec -T api alembic upgrade head

echo "▶ Seeding admin (idempotent)..."
docker compose exec -T \
  -e ADMIN_EMAIL="${ADMIN_EMAIL:-owner@sacco.co.ke}" \
  -e ADMIN_PASSWORD="${ADMIN_PASSWORD:-ChangeMe123!}" \
  -e ADMIN_NAME="${ADMIN_NAME:-SACCO Owner}" \
  api python -m scripts.seed_admin

echo "▶ Verifying..."
docker compose exec -T db psql -U sacco -d sacco -c "SELECT email, role FROM users;"

echo ""
echo "✅ Dev environment ready."
echo ""
echo "   Login: ${ADMIN_EMAIL:-owner@sacco.co.ke} / ${ADMIN_PASSWORD:-ChangeMe123!}"
