#!/usr/bin/env bash
# Runs ON the workstation after new code is copied to $P/incoming. Swaps it in, reinstalls, tests, restarts.
set -euo pipefail
P=/home/yxy/data/projects/stock-intel
export https_proxy=http://127.0.0.1:17897 http_proxy=http://127.0.0.1:17897 no_proxy=127.0.0.1,localhost
find "$P/incoming" -name '*.sh' -exec sed -i 's/\r$//' {} + ; chmod +x "$P/incoming/deploy/"*.sh
ts=$(date +%Y%m%d-%H%M%S)
[ -d "$P/app" ] && mv "$P/app" "$P/releases-$ts" && mkdir -p "$P/old" && mv "$P/releases-$ts" "$P/old/app-$ts"
mv "$P/incoming" "$P/app"
VIRTUAL_ENV=$P/env/venv UV_CACHE_DIR=$P/cache/uv /home/yxy/data/tools/uv/bin/uv pip install -q -e "$P/app/backend[data,dev]"
(cd "$P/app/backend" && "$P/env/venv/bin/pytest" -q 2>&1 | tail -1)
for n in web worker; do [ -f "$P/run/$n.pid" ] && kill "$(cat "$P/run/$n.pid")" 2>/dev/null || true; rm -f "$P/run/$n.pid"; done
sleep 2
"$P/app/deploy/run.sh" ensure
sleep 5
"$P/app/deploy/run.sh" status
curl -sS --noproxy '*' -o /dev/null -w "web / -> %{http_code}\n" http://127.0.0.1:8600/
ls -dt "$P"/old/app-* 2>/dev/null | tail -n +6 | xargs -r rm -rf   # keep the last 5 releases
