#!/usr/bin/env bash
set -euo pipefail

if [ $# -ne 1 ]; then
	echo "usage: $0 <work folder>" >&2
	exit 64
fi
definition=$(cd "$(dirname "$0")" && pwd)/connector.swagger.json
mkdir -p "$1"
work=$(cd "$1" && pwd)

fetch() {
	if [ ! -f "$work/$1" ]; then
		curl --fail --silent --show-error --location --retry 3 --max-time 60 --output "$work/$1" "$3"
	fi
	echo "$2  $work/$1" | shasum --algorithm 256 --check --quiet
}
fetch swagger-2.0.json b36871c8016292c5e66dd3b203e69aeff98bfef97e0b3c67c1909036095586a5 \
	https://raw.githubusercontent.com/OAI/OpenAPI-Specification/cb37ec78d088430b51fb6610257b2534701c6133/_archive_/schemas/v2.0/schema.json
fetch microsoft.json5 d71028c0c2eff02f24b6970790a945700e4846ddfef667194483e3bc6b6943ea \
	https://raw.githubusercontent.com/microsoft/PowerPlatformConnectors/78d388d5eeeffa6f12d509445aedea70c96f001d/schemas/apiDefinition.swagger.schema.json

schema() {
	uvx --quiet --python 3.13 --with json5==0.12.1 check-jsonschema@0.40.0 --schemafile "$work/$1" "$2"
}
rules() {
	uvx --quiet --python 3.13 openapi-spec-validator@0.9.0 --schema 2.0 "$1"
}
size() {
	[ "$(wc -c < "$1")" -lt 1000000 ]
}

failures=0
expect() {
	local want=$1 what=$2 got=passes
	shift 2
	"$@" > "$work/output.txt" 2>&1 || got=fails
	if [ "$got" = "$want" ]; then
		echo "ok   $what: $got"
	else
		echo "FAIL $what: $got"
		cat "$work/output.txt"
		failures=$((failures + 1))
	fi
}

expect passes "definition, under 1 MB" size "$definition"
expect passes "definition, the public Swagger 2.0 schema" schema swagger-2.0.json "$definition"
expect passes "definition, Microsoft's connector schema" schema microsoft.json5 "$definition"
expect passes "definition, the rules of the Swagger 2.0 specification" rules "$definition"

broken=$work/broken.json
sed 's/"type": "number"/"type": "money"/' "$definition" > "$broken"
expect fails "unknown type, the public Swagger 2.0 schema" schema swagger-2.0.json "$broken"
sed 's/"x-ms-url-encoding": "single"/"x-ms-url-encoding": "triple"/' "$definition" > "$broken"
expect passes "unknown x-ms value, the public Swagger 2.0 schema" schema swagger-2.0.json "$broken"
expect fails "unknown x-ms value, Microsoft's connector schema" schema microsoft.json5 "$broken"
sed 's/"operationId": "ApproveInvoice"/"operationId": "ListWaitingInvoices"/' "$definition" > "$broken"
expect passes "operationId used twice, Microsoft's connector schema" schema microsoft.json5 "$broken"
expect fails "operationId used twice, the rules of the Swagger 2.0 specification" rules "$broken"

mkdir -p "$work/no-sign-in"
expect fails "definition, Microsoft's paconn validate without a sign-in" \
	uv run --quiet --no-project --python 3.11 --with setuptools --with paconn==0.0.21 \
	env HOME="$work/no-sign-in" paconn validate --api-def "$definition"
sed 's/^/     /' "$work/output.txt"

if [ "$failures" -ne 0 ]; then
	echo "connector: $failures failures"
	exit 1
fi
echo "connector: passed"
