"""Production entry point for gunicorn (see Procfile).

Flask-SocketIO in "threading" mode with simple-websocket needs exactly ONE gunicorn worker process
(Socket.IO rooms live in that process) and uses threads for concurrency:

    gunicorn --workers 1 --threads 100 --bind 0.0.0.0:$PORT wsgi:app

Startup refuses to run in production without strong SECRET_KEY / JWT_SECRET_KEY and a PostgreSQL
DATABASE_URL (see app/config/settings.py).
"""
from app import create_app, socketio  # noqa: F401  (socketio is bound to the app inside create_app)

app = create_app()
