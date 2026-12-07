"""持久服务层：账号、消息归档、审计、历史分页。

本层只访问 MySQL，不参与毫秒级限流。
"""
from ..db import get_conn, ping


def ensure_account(nickname):
    """INSERT IGNORE 保证昵称唯一，返回是否新插入。"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            affected = cur.execute(
                "INSERT IGNORE INTO account (nickname, created_at, last_login_at, status) "
                "VALUES (%s, NOW(), NOW(), 1)",
                (nickname,),
            )
        conn.commit()
        return affected == 1


def touch_account(nickname):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE account SET last_login_at = NOW() WHERE nickname = %s", (nickname,))
        conn.commit()


def account_exists(nickname):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM account WHERE nickname = %s", (nickname,))
            return cur.fetchone() is not None


def all_active_accounts():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT nickname FROM account WHERE status = 1 ORDER BY id")
            return [row["nickname"] for row in cur.fetchall()]


def log_action(nickname, action, ip=None):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO audit_log (nickname, action, ip, created_at) VALUES (%s, %s, %s, NOW())",
                (nickname, action, ip),
            )
        conn.commit()


def archive_batch(messages):
    """批量幂等归档：msg_key 唯一索引保证重复归档被丢弃。"""
    if not messages:
        return 0
    values = [
        (m["key"], m["nickname"], m["content"], int(m["seq"]), int(m["sent_at"]))
        for m in messages
    ]
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT IGNORE INTO message (msg_key, nickname, content, seq, sent_at) "
                "VALUES (%s, %s, %s, %s, %s)",
                values,
            )
        conn.commit()
    return len(values)


def history_page(before_id, limit):
    """主键游标分页：WHERE id < ? ORDER BY id DESC LIMIT ?，不重不漏。"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            if before_id:
                cur.execute(
                    "SELECT id, msg_key, nickname, content, seq, sent_at, archived_at "
                    "FROM message WHERE id < %s ORDER BY id DESC LIMIT %s",
                    (before_id, limit + 1),
                )
            else:
                cur.execute(
                    "SELECT id, msg_key, nickname, content, seq, sent_at, archived_at "
                    "FROM message ORDER BY id DESC LIMIT %s",
                    (limit + 1,),
                )
            rows = cur.fetchall()
    has_more = len(rows) > limit
    page = rows[:limit]
    next_before = page[-1]["id"] if has_more and page else None
    return page, has_more, next_before


def latest_messages(limit):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, msg_key, nickname, content, seq, sent_at, archived_at "
                "FROM message ORDER BY id DESC LIMIT %s",
                (limit,),
            )
            return cur.fetchall()


def max_seq_by_nick():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT nickname, MAX(seq) AS max_seq FROM message GROUP BY nickname")
            return {row["nickname"]: int(row["max_seq"]) for row in cur.fetchall()}


def count_messages():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM message")
            return int(cur.fetchone()["c"])


def count_accounts():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM account")
            return int(cur.fetchone()["c"])


def latency_stats():
    sql = """
        SELECT COUNT(*) AS total,
               ROUND(AVG(TIMESTAMPDIFF(MICROSECOND,
                     FROM_UNIXTIME(sent_at / 1000), archived_at)) / 1000, 2) AS avg_ms,
               ROUND(MAX(TIMESTAMPDIFF(MICROSECOND,
                     FROM_UNIXTIME(sent_at / 1000), archived_at)) / 1000, 2) AS max_ms,
               SUM(CASE WHEN TIMESTAMPDIFF(SECOND,
                     FROM_UNIXTIME(sent_at / 1000), archived_at) > 3 THEN 1 ELSE 0 END) AS over_3s
        FROM message
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchone()
