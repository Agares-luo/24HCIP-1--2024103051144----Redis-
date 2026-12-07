import secrets
from functools import wraps

from flask import (
    Blueprint,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask import make_response

from ..services import persist, realtime

auth_bp = Blueprint("auth", __name__)


def current_nickname():
    token = request.cookies.get(current_app.config["SESSION_COOKIE_NAME"])
    return realtime.get_session(token)


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        nickname = current_nickname()
        if not nickname:
            return redirect(url_for("auth.login"))
        g.nickname = nickname
        g.token = request.cookies.get(current_app.config["SESSION_COOKIE_NAME"])
        return view(*args, **kwargs)

    return wrapper


def api_login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        nickname = current_nickname()
        if not nickname:
            return jsonify({"ok": False, "error": "登录已失效，请重新登录"}), 401
        g.nickname = nickname
        g.token = request.cookies.get(current_app.config["SESSION_COOKIE_NAME"])
        return view(*args, **kwargs)

    return wrapper


def _client_ip():
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    return (request.remote_addr or "")[:45]


def _validate_nickname(raw):
    nickname = (raw or "").strip()
    if not 1 <= len(nickname) <= 32:
        return None, "昵称长度必须为 1 至 32 个字符"
    if any(ord(ch) < 32 for ch in nickname):
        return None, "昵称不能包含控制字符"
    return nickname, None


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if current_nickname():
            return redirect(url_for("chat.index"))
        return render_template("login.html")

    nickname, error = _validate_nickname(request.form.get("nickname"))
    if error:
        return render_template("login.html", error=error, nickname=request.form.get("nickname", "")), 400

    ttl = current_app.config["SESSION_TTL"]
    token = secrets.token_urlsafe(32)

    try:
        added, claimed = realtime.claim_login(nickname, token, ttl)
    except Exception:
        current_app.logger.exception("Redis 登录占位失败")
        return render_template("login.html", error="Redis 暂不可用，请稍后重试", nickname=nickname), 503

    if not claimed:
        return (
            render_template(
                "login.html",
                error="该昵称正在其他窗口使用，请更换昵称或先退出原会话",
                nickname=nickname,
            ),
            409,
        )

    try:
        persist.ensure_account(nickname)
        realtime.set_session(token, nickname, ttl)
        try:
            persist.log_action(nickname, "login", _client_ip())
        except Exception:
            current_app.logger.warning("登录审计写入失败：%s", nickname)
    except Exception:
        current_app.logger.exception("账号落库失败：%s", nickname)
        realtime.logout(nickname, token)
        if added:
            realtime.release_nickname(nickname)
        return render_template("login.html", error="MySQL 暂不可用，暂时无法登录", nickname=nickname), 503

    realtime.touch_online(nickname)
    response = make_response(redirect(url_for("chat.index")))
    response.set_cookie(
        current_app.config["SESSION_COOKIE_NAME"],
        token,
        max_age=ttl,
        httponly=True,
        samesite="Lax",
    )
    return response


@auth_bp.route("/logout")
def logout():
    token = request.cookies.get(current_app.config["SESSION_COOKIE_NAME"])
    nickname = current_nickname()
    if nickname and token:
        try:
            realtime.logout(nickname, token)
            realtime.remove_online(nickname)
            persist.log_action(nickname, "logout", _client_ip())
        except Exception:
            current_app.logger.warning("登出清理失败：%s", nickname)

    response = make_response(redirect(url_for("auth.login")))
    response.delete_cookie(current_app.config["SESSION_COOKIE_NAME"])
    return response
