from flask import Blueprint, current_app, g, jsonify, redirect, render_template, request, url_for

from ..services import persist, realtime
from .auth import api_login_required, current_nickname, login_required

chat_bp = Blueprint("chat", __name__)


@chat_bp.route("/")
def index():
    if current_nickname():
        return redirect(url_for("chat.chat"))
    return redirect(url_for("auth.login"))


@chat_bp.route("/chat")
@login_required
def chat():
    realtime.touch_online(g.nickname)
    messages = realtime.recent_messages(current_app.config["FIRST_SCREEN_LIMIT"])

    if not messages:
        try:
            rows = persist.latest_messages(current_app.config["HOT_WINDOW"])
            realtime.backfill_hot(rows)
            messages = realtime.recent_messages(current_app.config["FIRST_SCREEN_LIMIT"])
        except Exception:
            current_app.logger.warning("热消息回源 MySQL 失败，继续展示空窗口")

    return render_template(
        "chat.html",
        messages=messages,
        online=realtime.online_snapshot(),
        db_ok=persist.ping(),
    )


@chat_bp.route("/api/send", methods=["POST"])
@api_login_required
def api_send():
    payload = request.get_json(silent=True) or request.form
    content = (payload.get("content") or "").strip()
    if not content:
        return jsonify({"ok": False, "error": "消息内容不能为空"}), 400
    if len(content) > 500:
        return jsonify({"ok": False, "error": "单条消息不能超过 500 字"}), 400

    wait = realtime.check_rate_limit(
        g.nickname, content, current_app.config["RATE_LIMIT_SECONDS"]
    )
    if wait:
        return (
            jsonify({"ok": False, "error": f"同一内容 120 秒内只能发送一次，请等待 {wait} 秒"}),
            429,
        )

    message = realtime.push_message(g.nickname, content)
    realtime.touch_online(g.nickname)
    return jsonify({"ok": True, "message": message})


@chat_bp.route("/api/messages")
@api_login_required
def api_messages():
    realtime.touch_online(g.nickname)
    return jsonify(
        {
            "ok": True,
            "messages": realtime.recent_messages(current_app.config["FIRST_SCREEN_LIMIT"]),
            "online": realtime.online_snapshot(),
            "hot_len": realtime.hot_len(),
        }
    )


@chat_bp.route("/api/heartbeat", methods=["POST"])
@api_login_required
def api_heartbeat():
    realtime.touch_online(g.nickname)
    return jsonify({"ok": True, "online": realtime.online_snapshot()})


@chat_bp.route("/api/status")
def api_status():
    return jsonify({"ok": True, "db_ok": persist.ping()})
