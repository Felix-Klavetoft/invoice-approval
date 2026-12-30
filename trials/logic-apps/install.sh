#!/bin/bash
set -euo pipefail

if [ $# -ne 1 ]; then
  echo "usage: install.sh <work folder>" >&2
  exit 64
fi
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$1"
work=$(cd "$1" && pwd)

bundle_id=Microsoft.Azure.Functions.ExtensionBundle.Workflows
bundle_version=1.200.12
bundle_sum=f8fa980fe5cd3fdae3583f142732adf60eedfbeb1c14af3abfa72107e6bf43ff
tools_version=4.17.0
node_version=v26.15.1
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)
    tools_platform=osx-arm64
    tools_sum=b5b4aa59baeddeb8b624fe604c0044134da88fcbeea6f13b1ae9109c879b1920
    node_platform=darwin-arm64
    node_sum=61736b6519adcc3142aba5a7cffe0763cd750f96b58a27ea4c95f109d9fe6515
    ;;
  Linux-x86_64)
    tools_platform=linux-x64
    tools_sum=39a83314502804bcfb70b5a9f280ae9a1afe7fe6a6c33386a05087a2c424ecd3
    node_platform=linux-x64
    node_sum=1866b4e5a0116e006cdffd40c32980429760613406df18fa5e8900efd0a662cd
    ;;
  *)
    echo "install.sh: no pinned tools for $(uname -s) $(uname -m)" >&2
    exit 1
    ;;
esac

bundle=$work/home/.azure-functions-core-tools/Functions/ExtensionBundles/$bundle_id/$bundle_version
mkdir -p "$work"/{downloads,tools,node,app} "$bundle"

download() {
  local file="$work/downloads/${1##*/}"
  if ! echo "$2  $file" | shasum -a 256 -c --status - 2> /dev/null; then
    rm -f "$file"
    curl --silent --show-error --fail --location --retry 3 --retry-all-errors --remove-on-error --max-time 600 --output "$file" "$1"
  fi
  echo "$2  $file" | shasum -a 256 -c -
}
tools_zip=Azure.Functions.Cli.$tools_platform.$tools_version.zip
node_tar=node-$node_version-$node_platform.tar.gz
bundle_zip=$bundle_id.${bundle_version}_any-any.zip
downloads=()
download "https://github.com/Azure/azure-functions-core-tools/releases/download/$tools_version/$tools_zip" "$tools_sum" &
downloads+=($!)
download "https://cdn.functions.azure.com/public/ExtensionBundles/$bundle_id/$bundle_version/$bundle_zip" "$bundle_sum" &
downloads+=($!)
download "https://nodejs.org/dist/$node_version/$node_tar" "$node_sum" &
downloads+=($!)
for pid in "${downloads[@]}"; do
  wait "$pid"
done

python3 -I -m zipfile -e "$work/downloads/$tools_zip" "$work/tools"
python3 -I -m zipfile -e "$work/downloads/$bundle_zip" "$bundle"
tar -xzf "$work/downloads/$node_tar" -C "$work/node" --strip-components 1
find "$work/tools" -name func -type f -exec chmod +x {} +

clean=(env -i "PATH=$work/node/bin:/usr/bin:/bin" "HOME=$work/home" "TMPDIR=$work/home" LANG=C.UTF-8)
cp "$here/package.json" "$here/package-lock.json" "$work/app"
(cd "$work/app" && "${clean[@]}" npm ci --ignore-scripts --no-audit --no-fund --no-update-notifier --loglevel=error)
