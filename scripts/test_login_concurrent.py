"""F1 / N1：10 个线程并发使用同一昵称登录，验证昵称唯一。"""
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests

from _common import BASE_URL, db_conn, unique_nick

THREADS = 10
nickname = unique_nick("并发登录")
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
    except Exception as exc:  # 网络异常单独统计
        return f"ERR:{exc}"


def main():
    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        results = list(pool.map(attempt, range(THREADS)))

    counts = Counter(results)
    with db_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM account WHERE nickname = %s", (nickname,))
            rows = int(cur.fetchone()["c"])

    print(f"昵称：{nickname}")
    print(f"返回码统计：{dict(counts)}")
    print(f"成功登录次数：{counts.get(302, 0)}")
    print(f"账号表中的行数：{rows}")

    passed = counts.get(302, 0) == 1 and counts.get(409, 0) == THREADS - 1 and rows == 1
    print("PASS" if passed else "FAIL")
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
