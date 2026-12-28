#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

files=(.env .env.admin .env.delivery test-issuer)
there=()
for file in "${files[@]}"; do
	[ ! -e "$file" ] || there+=("$file")
done
if [ ${#there[@]} -eq ${#files[@]} ]; then
	echo "The settings are already made: ${files[*]}."
	exit
fi
if [ ${#there[@]} -gt 0 ]; then
	echo "make-settings.sh: only some of the settings are here: ${there[*]}. Remove them, and run this again." >&2
	exit 1
fi

umask 077
new=$(mktemp -d .new-settings.XXXXXX)
trap 'rm -rf "$new"' EXIT
cat > "$new/.env" <<END
CORE_MODE=local
TEST_ISSUER_PUBLIC_KEY_FILE=test-issuer/public.pem
PGHOST=127.0.0.1
PGPORT=5433
PGPASSWORD=$(openssl rand -hex 16)
END
echo "POSTGRES_PASSWORD=$(openssl rand -hex 16)" > "$new/.env.admin"
echo "DELIVERY_KEY=$(openssl rand -hex 32)" > "$new/.env.delivery"
mkdir "$new/test-issuer"
openssl genrsa -out "$new/test-issuer/private.pem" 2048 2> /dev/null
openssl rsa -in "$new/test-issuer/private.pem" -pubout -out "$new/test-issuer/public.pem" 2> /dev/null
for file in "${files[@]}"; do
	mv "$new/$file" "$file"
done
echo "Made the settings: ${files[*]}."
