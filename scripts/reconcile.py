"""N4 / 交付红线：对比 Redis 与 MySQL，输出差异并判断对账是否通过。"""
import json
import time

from _common import BASE_URL  # noqa: F401  确保项目根目录在 sys.path 中
from src import create_app
from src.redis_client import get_redis
from src.services import persist, realtime


def parse_hot(raw_items):
    keys = set()
    for raw in raw_items:
        try:
            keys.add(json.loads(raw)["key"])
        except (ValueError, TypeError, KeyError):
            keys.add("<malformed>")
    return keys


def snapshot(app):
    r = get_redis()

    accounts = set(persist.all_active_accounts())
    redis_nicks = set(r.smembers(realtime.KEY_NICKNAMES))
    nick_diff = len(accounts - redis_nicks) + len(redis_nicks - accounts)

    db_keys = {row["msg_key"] for row in persist.latest_messages(app.config["HOT_WINDOW"])}
    hot_keys = parse_hot(r.lrange(realtime.KEY_HOT, 0, -1))
    pending_keys = parse_hot(r.lrange(realtime.KEY_PENDING, 0, -1))
    pending = len(pending_keys)

    missing = db_keys - hot_keys
    extra = hot_keys - db_keys - pending_keys
    message_diff = len(missing) + len(extra)

    seq_diff = 0
    for nickname, max_seq in persist.max_seq_by_nick().items():
        cached = r.get(realtime.seq_key(nickname))
        if cached is None or int(cached) != max_seq:
            seq_diff += 1

    hot_len = r.llen(realtime.KEY_HOT)
    over_limit = hot_len > app.config["HOT_WINDOW"]

    print(f"账号昵称：{len(accounts)} 个，Redis 昵称：{len(redis_nicks)} 个")
    print(f"MySQL 最近 200 条：{len(db_keys)} 条，Redis 热窗口：{hot_len} 条")
    print(f"待归档消息：{pending} 条（不计入差异）")
    print(f"昵称差异 {nick_diff} 个、消息差异 {message_diff} 条、序号差异 {seq_diff} 个")
    if over_limit:
        print(f"热窗口超限：{hot_len} > {app.config['HOT_WINDOW']}")
    if message_diff:
        print(f"  缺失样例：{sorted(missing)[:5]}")
        print(f"  多余样例：{sorted(extra)[:5]}")

    return nick_diff == 0 and message_diff == 0 and seq_diff == 0 and pending == 0 and not over_limit


def main():
    app = create_app(start_worker=False)
    with app.app_context():
        # 归档线程可能正在提交最后一批，重试两次以避开瞬时窗口。
        passed = False
        for attempt in range(3):
            passed = snapshot(app)
            if passed:
                break
            if attempt < 2:
                print("检测到差异，等待 1.2 秒后复核……")
                time.sleep(1.2)
        print("对账通过" if passed else "对账失败")
        raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
