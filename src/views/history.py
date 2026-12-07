import pymysql
from flask import Blueprint, current_app, g, render_template, request

from ..services import persist, realtime
from .auth import login_required

history_bp = Blueprint("history", __name__)


@history_bp.route("/history")
@login_required
def history():
    realtime.touch_online(g.nickname)

    before_id = request.args.get("before_id", type=int)
    page_size = current_app.config["HISTORY_PAGE_SIZE"]

    try:
        rows, has_more, next_before = persist.history_page(before_id, page_size)
    except pymysql.MySQLError:
        current_app.logger.exception("历史查询失败（MySQL 不可用）")
        return render_template("history_down.html"), 503

    return render_template(
        "history.html",
        rows=rows,
        has_more=has_more,
        next_before=next_before,
        is_oldest=not has_more,
        before_id=before_id,
        page_size=page_size,
    )
