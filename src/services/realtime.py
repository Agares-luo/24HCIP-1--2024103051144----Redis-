"""实时服务层：昵称占位、会话、热消息、在线状态、限流。

所有“判断 + 写入”都通过单条 Redis 命令或 Lua 脚本完成，避免先读后写。
本层不访问 MySQL。
"""
import hashlib
import json
import time

from flask import current_app

from ..redis_client import get_redis

KEY_NICKNAMES = "chat:nicknames"
KEY_HOT = "chat:hot"
KEY_PENDING = "chat:pending"
KEY_ONLINE = "chat:online"
KEY_LAST_ACTIVE = "chat:last_active"
KEY_HOT_LOCK = "chat:hot:lock"

TOKEN_PREFIX = "chat:token:"
NICK_TOKEN_PREFIX = "chat:nicktoken:"
SEQ_PREFIX = "chat:seq:"
RATELIMIT_PREFIX = "chat:ratelimit:"


def token_key(token):
    return f"{TOKEN_PREFIX}{token}"


def nick_token_key(nickname):
    return f"{NICK_TOKEN_PREFIX}{nickname}"


def seq_key(nickname):
    return f"{SEQ_PREFIX}{nickname}"


# 昵称占位 + 单会话占位：SADD 与 SET NX 在同一脚本内完成。
_LOGIN_LUA = """
local added = redis.call('SADD', KEYS[1], ARGV[1])
local ok = redis.call('SET', KEYS[2], ARGV[2], 'NX', 'EX', ARGV[3])
if not ok then
  if added == 1 then
    redis.call('SREM', KEYS[1], ARGV[1])
  end
  return {added, 0}
end
return {added, 1}
"""

# 发送消息：生成序号、写热窗口、裁剪到 200、写待归档队列，全部原子完成。
_PUSH_LUA = """
local seq = redis.call('INCR', KEYS[3])
local msg = cjson.encode({
  key = ARGV[1] .. ':' .. seq,
  nickname = ARGV[1],
  content = ARGV[2],
  seq = seq,
  sent_at = tonumber(ARGV[3])
})
redis.call('LPUSH', KEYS[1], msg)
redis.call('LTRIM', KEYS[1], 0, tonumber(ARGV[4]))
redis.call('LPUSH', KEYS[2], msg)
return msg
"""

# 登出：仅当昵称令牌仍指向当前令牌时才删除，避免误删新会话。
_LOGOUT_LUA = """
local cur = redis.call('GET', KEYS[2])
if cur == ARGV[1] then
  redis.call('DEL', KEYS[2])
end
redis.call('DEL', KEYS[1])
return 1
"""

# 在线快照：原子清理超时成员以及 Set、Hash 中的残缺数据。
_ONLINE_SNAPSHOT_LUA = """
local cutoff = tonumber(ARGV[1])
local active = {}
local seen = {}
local times = redis.call('HGETALL', KEYS[2])
for i = 1, #times, 2 do
  local nickname = times[i]
  local last_active = tonumber(times[i + 1])
  seen[nickname] = true
  if redis.call('SISMEMBER', KEYS[1], nickname) == 0 then
    redis.call('HDEL', KEYS[2], nickname)
  elseif (not last_active) or last_active <= cutoff then
    redis.call('SREM', KEYS[1], nickname)
    redis.call('HDEL', KEYS[2], nickname)
  else
    table.insert(active, nickname)
  end
end
local members = redis.call('SMEMBERS', KEYS[1])
for _, nickname in ipairs(members) do
  if not seen[nickname] then
    redis.call('SREM', KEYS[1], nickname)
  end
end
return active
"""

_login_script = None
_push_script = None
_logout_script = None
_online_snapshot_script = None


def _scripts():
    global _login_script, _push_script, _logout_script
    if _login_script is None:
        r = get_redis()
        _login_script = r.register_script(_LOGIN_LUA)
        _push_script = r.register_script(_PUSH_LUA)
        _logout_script = r.register_script(_LOGOUT_LUA)
    return _login_script, _push_script, _logout_script


def claim_login(nickname, token, ttl):
    """原子占位。返回 (是否首次占用昵称, 是否成功取得会话)。"""
    login_script, _, _ = _scripts()
    added, ok = login_script(
        keys=[KEY_NICKNAMES, nick_token_key(nickname)],
        args=[nickname, token, ttl],
        client=get_redis(),
    )
    return int(added), int(ok)


def release_nickname(nickname):
    get_redis().srem(KEY_NICKNAMES, nickname)


def set_session(token, nickname, ttl):
    r = get_redis()
    r.set(token_key(token), nickname, ex=ttl)


