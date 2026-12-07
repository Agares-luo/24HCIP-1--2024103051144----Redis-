"""N4：Redis 被清空后，从 MySQL 重建昵称集合、最近 200 条热消息和消息序号。"""
import json

from _common import BASE_URL  # noqa: F401  确保项目根目录在 sys.path 中
from src import create_app
from src.redis_client import get_redis
from src.services import persist, realtime


def main():
    app = create_app(start_worker=False)
    with app.app_context():
        r = get_redis()

        r.delete(realtime.KEY_NICKNAMES, realtime.KEY_HOT)
        for key in r.scan_iter(f"{realtime.SEQ_PREFIX}*"):
            r.delete(key)

        accounts = persist.all_active_accounts()
        if accounts:
            r.sadd(realtime.KEY_NICKNAMES, *accounts)

        rows = persist.latest_messages(app.config["HOT_WINDOW"])
        if rows:
            payloads = [
                json.dumps(
                    realtime.make_message(row["nickname"], row["content"], row["seq"], row["sent_at"]),
                    ensure_ascii=False,
                )
                for row in reversed(rows)
            ]
            pipe = r.pipeline()
            pipe.lpush(realtime.KEY_HOT, *payloads)
            pipe.ltrim(realtime.KEY_HOT, 0, app.config["HOT_WINDOW"] - 1)
            pipe.execute()

        seqs = persist.max_seq_by_nick()
        if seqs:
            pipe = r.pipeline()
            for nickname, max_seq in seqs.items():
                pipe.set(realtime.seq_key(nickname), max_seq)
            pipe.execute()

        print(f"昵称集合 {len(accounts)} 个")
        print(f"热消息窗口 {r.llen(realtime.KEY_HOT)} 条")
        print(f"消息序号 {len(seqs)} 个昵称")
        pending = r.llen(realtime.KEY_PENDING)
        if pending:
            print(f"注意：仍有 {pending} 条待归档消息，不在本次 MySQL 重建范围内")


if __name__ == "__main__":
    main()
