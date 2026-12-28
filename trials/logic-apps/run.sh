#!/bin/bash
set -euo pipefail

if [ $# -ne 1 ]; then
  echo "usage: run.sh <empty work folder>" >&2
  exit 64
fi
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$1"
work=$(cd "$1" && pwd)

core_port=17080
flow_port=17071
for port in 10000 10001 10002 "$core_port" "$flow_port"; do
  if (exec 3<> "/dev/tcp/127.0.0.1/$port") 2> /dev/null; then
    echo "run.sh: port $port on 127.0.0.1 is taken" >&2
    exit 1
  fi
done

"$here/install.sh" "$work"
mkdir -p "$work"/{storage,logs}

clean=(env -i "PATH=$work/node/bin:/usr/bin:/bin" "HOME=$work/home" "TMPDIR=$work/home" LANG=C.UTF-8)
mkdir -p "$work/project"
cp -R "$here/host.json" "$here/deliver-email" "$work/project"

programs=()
stop_all() {
  kill "${programs[@]}" 2> /dev/null || true
  wait "${programs[@]}" 2> /dev/null || true
}
trap stop_all EXIT

start() {
  local name=$1
  shift
  "${clean[@]}" "$@" > "$work/logs/$name.log" 2>&1 < /dev/null &
  programs+=($!)
}

wait_for() {
  local name=$1 url=$2 try
  for try in $(seq 60); do
    kill -0 $! 2> /dev/null || break
    if curl --noproxy '*' --silent --output /dev/null --max-time 2 "$url"; then
      return
    fi
    sleep 1
  done
  echo "run.sh: $name did not answer at $url, tried $try times. Its log ends with:" >&2
  tail -40 "$work/logs/$name.log" >&2
  exit 1
}

start core node "$here/core-stand-in.mjs" "$core_port"
start azurite node "$work/app/node_modules/azurite/dist/src/azurite.js" \
  --location "$work/storage" --disableTelemetry \
  --blobHost 127.0.0.1 --queueHost 127.0.0.1 --tableHost 127.0.0.1
wait_for azurite http://127.0.0.1:10002

cd "$work/project"
clean+=(
  FUNCTIONS_CORE_TOOLS_TELEMETRY_OPTOUT=1
  HTTPS_PROXY=http://127.0.0.1:9
  APP_KIND=workflowapp
  FUNCTIONS_WORKER_RUNTIME=node
  AzureWebJobsStorage=UseDevelopmentStorage=true
  "CORE_URL=http://127.0.0.1:$core_port"
)
start flow "$work/tools/func" start --address 127.0.0.1 --port "$flow_port" --offline --verbose
flow=http://127.0.0.1:$flow_port
trigger=$flow/runtime/webhooks/workflow/api/management/workflows/deliver-email/triggers/When_an_email_arrives
wait_for flow "$flow"

callback=$(curl --noproxy '*' --silent --show-error --fail --retry 30 --retry-delay 1 --retry-all-errors --max-time 60 \
  --request POST --data '' "$trigger/listCallbackUrl?api-version=2022-05-01" |
  python3 -I -c 'import json, sys; print(json.load(sys.stdin)["value"])')

send() {
  curl --noproxy '*' --silent --show-error --max-time 60 --write-out ' HTTP %{http_code}' \
    --header 'Content-Type: application/json' --data "$1" "$callback"
}
with=$(send '{"id": "email-1", "attachments": [{"name": "invoice.pdf"}]}')
without=$(send '{"id": "email-2", "attachments": []}')

echo "system: $(uname -srm)"
echo "with an attachment: $with"
echo "without an attachment: $without"
echo "the stand-in for the core got:"
cat "$work/logs/core.log"
connections=$(
  for pid in "${programs[@]}"; do
    { lsof -a -p "$pid" -nP -i -Fcn 2> /dev/null || true; } |
      awk '/^c/ { name = substr($0, 2) } /^n/ { print "  " name " " substr($0, 2) }'
  done | sort -u
)
echo "connections, by program:"
echo "$connections"

[ "$with" = '{"result":"handed in","email":"email-1"} HTTP 202' ]
[ "$without" = '{"result":"no attachment"} HTTP 200' ]
[ "$(cat "$work/logs/core.log")" = 'POST /emails email-1' ]
if sed 's/127\.0\.0\.1:[0-9]*//g' <<< "$connections" | grep ':[0-9]'; then
  echo "run.sh: a program listens on or talks to more than 127.0.0.1" >&2
  exit 1
fi
echo "result: the workflow ran and gave both expected answers"
