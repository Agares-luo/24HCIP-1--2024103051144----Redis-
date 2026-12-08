"""F4 / N1：10 轮测试，每轮 10 线程并发发送相同内容。"""
import re
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests

from _common import BASE_URL, unique_nick

THREADS = 10
ROUNDS = 10
RATE_LIMIT_SECONDS = 120


def remaining_seconds(response):
    if response.status_code != 429:
        return None
    try:
        message = response.json().get("error", "")
    except ValueError:
        return None
    match = re.search(r"请等待\s*(\d+)\s*秒", message)
    return int(match.group(1)) if match else None


def run_round(round_no):
    nickname = unique_nick(f"并发限流{round_no:02d}-")
    session = requests.Session()
    login = session.post(
        f"{BASE_URL}/login", data={"nickname": nickname}, allow_redirects=False, timeout=10
    )
    if login.status_code != 302:
        print(f"第 {round_no:02d} 轮登录失败：{login.status_code}，FAIL")
        return False, Counter(), 0

    token = session.cookies.get("chat_token")
    content = f"并发限流验证：{nickname}"
    barrier = threading.Barrier(THREADS)

    def send_duplicate(_):
        barrier.wait()
        try:
            response = requests.post(
                f"{BASE_URL}/api/send",
                data={"content": content},
                cookies={"chat_token": token},
                timeout=15,
            )
            return response.status_code, remaining_seconds(response)
        except Exception as exc:
            return f"ERR:{exc}", None

    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        results = list(pool.map(send_duplicate, range(THREADS)))

    counts = Counter(status for status, _ in results)
    waits = [wait for status, wait in results if status == 429]
    waits_valid = len(waits) == counts.get(429, 0) and all(
        wait is not None and 1 <= wait <= RATE_LIMIT_SECONDS for wait in waits
    )
    try:
        different = session.post(
            f"{BASE_URL}/api/send", data={"content": content + "（不同内容）"}, timeout=10
        )
        different_status = different.status_code
    except Exception as exc:
        different_status = 0
        print(f"不同内容发送异常：{exc}")
    finally:
        session.get(f"{BASE_URL}/logout", timeout=10)

    passed = (
        counts.get(200, 0) == 1
        and counts.get(429, 0) == THREADS - 1
        and waits_valid
        and different_status == 200
    )
    print(
        f"第 {round_no:02d} 轮：重复内容 {dict(counts)}，剩余秒数 {waits}，"
        f"不同内容 {different_status}，{'PASS' if passed else 'FAIL'}"
    )
    return passed, counts, different_status


def main():
    passed_rounds = 0
    totals = Counter()
    different_totals = Counter()
    for round_no in range(1, ROUNDS + 1):
        passed, counts, different_status = run_round(round_no)
        passed_rounds += int(passed)
        totals.update(counts)
        different_totals[different_status] += 1

    all_passed = (
        passed_rounds == ROUNDS
        and totals.get(200, 0) == ROUNDS
        and totals.get(429, 0) == ROUNDS * (THREADS - 1)
        and different_totals.get(200, 0) == ROUNDS
    )
    print(f"通过轮次：{passed_rounds}/{ROUNDS}")
    print(f"重复内容总返回码：{dict(totals)}")
    print(f"不同内容总返回码：{dict(different_totals)}")
    print("PASS" if all_passed else "FAIL")
    raise SystemExit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
