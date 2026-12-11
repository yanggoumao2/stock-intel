#!/usr/bin/env bash
# Start/stop/status the web server and fetch worker on the workstation (user-level, no sudo).
# Usage: deploy/run.sh start|stop|status|ensure     (ensure = start whatever is not running; used by cron)
set -u
P=${STOCK_INTEL_HOME:-/home/yxy/data/projects/stock-intel}
PY=$P/env/venv/bin/python
# machine-local settings (not in git), e.g. STOCK_INTEL_SEC_IDENTITY, STOCK_INTEL_COOKIE_SECURE
[ -f "$P/config.env" ] && set -a && . "$P/config.env" && set +a
export STOCK_INTEL_DATA_DIR=$P/data
export STOCK_INTEL_HTTP_PROXY=${STOCK_INTEL_HTTP_PROXY:-http://127.0.0.1:17897}
export STOCK_INTEL_SEC_IDENTITY=${STOCK_INTEL_SEC_IDENTITY:-stock-intel research bot}
mkdir -p "$P/data" "$P/logs" "$P/run"
cd "$P/app/backend"

alive() { [ -f "$P/run/$1.pid" ] && kill -0 "$(cat "$P/run/$1.pid")" 2>/dev/null; }
start_one() {
  local name=$1; shift
  if alive "$name"; then echo "$name already running (pid $(cat "$P/run/$name.pid"))"; return; fi
  nohup "$@" >> "$P/logs/$name.log" 2>&1 &
  echo $! > "$P/run/$name.pid"; echo "$name started (pid $!)"
}
stop_one() {
  if alive "$1"; then kill "$(cat "$P/run/$1.pid")" && echo "$1 stopped"; else echo "$1 not running"; fi
  rm -f "$P/run/$1.pid"
}

case "${1:-status}" in
  start|ensure)
    # local LLM: GPU1 only (CUDA; Vulkan off or it grabs the other card too), unloads after 10 idle minutes so the GPU stays usable for other jobs
    OLLAMA_HOST=127.0.0.1:11434 OLLAMA_MODELS=$P/models OLLAMA_KEEP_ALIVE=10m CUDA_VISIBLE_DEVICES=${STOCK_INTEL_LLM_GPU:-1} OLLAMA_VULKAN=false \
      HTTPS_PROXY=$STOCK_INTEL_HTTP_PROXY NO_PROXY=127.0.0.1,localhost \
      start_one llm ${STOCK_INTEL_OLLAMA:-/home/yxy/data/tools/ollama-0.40.21/bin/ollama} serve
    start_one web "$PY" -m stock_intel.cli serve --host 127.0.0.1 --port 8600
    start_one worker "$PY" -m stock_intel.cli worker
    # public access through the cloud server, only once deploy/frp has written frpc.toml (dials out via the Windows proxy)
    [ -f "$P/frpc.toml" ] && start_one frpc ${STOCK_INTEL_FRPC:-/home/yxy/data/tools/frp/frp_0.72.0_linux_amd64/frpc} -c "$P/frpc.toml"
    true ;;
  stop) stop_one web; stop_one worker; stop_one llm; stop_one frpc ;;
  status) for n in web worker llm frpc; do alive $n && echo "$n running (pid $(cat "$P/run/$n.pid"))" || echo "$n stopped"; done ;;
  *) echo "usage: $0 start|stop|status|ensure"; exit 2 ;;
esac
