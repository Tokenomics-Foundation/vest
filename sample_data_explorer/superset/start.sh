#!/bin/sh
# First start: create the metadata database, the admin user, and the dashboards.
# Later starts keep your edits. After an upgrade, only dashboards you do not have yet are added.
set -eu
umask 077
HERE="$(cd "$(dirname "$0")" && pwd)"
[ -s "$SUPERSET_HOME/secret_key" ] || python -c "import secrets; print(secrets.token_urlsafe(48))" > "$SUPERSET_HOME/secret_key"
export FLASK_APP="superset.app:create_app()" SUPERSET_CONFIG_PATH="${SUPERSET_CONFIG_PATH:-/app/superset_config.py}"
superset db upgrade
READY="$SUPERSET_HOME/.ready"
SHIPPED="$(cat "$HERE/dashboards.py" "$HERE/data_guide.py" "$HERE/freshness.py" "$HERE/measures.py" | sha256sum | cut -d ' ' -f 1)"
MODE=""
if [ ! -f "$READY" ]; then
  superset fab create-admin --username "$ADMIN_USERNAME" --password "$ADMIN_PASSWORD" --firstname VEST --lastname Admin --email admin@example.com
  superset init
elif [ "${RESET_DASHBOARDS:-0}" != "1" ] || [ -f /tmp/reset_done ]; then     # reset once per container, not on every restart
  MODE="--new-only"
fi
if [ "$MODE" = "" ] || [ "$(cat "$READY")" != "$SHIPPED" ]; then
  python "$HERE/dashboards.py" "$SUPERSET_HOME/vest_assets.zip"
  python "$HERE/import_assets.py" "$SUPERSET_HOME/vest_assets.zip" "$ADMIN_USERNAME" $MODE
  echo "$SHIPPED" > "$READY"
  touch /tmp/reset_done
fi
exec gunicorn --bind "0.0.0.0:8088" --workers "${WORKERS:-2}" --worker-class gthread --threads 8 --timeout 120 --access-logfile /dev/null "superset.app:create_app()"
