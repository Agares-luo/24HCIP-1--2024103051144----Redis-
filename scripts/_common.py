import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BASE_URL = os.getenv("CHAT_BASE_URL", "http://127.0.0.1:5000")


def unique_nick(prefix="测试"):
    suffix = str(int(time.time() * 1000))[-8:]
    return f"{prefix}{suffix}"[:32]


def db_conn():
    import pymysql
    from src.config import Config

    return pymysql.connect(
        host=Config.MYSQL_HOST,
        port=Config.MYSQL_PORT,
        user=Config.MYSQL_USER,
        password=Config.MYSQL_PASSWORD,
        database=Config.MYSQL_DB,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )
