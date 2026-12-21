"""Entry point for `flask run` and production servers (gunicorn wsgi:app)."""
from dotenv import load_dotenv

load_dotenv()

from parkezy import create_app  # noqa: E402

app = create_app()
