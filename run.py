from src import create_app
from src.config import Config

app = create_app()

if __name__ == "__main__":
    app.run(
        host=Config.FLASK_HOST,
        port=Config.FLASK_PORT,
        debug=False,
        threaded=True,
        use_reloader=False,
    )
