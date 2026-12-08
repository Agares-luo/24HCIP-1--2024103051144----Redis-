"""F1 / N1：10 轮测试，每轮 10 个线程并发使用同一昵称登录。"""
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests

from _common import BASE_URL, db_conn, unique_nick

THREADS = 10
ROUNDS = 10


def run_round(round_no):
    nickname = unique_nick(f"并发登录{round_no:02d}-")
    barrier = threading.Barrier(THREADS)

    def attempt(_):
        barrier.wait()
        try:
            response = requests.post(
                f"{BASE_URL}/login",
                data={"nickname": nickname},
                allow_redirects=False,
                timeout=20,
            )
            return response.status_code
        except Exception as exc:
            return f"ERR:{exc}"

    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        results = list(pool.map(attempt, range(THREADS)))

    counts = Counter(results)
    try:
        with db_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM account WHERE nickname = %s", (nickname,))
                rows = int(cur.fetchone()["c"])
    except Exception as exc:
        rows = -1
        print(f"数据库核对异常：{exc}")

    passed = counts.get(302, 0) == 1 and counts.get(409, 0) == THREADS - 1 and rows == 1
    print(f"第 {round_no:02d} 轮昵称：{nickname}")
    print(f"  返回码：{dict(counts)}，账号表行数：{rows}，{'PASS' if passed else 'FAIL'}")
    return passed, counts


def main():
    passed_rounds = 0
    totals = Counter()
    for round_no in range(1, ROUNDS + 1):
        passed, counts = run_round(round_no)
        passed_rounds += int(passed)
        totals.update(counts)

    all_passed = (
        passed_rounds == ROUNDS
        and totals.get(302, 0) == ROUNDS
        and totals.get(409, 0) == ROUNDS * (THREADS - 1)
    )
    print(f"通过轮次：{passed_rounds}/{ROUNDS}")
    print(f"总返回码：{dict(totals)}")
    print("PASS" if all_passed else "FAIL")
    raise SystemExit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
