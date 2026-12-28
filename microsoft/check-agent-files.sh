#!/usr/bin/env bash
set -euo pipefail

if [ $# -ne 1 ]; then
	echo "usage: $0 <work folder>" >&2
	exit 64
fi
agent=$(cd "$(dirname "$0")" && pwd)/agent
mkdir -p "$1"
work=$(cd "$1" && pwd)
export UV_EXCLUDE_NEWER=2026-12-27T00:00:00Z

if [ ! -f "$work/copilot-studio.json" ]; then
	curl --fail --silent --show-error --location --retry 3 --retry-all-errors --remove-on-error \
		--max-time 60 --output "$work/copilot-studio.json" \
		https://raw.githubusercontent.com/microsoft/skills-for-copilot-studio/9c42d3a612c6e06389b6e5b4eed579aaed1a8b63/reference/bot.schema.yaml-authoring.json
fi
echo "f583682ff6db783d544f66d78e7968a6e54dfa8e52bbb253b4b75d86a96959bc  $work/copilot-studio.json" | shasum --algorithm 256 --check --quiet

schema() {
	local kind=$1
	shift
	echo "{\"\$ref\": \"copilot-studio.json#/definitions/$kind\"}" > "$work/$kind.json"
	uv tool run --quiet --python 3.13 check-jsonschema@0.40.0 --schemafile "$work/$kind.json" "$@"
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
passes() {
	local result=ok
	schema "$@" > "$work/output.txt" 2>&1 || result=no
	report "$result" "$1: $(($# - 1)) files pass"
}
stops() {
	local kind=$1 file=$2 edit=$3 message=$4 result=no
	sed "$edit" "$agent/$file" > "$work/broken.yml"
	if ! cmp -s "$agent/$file" "$work/broken.yml" &&
		! schema "$kind" "$work/broken.yml" > "$work/output.txt" 2>&1 &&
		grep --quiet --fixed-strings -- "$message" "$work/output.txt"; then
		result=ok
	fi
	report "$result" "$kind: a planted fault stops with \"$message\""
}

passes GptComponentMetadata "$agent"/agent.mcs.yml
passes TaskDialog "$agent"/actions/*.mcs.yml
passes AdaptiveDialog "$agent"/topics/*.mcs.yml

stops GptComponentMetadata agent.mcs.yml 's/^instructions:/instruction:/' "'instruction' was unexpected"
stops TaskDialog actions/show_invoice.mcs.yml '/operationId:/d' "\$.action: {'kind': 'InvokeConnectorTaskAction'"
stops TaskDialog actions/show_invoice.mcs.yml 's/mode: Invoker/mode: Anyone/' "'Anyone'"
stops AdaptiveDialog topics/cannot_change.mcs.yml 's/kind: SendActivity/kind: SendText/' "'SendText'"

if [ "$failures" -ne 0 ]; then
	echo "agent files: $failures failures"
	exit 1
fi
echo "agent files: passed"
