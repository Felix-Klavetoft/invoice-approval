#!/usr/bin/env bash
set -euo pipefail

if [ $# -ne 1 ]; then
	echo "usage: trials/reading/prepare.sh <folder>" >&2
	exit 64
fi
mkdir -p "$1"
folder=$(cd "$1" && pwd)
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

letters=$(mktemp -d)
trap 'rm -rf "$letters"' EXIT
uv run --locked --quiet python -m trials.reading.invoices "$folder/pdf"
for file in "$folder"/pdf/*.pdf; do
	name=$(basename "$file" .pdf)
	uvx --quiet --python 3.13 pdfplumber@0.11.11 "$file" --format json --types char --precision 2 >"$letters/$name.json"
done
uv run --locked --quiet python -m trials.reading.extract "$letters" "$folder/rows.json"
