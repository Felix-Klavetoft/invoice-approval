#!/usr/bin/env bash
set -euo pipefail
[ $# -eq 1 ] || { [ $# -eq 2 ] && [ "$2" = --keep-saved ]; } || {
	echo "usage: scripts/load-samples.sh <folder with sample invoices> [--keep-saved]" >&2
	echo "With --keep-saved, a supplier or an order that is already saved is left as it is." >&2
	exit 2
}
samples=$(cd "$1" && pwd)
keep_saved=false
[ $# -eq 1 ] || keep_saved=true
cd "$(dirname "${BASH_SOURCE[0]}")/.."
core=http://127.0.0.1:8000
omar=0c0e5e1f-0000-4000-8000-00000000000b

records() {
	jq -ce --arg omar "$omar" "$2" "$samples/$1" || {
		echo "load-samples.sh: nothing is loaded. $samples/$1 could not be read, or it is empty" >&2
		return 1
	}
}

load() {
	local row answer is_same
	loaded=0
	left=0
	while read -r row; do
		answer=$(curl --silent --show-error --fail-with-body --noproxy 127.0.0.1 --oauth2-bearer "$token" --header "Content-Type: application/json" --data "$row" "$core/$1?keep_saved=$keep_saved") || {
			echo "load-samples.sh: one of the $1 was not loaded. $answer" >&2
			return 1
		}
		is_same=$(jq --argjson sent "$row" 'del(.id, .version) == $sent' <<< "$answer")
		case "$is_same" in
			true) loaded=$((loaded + 1)) ;;
			false) left=$((left + 1)) ;;
			*)
				echo "load-samples.sh: the core service did not say what is saved for one of the $1" >&2
				return 1
				;;
		esac
	done <<< "$2"
}

suppliers=$(records suppliers.json '.[] | {supplier_number: .number, name, bank_account}')
orders=$(records purchase_orders.json '.[] | {order_number: .number, supplier_number, currency, responsible: $omar, lines: [.lines | to_entries[] | {line_number: (.key + 1), description: .value.description, quantity: (.value.quantity | tostring), unit_price: .value.unit_price}]}')
token=$(uv run python -m invoice_approval.local_issuer vera)
load suppliers "$suppliers"
loaded_suppliers=$loaded
left_suppliers=$left
load purchase-orders "$orders"
echo "Loaded $loaded_suppliers suppliers and $loaded purchase orders."
[ $((left_suppliers + left)) -eq 0 ] ||
	echo "Left $left_suppliers suppliers and $left purchase orders as they are saved, which is not as in the sample invoices."
