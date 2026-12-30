#!/usr/bin/env bash
set -euo pipefail
[ $# -eq 1 ] || {
	echo "usage: scripts/load-samples.sh <folder with sample invoices>" >&2
	exit 2
}
samples=$(cd "$1" && pwd)
cd "$(dirname "${BASH_SOURCE[0]}")/.."
core=http://127.0.0.1:8000
omar=0c0e5e1f-0000-4000-8000-00000000000b
token=$(uv run python -m invoice_approval.local_issuer vera)

load() {
	local answer
	while read -r row; do
		answer=$(curl --silent --show-error --fail-with-body --noproxy 127.0.0.1 --oauth2-bearer "$token" --header "Content-Type: application/json" --data "$row" "$core/$1") || {
			echo "load-samples.sh: one of the $1 was not loaded. $answer" >&2
			return 1
		}
	done
}

jq -c '.[] | {supplier_number: .number, name, bank_account}' "$samples/suppliers.json" | load suppliers
jq -c --arg omar "$omar" '.[] | {order_number: .number, supplier_number, currency, responsible: $omar, lines: [.lines | to_entries[] | {line_number: (.key + 1), description: .value.description, quantity: (.value.quantity | tostring), unit_price: .value.unit_price}]}' "$samples/purchase_orders.json" | load purchase-orders
echo "Loaded $(jq length "$samples/suppliers.json") suppliers and $(jq length "$samples/purchase_orders.json") purchase orders."
