#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

commit=57048a37e2686952e1ee9319c599cc0ba13ed645
checksum=6c8a18f7c0c3e3b2f4eab470187eee6948e74cb32a8b58978d1e0d8fb4bed3d2
file=cu-cli/packages/standalone/tests/integration/recordings/analyze_prebuilt_invoice_json.yaml

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl --silent --show-error --fail --output "$work/recording.yaml" "https://raw.githubusercontent.com/Azure/content-understanding-toolkit/$commit/$file"
echo "$checksum  $work/recording.yaml" | shasum --algorithm 256 --check --quiet
uvx --quiet yq@4.4.5 -r '[.interactions[].response.body.string | select(length > 5000)] | last' "$work/recording.yaml" >"$work/answer.json"
echo "commit $(git rev-parse HEAD), $(git status --porcelain -- . | wc -l | tr -d ' ') changed files"
echo "trials/reading/documented_answer.sh"
echo "answer from https://github.com/Azure/content-understanding-toolkit/blob/$commit/$file"
uv run --locked --quiet python -m trials.reading.documented_answer "$work/answer.json"
