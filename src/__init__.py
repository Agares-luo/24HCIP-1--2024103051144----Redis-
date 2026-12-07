from datetime import datetime

from flask import Flask, render_template

from .config import Config


def _fmt_time(ms):
    if not ms:
        return ""
    return datetime.fromtimestamp(int(ms) / 1000).strftime("%Y-%m-%d %H:%M:%S")


def create_app(start_worker=True):
    app = Flask(__name__)
    app.config.from_object(Config)
    app.jinja_env.filters["fmt_time"] = _fmt_time

    from .views.auth import auth_bp
    from .views.chat import chat_bp
    from .views.history import history_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(history_bp)

    @app.errorhandler(503)
    def handle_503(err):
        return render_template("error.html", message=getattr(err, "description", "服务暂不可用")), 503

    @app.errorhandler(Exception)
    def handle_unexpected(err):
        from werkzeug.exceptions import HTTPException

        if isinstance(err, HTTPException):
            return err
        app.logger.exception("未处理异常：%s", err)
        return render_template("error.html", message="服务器内部错误，请稍后重试"), 500

    if start_worker:
        from .services.archiver import start_archiver

        start_archiver(app)

    return app
