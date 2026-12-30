#!/usr/bin/env bash
set -euo pipefail

if [ $# -ne 1 ]; then
	echo "usage: $0 <work folder>" >&2
	exit 64
fi
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$1"
work=$(cd "$1" && pwd)

sdk=10.0.405
case "$(uname -sm)" in
	"Darwin arm64")
		platform=osx-arm64
		sha512=4930fde3d05c805ea811953d18fdad639dc5b06d865a24a5cbfa19552ec136b5cd30795d73c9cac5df4ec7e3f8c9236df154d2edb3ee3adbee0156f674cf4543
		;;
	"Linux x86_64")
		platform=linux-x64
		sha512=04194d97c08e371b9a91fa0617ad23dc6b228d3f7c776201c01af1433d569f95f3f30c88c6617c3bbc70f54eb8b4c4333a8b02bdb3ec80fb684dce54e2a37da5
		;;
	*)
		echo "no pinned .NET SDK for $(uname -sm)" >&2
		exit 1
		;;
esac

archive=$work/dotnet-sdk.tar.gz
if ! echo "$sha512  $archive" | shasum --algorithm 512 --check --status 2> /dev/null; then
	rm -f "$archive"
	curl --fail --silent --show-error --location --retry 3 --retry-all-errors --remove-on-error \
		--max-time 600 --output "$archive" \
		"https://builds.dotnet.microsoft.com/dotnet/Sdk/$sdk/dotnet-sdk-$sdk-$platform.tar.gz"
fi
echo "$sha512  $archive" | shasum --algorithm 512 --check --quiet
mkdir -p "$work/dotnet" "$work/home" "$work/tmp"
tar -xzf "$archive" -C "$work/dotnet"

cd "$here"
clean=(env -i "PATH=$work/dotnet:/usr/bin:/bin" "HOME=$work/home" "TMPDIR=$work/tmp" LANG=C.UTF-8
	DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_GENERATE_ASPNET_CERTIFICATE=false
	"NUGET_PACKAGES=$work/packages")
"${clean[@]}" dotnet restore --locked-mode --disable-build-servers --artifacts-path "$work/artifacts" RunFormulas.csproj
"${clean[@]}" dotnet build --no-restore --disable-build-servers --artifacts-path "$work/artifacts" \
	--output "$work/program" RunFormulas.csproj
