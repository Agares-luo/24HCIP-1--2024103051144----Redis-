"""F4：同一昵称 120 秒内重复内容被拒，不同内容放行。"""
import requests

from _common import BASE_URL, unique_nick


def main():
    nickname = unique_nick("限流")
    session = requests.Session()
    login = session.post(
        f"{BASE_URL}/login", data={"nickname": nickname}, allow_redirects=False, timeout=10
    )
    if login.status_code != 302:
        print(f"登录失败：{login.status_code}")
        raise SystemExit(1)

    content = "限流验证：同一条消息"
    first = session.post(f"{BASE_URL}/api/send", data={"content": content}, timeout=10)
    second = session.post(f"{BASE_URL}/api/send", data={"content": content}, timeout=10)
    third = session.post(f"{BASE_URL}/api/send", data={"content": content + "（不同内容）"}, timeout=10)

    print(f"第一次：{first.status_code}")
    print(f"第二次：{second.status_code}  {second.json().get('error', '')}")
    print(f"第三次（不同内容）：{third.status_code}")

    passed = first.status_code == 200 and second.status_code == 429 and third.status_code == 200
    print("PASS" if passed else "FAIL")
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
