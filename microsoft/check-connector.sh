#!/usr/bin/env bash
set -euo pipefail

if [ $# -ne 1 ]; then
	echo "usage: $0 <work folder>" >&2
	exit 64
fi
connectors=$(cd "$(dirname "$0")" && pwd)/connectors
mkdir -p "$1"
work=$(cd "$1" && pwd)
export UV_EXCLUDE_NEWER=2026-12-27T00:00:00Z

fetch() {
	if [ ! -f "$work/$1" ]; then
		curl --fail --silent --show-error --location --retry 3 --retry-all-errors --remove-on-error \
			--max-time 60 --output "$work/$1" "$3"
	fi
	echo "$2  $work/$1" | shasum --algorithm 256 --check --quiet
}
fetch swagger-2.0.json b36871c8016292c5e66dd3b203e69aeff98bfef97e0b3c67c1909036095586a5 \
	https://raw.githubusercontent.com/OAI/OpenAPI-Specification/cb37ec78d088430b51fb6610257b2534701c6133/_archive_/schemas/v2.0/schema.json
fetch microsoft.json5 d71028c0c2eff02f24b6970790a945700e4846ddfef667194483e3bc6b6943ea \
	https://raw.githubusercontent.com/microsoft/PowerPlatformConnectors/78d388d5eeeffa6f12d509445aedea70c96f001d/schemas/apiDefinition.swagger.schema.json

schema() {
	uv tool run --quiet --python 3.13 --with json5==0.12.1 check-jsonschema@0.40.0 --schemafile "$work/$1" "$2"
}
rules() {
	uv tool run --quiet --python 3.13 openapi-spec-validator@0.9.0 --schema 2.0 "$1"
}
size() {
	[ "$(wc -c < "$1")" -lt 1000000 ]
}
sign_in() {
	mkdir -p "$work/no-sign-in"
	uv run --quiet --no-project --python 3.11 --with setuptools==80.9.0 --with paconn==0.0.21 \
		env HOME="$work/no-sign-in" paconn validate --api-def "$1"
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
	local what=$1 result=ok
	shift
	"$@" > "$work/output.txt" 2>&1 || result=no
	report "$result" "$what: passes"
}
stops_with() {
	local message=$1 what=$2 result=no
	shift 2
	if ! "$@" > "$work/output.txt" 2>&1 && grep --quiet --fixed-strings -- "$message" "$work/output.txt"; then
		result=ok
	fi
	report "$result" "$what: stops with \"$message\""
}
plant() {
	sed "$1" "$connectors/delivery.swagger.json" > "$work/broken.json"
	! cmp -s "$connectors/delivery.swagger.json" "$work/broken.json"
}

for name in delivery work; do
	definition=$connectors/$name.swagger.json
	passes "$name, under 1 MB" size "$definition"
	passes "$name, the public Swagger 2.0 schema" schema swagger-2.0.json "$definition"
	passes "$name, Microsoft's connector schema" schema microsoft.json5 "$definition"
	passes "$name, the rules of the Swagger 2.0 specification" rules "$definition"
	stops_with "Access token invalid. Please login again." "$name, Microsoft's paconn validate without a sign-in" sign_in "$definition"
done

plant 's/"type": "array"/"type": "list"/'
stops_with "'list'" "unknown type, the public Swagger 2.0 schema" schema swagger-2.0.json "$work/broken.json"
plant 's/"in": "body",/"in": "body", "x-ms-visibility": "hidden",/'
stops_with "'hidden'" "unknown x-ms value, Microsoft's connector schema" schema microsoft.json5 "$work/broken.json"
plant 's|"/emails"|"/emails/{id}"|'
stops_with "'id'" "path with an id that is not described, the rules of the Swagger 2.0 specification" rules "$work/broken.json"

if [ "$failures" -ne 0 ]; then
	echo "connector: $failures failures"
	exit 1
fi
echo "connector: passed"
