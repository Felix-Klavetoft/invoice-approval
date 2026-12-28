#!/usr/bin/env bash
set -euo pipefail

if [ "${1:-}" != clean ]; then
	exec env -i HOME="$HOME" PATH="$PATH" bash "${BASH_SOURCE[0]}" clean "$@"
fi
shift
if [ $# -ne 3 ] || [[ "$2" != stand-in && "$2" != real ]]; then
	echo "usage: trials/reading/run.sh <folder with local-llm-platform v0.1.0> stand-in|real <folder for the results>" >&2
	exit 64
fi
platform=$(cd "$1" && pwd)
kind=$2
mkdir -p "$3"
out=$(cd "$3" && pwd)
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

model=mlx-community/Qwen3-4B-Instruct-2507-4bit
container=invoice-reading-trial
postgres=postgres:18.7-alpine@sha256:8b91ad9fee480dd9c050dd82285299bd6922db2a7cf19afb00fdb936ec561ce5
work=$(mktemp -d)
started=()

cleanup() {
	local status=$? process
	if [ "$status" -ne 0 ]; then
		tail -n 20 "$work"/*.log >&2 2>/dev/null || true
	fi
	for process in ${started[@]+"${started[@]}"}; do
		kill "$process" 2>/dev/null || true
		wait "$process" 2>/dev/null || true
	done
	docker stop "$container" >/dev/null 2>&1 || true
	rm -rf "$work"
}
trap cleanup EXIT

random_key() {
	openssl rand -hex 32
}

wait_for() {
	local seconds=$1
	shift
	until "$@" >/dev/null 2>&1; do
		if [ "$((seconds -= 1))" -lt 0 ]; then
			echo "gave up waiting for: $*" >&2
			return 1
		fi
		sleep 1
	done
}

in_platform() {
	(cd "$platform" && exec .venv/bin/python -m "$@")
}

commit=$(git rev-parse HEAD)
changed=$(git status --porcelain -- . ':!trials/reading/results' | wc -l | tr -d ' ')
{
	echo "commit $commit, $changed changed files"
	echo "trials/reading/run.sh <platform> $kind <results>"
	echo "platform $(git -C "$platform" rev-parse HEAD), model $kind"
	echo "$(uname -srm), $(sysctl -n machdep.cpu.brand_string), $(($(sysctl -n hw.memsize) / 1024 / 1024 / 1024)) GB"
	date -u +%Y-%m-%dT%H:%M:%SZ
} >"$out/run.txt"

uv sync --locked --quiet
(cd "$platform" && uv sync --locked --quiet)
trials/reading/prepare.sh "$work/invoices" >>"$out/run.txt"
cp "$work/invoices/rows.json" "$out/rows.json"

password=$(random_key)
RELAY_KEY=$(random_key)
export POSTGRES_PASSWORD=$password RELAY_KEY
docker run --rm --detach --name "$container" --publish 127.0.0.1:15433:5432 --env POSTGRES_PASSWORD "$postgres" >/dev/null
wait_for 60 docker exec "$container" pg_isready --host 127.0.0.1
export GATEWAY_DATABASE_URL="postgresql://postgres:$password@127.0.0.1:15433/postgres?sslmode=disable"
in_platform local_llm_platform.keys prepare >"$work/keys.log" 2>&1
TRIAL_GATEWAY_KEY=$(in_platform local_llm_platform.keys create invoices 2>>"$work/keys.log")
export TRIAL_GATEWAY_KEY

if [ "$kind" = real ]; then
	mkdir "$work/home"
	ln -s "$HOME/.cache" "$work/home/.cache"
	(cd "$platform" && HOME="$work/home" exec .venv/bin/python -m local_llm_platform.model_side --alone --port 18100) >"$work/model.log" 2>&1 &
else
	.venv/bin/uvicorn trials.reading.stand_in:app --port 18100 >"$work/model.log" 2>&1 &
fi
started+=("$!")
(
	cd "$platform"
	export GATEWAY_MODEL_URL=http://127.0.0.1:18100 GATEWAY_MODEL_KEY=$RELAY_KEY GATEWAY_MODEL_NAME=$model
	exec .venv/bin/uvicorn --factory local_llm_platform.gateway.app:create_app --port 18000 --timeout-keep-alive 75
) >"$work/gateway.log" 2>&1 &
started=("$!" "${started[@]}")

SECONDS=0
if [ "$kind" = real ]; then
	wait_for 120 curl --silent --fail --noproxy '*' http://127.0.0.1:18000/readyz
else
	wait_for 30 curl --silent --fail --noproxy '*' http://127.0.0.1:18000/healthz
	wait_for 30 curl --silent --fail --noproxy '*' http://127.0.0.1:18100/generations/one
fi
echo "ready after $SECONDS seconds" >>"$out/run.txt"
.venv/bin/python -m trials.reading.ask "$out/rows.json" "$out/answers.jsonl" "$model" >>"$out/run.txt"
{
	cat "$out/run.txt"
	echo
	.venv/bin/python -m trials.reading.score "$out"
} | tee "$out/score.txt"
rm "$out/run.txt"
