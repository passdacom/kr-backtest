#!/bin/bash
# KR-Backtest run script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="$SCRIPT_DIR/log/webapp.pid"
LOG_DIR="$SCRIPT_DIR/log"
LOG_FILE="$LOG_DIR/webapp_$(date +%Y%m%d).log"

mkdir -p "$LOG_DIR"

case "${1:-start}" in
  start)
    if [ -f "$PID_FILE" ] && kill -0 $(cat "$PID_FILE") 2>/dev/null; then
      echo "Already running (PID: $(cat $PID_FILE))"
      exit 1
    fi
    HOST="${HOST:-0.0.0.0}" PORT="${PORT:-19473}" \
      nohup python3 "$SCRIPT_DIR" >> "$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    echo "Started (PID: $!, Port: ${PORT:-19473})"
    ;;
  stop)
    if [ -f "$PID_FILE" ]; then
      PID=$(cat "$PID_FILE")
      if kill -0 "$PID" 2>/dev/null; then
        kill "$PID"
        rm -f "$PID_FILE"
        echo "Stopped (PID: $PID)"
      else
        rm -f "$PID_FILE"
        echo "Process not running (stale PID file removed)"
      fi
    else
      echo "Not running (no PID file)"
    fi
    ;;
  restart)
    "$0" stop
    sleep 1
    "$0" start
    ;;
  status)
    if [ -f "$PID_FILE" ] && kill -0 $(cat "$PID_FILE") 2>/dev/null; then
      echo "Running (PID: $(cat $PID_FILE))"
    else
      echo "Not running"
    fi
    ;;
  *)
    echo "Usage: $0 {start|stop|restart|status}"
    exit 1
    ;;
esac
