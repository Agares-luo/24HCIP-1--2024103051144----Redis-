import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Config:
    """应用配置：全部来自环境变量，敏感值只放在本地 .env。"""

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")

    MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
    MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
    MYSQL_USER = os.getenv("MYSQL_USER", "chat_app")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
    MYSQL_DB = os.getenv("MYSQL_DB", "chatroom")

    REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
    REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
    REDIS_DB = int(os.getenv("REDIS_DB", "0"))

    FLASK_HOST = os.getenv("FLASK_HOST", "127.0.0.1")
    FLASK_PORT = int(os.getenv("FLASK_PORT", "5000"))

    SESSION_COOKIE_NAME = "chat_token"
    SESSION_TTL = int(os.getenv("SESSION_TTL", "1800"))
    RATE_LIMIT_SECONDS = int(os.getenv("RATE_LIMIT_SECONDS", "120"))
    ONLINE_TIMEOUT_SECONDS = int(os.getenv("ONLINE_TIMEOUT_SECONDS", "600"))

    HOT_WINDOW = 200
    FIRST_SCREEN_LIMIT = 20
    HISTORY_PAGE_SIZE = 20
    ARCHIVE_BATCH = 100
    ARCHIVE_INTERVAL = 1.0
