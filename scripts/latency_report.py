"""N3：统计消息从发送到落库的归档时延。"""
from _common import BASE_URL  # noqa: F401  确保项目根目录在 sys.path 中
from src import create_app
from src.redis_client import get_redis
from src.services import persist, realtime


def main():
    app = create_app(start_worker=False)
    with app.app_context():
        stats = persist.latency_stats()
        r = get_redis()

        print(f"已归档消息：{stats['total']} 条")
        print(f"平均归档时延：{stats['avg_ms']} ms")
        print(f"最大归档时延：{stats['max_ms']} ms")
        print(f"超过 3 秒：{stats['over_3s']} 条（要求 0）")
        print(f"当前热窗口：{r.llen(realtime.KEY_HOT)} 条（上限 {app.config['HOT_WINDOW']}）")
        print(f"待归档队列：{r.llen(realtime.KEY_PENDING)} 条")

        passed = int(stats["over_3s"] or 0) == 0 and int(stats["total"] or 0) > 0
        print("PASS" if passed else "FAIL")
        raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
