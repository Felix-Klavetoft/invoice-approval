#!/usr/bin/env bash
set -euo pipefail

if [ $# -ne 1 ]; then
	echo "usage: $0 <work folder>" >&2
	exit 64
fi
app=$(cd "$(dirname "$0")" && pwd)/app
screens=$app/screens
mkdir -p "$1"
work=$(cd "$1" && pwd)
export UV_EXCLUDE_NEWER=2026-12-27T00:00:00Z

if [ ! -f "$work/pa.schema.yaml" ]; then
	curl --fail --silent --show-error --location --retry 3 --retry-all-errors --remove-on-error \
		--max-time 60 --output "$work/pa.schema.yaml" \
		https://raw.githubusercontent.com/microsoft/PowerApps-Tooling/82c6b4148e76c7b1c59eb5ccaa3a2132005c47ee/schemas/pa-yaml/v3.0/pa.schema.yaml
fi
echo "fc2816840271186d3b3057a1316bdb682bf6d95f4ae4849eab1fd47e2149ed13  $work/pa.schema.yaml" | shasum --algorithm 256 --check --quiet
sed 's/\^(\[a-zA-Z\]\[a-zA-Z0-9\]{1,7})_)?/^(([a-zA-Z][a-zA-Z0-9]{1,7})_)?/' "$work/pa.schema.yaml" > "$work/repaired.schema.yaml"

schema() {
	uv tool run --quiet --python 3.13 check-jsonschema@0.40.0 --schemafile "$work/repaired.schema.yaml" "$@"
}

failures=0
report() {
	if [ "$1" = ok ]; then
		echo "ok   $2"
	else
		echo "FAIL $2"
		cat "$work/output.txt"
		failures=$((failures + 1))
	fi
}
stops() {
	local edit=$1 message=$2 result=no
	sed "$edit" "$screens/WaitingScreen.pa.yaml" > "$work/broken.pa.yaml"
	if ! cmp -s "$screens/WaitingScreen.pa.yaml" "$work/broken.pa.yaml" &&
		! schema "$work/broken.pa.yaml" > "$work/output.txt" 2>&1 &&
		grep --quiet --fixed-strings -- "$message" "$work/output.txt"; then
		result=ok
	fi
	report "$result" "a planted fault stops with \"$message\""
}

result=ok
schema "$app/App.pa.yaml" "$screens"/*.pa.yaml > "$work/output.txt" 2>&1 || result=no
report "$result" "the App object and $(ls "$screens" | wc -l | tr -d ' ') screens pass"

stops 's/^Screens:/Screen:/' "'Screen' was unexpected"
stops 's/Size: =18/Size: 18/' "18 is not"
stops 's/Control: Label/Kind: Label/' "'Kind'"

if [ "$failures" -ne 0 ]; then
	echo "app files: $failures failures"
	exit 1
fi
echo "app files: passed"
