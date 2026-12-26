#!/bin/sh
set -eu

alembic upgrade head
python -m scripts.seed_admin
exec "$@"
