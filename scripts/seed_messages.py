"""造历史数据：默认 300 条，用于 F3/F6/F7 验收。

发送完成后等待归档，再退出两个会话，便于人工用张三/李四双窗口演示。
"""
import argparse
import time

import requests

from _common import BASE_URL, db_conn


def wait_archived(expected, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        with db_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM message")
                total = int(cur.fetchone()["c"])
        if total >= expected:
            return total
        time.sleep(1)
    return total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--nicks", default="张三,李四")
    args = parser.parse_args()

    nicks = [n.strip() for n in args.nicks.split(",") if n.strip()]
    sessions = {}
    for nick in nicks:
        session = requests.Session()
        response = session.post(
            f"{BASE_URL}/login", data={"nickname": nick}, allow_redirects=False, timeout=10
        )
        if response.status_code != 302:
            print(f"{nick} 登录失败：{response.status_code}（可能仍在其他窗口在线）")
            raise SystemExit(1)
        sessions[nick] = session

    sent = 0
    for i in range(args.count):
        nick = nicks[i % len(nicks)]
        content = f"历史消息 {i + 1:03d}：这是用于分页与容量验收的测试数据。"
        response = sessions[nick].post(
            f"{BASE_URL}/api/send", data={"content": content}, timeout=10
        )
        if response.status_code != 200:
            print(f"第 {i + 1} 条发送失败：{response.status_code} {response.text[:120]}")
            raise SystemExit(1)
        sent += 1
        if sent % 50 == 0:
            print(f"已发送 {sent} 条")

    total = wait_archived(args.count)
    for nick, session in sessions.items():
        session.get(f"{BASE_URL}/logout", timeout=10)

    print(f"发送完成：{sent} 条")
    print(f"MySQL 消息总数：{total} 条")
    print(f"已退出 {', '.join(nicks)}，可用双窗口重新登录演示在线状态")


if __name__ == "__main__":
    main()
