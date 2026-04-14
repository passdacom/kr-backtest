#!/usr/bin/env python3
"""
KR-Backtest 엔트리포인트.

데이터 수집은 korea-stock-trading 앱의 스캔 훅(backtest_hook.py)이 담당한다.
이 앱은 누적된 DB를 분석하고 수익률을 역산하는 역할만 한다.
"""
import os
import sys
import threading

BASE_DIR = os.path.dirname(__file__)
sys.path.insert(0, BASE_DIR)

from backend.db import init_db
from backend.performance import update_all_returns
from backend.server import run_server


def main():
    # 1. DB 초기화
    init_db()
    print("[KR-Backtest] DB 초기화 완료")

    # 2. 수익률 역산 백그라운드 스레드 (1시간마다)
    def update_returns_bg():
        import time
        while True:
            try:
                n = update_all_returns()
                if n > 0:
                    print(f"[KR-Backtest] 수익률 업데이트: {n}건")
            except Exception as e:
                print(f"[KR-Backtest] 수익률 업데이트 오류: {e}")
            time.sleep(3600)

    t = threading.Thread(target=update_returns_bg, daemon=True, name="returns-updater")
    t.start()
    print("[KR-Backtest] 수익률 업데이트 스레드 시작")

    # 3. HTTP 서버 시작
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "19471"))
    print(f"[KR-Backtest] 서버 시작: http://{host}:{port}")
    run_server(host, port)


if __name__ == "__main__":
    main()
