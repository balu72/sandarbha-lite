"""Local development server entry point."""

import os

from .api import create_app

app = create_app()


if __name__ == "__main__":
    app.run(
        host=os.getenv("SANDARBHA_HOST", "127.0.0.1"),
        port=int(os.getenv("SANDARBHA_PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "0") == "1",
    )
