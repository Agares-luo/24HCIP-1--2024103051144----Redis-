import redis
from flask import current_app

_client = None


def get_redis():
    global _client
    if _client is None:
        cfg = current_app.config
        _client = redis.Redis(
            host=cfg["REDIS_HOST"],
            port=cfg["REDIS_PORT"],
            db=cfg["REDIS_DB"],
            decode_responses=True,
            socket_timeout=3,
            socket_connect_timeout=3,
            health_check_interval=30,
        )
    return _client


def reset_client():
    """测试或切换配置时重建连接。"""
    global _client
    _client = None
