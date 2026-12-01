#!/bin/sh
# Rebuild the demo database before a browser test run (development only).
set -e
cd "${BACKEND_DIR:-../backend}"
DB=${FCV_DB_NAME:-fcvisit}
psql -h localhost -U postgres -q -c "drop database if exists $DB with (force)" -c "create database $DB"
alembic upgrade head
python -m app.seed --demo > /dev/null
echo "Demo database ready."
