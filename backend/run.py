"""Local development server.

    cd "D:\\DTI PROJECT\\backend"
    python run.py                      # http://localhost:5000, debug OFF
    $env:FLASK_DEBUG = "1"; python run.py   # debug + auto-reload (local machine only)

Production uses gunicorn with wsgi.py (see Procfile), never this file.
"""
import os

from app import create_app, socketio
from app.config.settings import settings

app = create_app()

if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "5000"))
    socketio.run(
        app,
        host=host,
        port=port,
        debug=settings.DEBUG,
        use_reloader=settings.DEBUG,
        # The Werkzeug development server is refused in production; use gunicorn (Procfile) there.
        allow_unsafe_werkzeug=not settings.IS_PRODUCTION,
    )
