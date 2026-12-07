"""N2：发送接口压测，输出 P95 与平均值；可分两次对比历史量增长。"""
import argparse
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from _common import BASE_URL, unique_nick

WORKERS = 10


def percentile(values, ratio):
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(ratio * (len(ordered) - 1))))
    return ordered[index]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=100)
    args = parser.parse_args()

    nickname = unique_nick("压测")
    session = requests.Session()
    login = session.post(
        f"{BASE_URL}/login", data={"nickname": nickname}, allow_redirects=False, timeout=10
    )
    if login.status_code != 302:
        print(f"登录失败：{login.status_code}")
        raise SystemExit(1)
    token = session.cookies.get("chat_token")

    stamp = int(time.time() * 1000)

    def send(i):
        content = f"压测消息-{stamp}-{i:04d}"
        start = time.perf_counter()
        try:
            response = requests.post(
                f"{BASE_URL}/api/send",
                data={"content": content},
                cookies={"chat_token": token},
                timeout=15,
            )
            elapsed = (time.perf_counter() - start) * 1000
            return response.status_code, elapsed
        except Exception:
            return 0, (time.perf_counter() - start) * 1000

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(send, range(args.count)))

    latencies = [elapsed for status, elapsed in results if status == 200]
    ok = len(latencies)
    p95 = percentile(latencies, 0.95)
    average = sum(latencies) / len(latencies) if latencies else 0

    print(f"昵称：{nickname}")
    print(f"发送 {args.count} 条：成功 {ok} 条")
    print(f"P95：{p95:.1f} ms（要求 <= 100 ms）")
    print(f"平均：{average:.1f} ms")
    print("PASS" if ok == args.count and p95 <= 100 else "FAIL")


if __name__ == "__main__":
    main()
