#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

docker compose exec --no-TTY database psql --username postgres --dbname invoice_approval --no-psqlrc --quiet --set ON_ERROR_STOP=1 < database/5-upgrade.sql || {
	echo "upgrade-database.sh: the database was not upgraded. The lines above say why. If they name a lock, stop the programs that use the database first. Then run this again" >&2
	exit 1
}
echo "The database is up to date."