def get_session(token):
    """校验令牌并滑动续期（30 分钟无操作失效）。"""
    if not token:
        return None
    r = get_redis()
    nickname = r.get(token_key(token))
    if not nickname:
        return None
    ttl = current_app.config["SESSION_TTL"]
    pipe = r.pipeline()
    pipe.expire(token_key(token), ttl)
    pipe.expire(nick_token_key(nickname), ttl)
    pipe.execute()
    return nickname


def logout(nickname, token):
    _, _, logout_script = _scripts()
    logout_script(
        keys=[token_key(token), nick_token_key(nickname)],
        args=[token],
        client=get_redis(),
    )


def check_rate_limit(nickname, content, seconds):
    """SET NX EX 实现“120 秒内同一昵称同一内容只允许一次”。

    返回 0 表示放行；返回剩余秒数表示被拒。
    """
    digest = hashlib.sha1(f"{nickname}\x1f{content}".encode("utf-8")).hexdigest()
    key = f"{RATELIMIT_PREFIX}{nickname}:{digest}"
    r = get_redis()
    if r.set(key, "1", nx=True, ex=seconds):
        return 0
    ttl = r.ttl(key)
    return ttl if ttl and ttl > 0 else seconds


def make_message(nickname, content, seq, sent_at):
    return {
        "key": f"{nickname}:{seq}",
        "nickname": nickname,
        "content": content,
        "seq": int(seq),
        "sent_at": int(sent_at),
    }


def push_message(nickname, content):
    """写热窗口 + 待归档队列，返回落库前可展示的消息体。"""
    _, push_script, _ = _scripts()
    sent_at = int(time.time() * 1000)
    raw = push_script(
        keys=[KEY_HOT, KEY_PENDING, seq_key(nickname)],
        args=[nickname, content, sent_at, current_app.config["HOT_WINDOW"] - 1],
        client=get_redis(),
    )
    return json.loads(raw)


def recent_messages(limit):
    items = get_redis().lrange(KEY_HOT, 0, limit - 1)
    messages = []
    for item in items:
        try:
            messages.append(json.loads(item))
        except (ValueError, TypeError):
            continue
    return messages


def hot_len():
    return int(get_redis().llen(KEY_HOT))


def pending_len():
    return int(get_redis().llen(KEY_PENDING))


def backfill_hot(rows):
    """旁路缓存回源：Redis 为空时，只回填最近 200 条，不能灌全量历史。"""
    r = get_redis()
    if r.llen(KEY_HOT) > 0:
        return 0
    if not r.set(KEY_HOT_LOCK, "1", nx=True, ex=10):
        return 0
    try:
        if r.llen(KEY_HOT) > 0:
            return 0
        payloads = []
        for row in reversed(rows):  # rows 为 id 倒序，反转为旧->新
            payloads.append(
                json.dumps(
                    make_message(row["nickname"], row["content"], row["seq"], row["sent_at"]),
                    ensure_ascii=False,
                )
            )
        if payloads:
            pipe = r.pipeline()
            pipe.lpush(KEY_HOT, *payloads)
            pipe.ltrim(KEY_HOT, 0, current_app.config["HOT_WINDOW"] - 1)
            pipe.execute()
        return len(payloads)
    finally:
        r.delete(KEY_HOT_LOCK)


def touch_online(nickname):
    """登录、发消息、轮询、心跳都会刷新在线时间。"""
    timeout = current_app.config["ONLINE_TIMEOUT_SECONDS"]
    now = time.time()
    r = get_redis()
    pipe = r.pipeline()
    pipe.sadd(KEY_ONLINE, nickname)
    pipe.hset(KEY_LAST_ACTIVE, nickname, now)
    pipe.expire(KEY_ONLINE, timeout * 2)
    pipe.expire(KEY_LAST_ACTIVE, timeout * 2)
    pipe.execute()


def online_snapshot():
    global _online_snapshot_script
    timeout = current_app.config["ONLINE_TIMEOUT_SECONDS"]
    cutoff = time.time() - timeout
    r = get_redis()
    if _online_snapshot_script is None:
        _online_snapshot_script = r.register_script(_ONLINE_SNAPSHOT_LUA)
    members = _online_snapshot_script(
        keys=[KEY_ONLINE, KEY_LAST_ACTIVE],
        args=[cutoff],
        client=r,
    )
    members = sorted(members)
    return {"count": len(members), "members": members}


def remove_online(nickname):
    r = get_redis()
    pipe = r.pipeline()
    pipe.srem(KEY_ONLINE, nickname)
    pipe.hdel(KEY_LAST_ACTIVE, nickname)
    pipe.execute()
