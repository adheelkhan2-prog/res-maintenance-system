"""Entry point for gunicorn / PythonAnywhere: `gunicorn wsgi:app`."""
from dotenv import load_dotenv

load_dotenv()

from resfix import create_app  # noqa: E402  (load .env before reading config)

app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
