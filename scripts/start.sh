#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

fail() {
	echo "start.sh: $*" >&2
	exit 1
}

taken=()
for port in 8000 8010 8020; do
	! (: < "/dev/tcp/127.0.0.1/$port") 2> /dev/null || taken+=("$port")
done
[ ${#taken[@]} -eq 0 ] || fail "another program uses port ${taken[*]}. It can be start.sh in another terminal. Stop it, and run this again"

for program in uv docker curl jq openssl; do
	command -v "$program" > /dev/null || fail "$program is not installed"
done

logs=$(mktemp -d)
programs=()
names=()
database_started=
stop() {
	trap - EXIT INT TERM
	for program in ${programs[@]+"${programs[@]}"}; do
		kill "$program" 2> /dev/null || true
		wait "$program" 2> /dev/null || true
	done
	[ -z "$database_started" ] || docker compose stop 2> /dev/null || true
	rm -rf "$logs"
}
trap stop EXIT
trap 'echo; echo "Stopping."; exit 0' INT TERM

start() {
	local name=$1 ready=$2
	shift 2
	uv run "$@" > "$logs/$name" 2>&1 &
	programs+=("$!")
	names+=("$name")
	until grep -q "$ready" "$logs/$name"; do
		kill -0 "$!" 2> /dev/null || {
			cat "$logs/$name" >&2
			fail "$name did not start"
		}
		sleep 0.2
	done
}

scripts/make-settings.sh
[ -d samples ] || uv run python -m invoice_approval.sample_invoices samples --count 100 --seed 1
[ -f samples/invoices/0041.pdf ] || fail "the folder samples does not hold the 100 sample invoices. Move or delete it, and run this again"
[ -n "$(docker compose ps --status running --quiet database)" ] || database_started=yes
docker compose up --detach --wait || fail "the database did not start. If another program uses its port, write another port as PGPORT in .env, and run this again"
scripts/upgrade-database.sh || fail "the database could not be upgraded. See the lines above"
start "The core service" "Uvicorn running" --env-file .env --env-file .env.delivery uvicorn --factory invoice_approval.core_service:start --host 127.0.0.1 --port 8000
scripts/load-samples.sh samples || {
	! grep -q "password authentication failed" "$logs/The core service" ||
		fail "the database has another password than .env, because it was made with other settings. Put those settings back, or delete the database and every invoice in it with: docker compose down --volumes"
	fail "the suppliers and orders could not be loaded. See the lines above"
}
start "The simulated reader" "Uvicorn running" python -m simulated_foundry samples --port 8020 --mistake 0041.pdf LineItems.2.UnitPrice.Amount missing-value
start "The approval page" "Uvicorn running" python -m invoice_approval.approval_page
echo "Ready. The approval page is at http://127.0.0.1:8010"
echo "Press Ctrl-C to stop. The invoices are kept."
while sleep 1; do
	for i in "${!programs[@]}"; do
		kill -0 "${programs[i]}" 2> /dev/null || {
			tail -n 20 "$logs/${names[i]}" >&2
			fail "${names[i]} has stopped, and the lines above are the last that it wrote. Run this again to start everything"
		}
	done
done
