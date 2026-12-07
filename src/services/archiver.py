"""归档机制：把 Redis 待归档队列批量、幂等地写入 MySQL。

MySQL 不可用时保留 pending 队列，恢复后自动追平。
"""
import json
import threading
import time

from flask import current_app

from ..redis_client import get_redis
from . import persist
from .realtime import KEY_PENDING

# 原子地移除列表尾部 n 条（新消息从头部 LPUSH，尾部就是最老的待归档消息）。
_TRIM_TAIL_LUA = """
local n = tonumber(ARGV[1])
local len = redis.call('LLEN', KEYS[1])
if len == 0 then
  return 0
end
if n >= len then
  redis.call('DEL', KEYS[1])
else
  redis.call('LTRIM', KEYS[1], 0, len - n - 1)
end
return 1
"""

_trim_script = None


def _trim_tail(n):
    global _trim_script
    r = get_redis()
    if _trim_script is None:
        _trim_script = r.register_script(_TRIM_TAIL_LUA)
    _trim_script(keys=[KEY_PENDING], args=[n], client=r)


def archive_once():
    cfg = current_app.config
    r = get_redis()
    limit = cfg["ARCHIVE_BATCH"]
    raw_items = r.lrange(KEY_PENDING, -limit, -1)
    if not raw_items:
        return 0
    # pending 以 LPUSH 写入，LRANGE 尾部是“新->旧”；反转后按发送时间正序落库，
    # 保证 MySQL 自增 id 的顺序与发送顺序一致。
    raw_items.reverse()

    messages = []
    for raw in raw_items:
        try:
            messages.append(json.loads(raw))
        except (ValueError, TypeError):
            continue
    if not messages:
        _trim_tail(len(raw_items))
        return 0

    persist.archive_batch(messages)
    _trim_tail(len(raw_items))
    return len(messages)


def _loop(app):
    with app.app_context():
        while True:
            try:
                archived = archive_once()
                time.sleep(0.05 if archived else app.config["ARCHIVE_INTERVAL"])
            except Exception as exc:  # MySQL 故障时保留 pending，稍后重试
                app.logger.warning("归档失败，保留待归档队列：%s", exc)
                time.sleep(max(app.config["ARCHIVE_INTERVAL"], 2.0))


def start_archiver(app):
    if app.config.get("_ARCHIVER_STARTED"):
        return
    app.config["_ARCHIVER_STARTED"] = True
    thread = threading.Thread(target=_loop, args=(app,), name="archiver", daemon=True)
    thread.start()
