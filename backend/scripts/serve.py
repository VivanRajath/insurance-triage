"""Updates the database, adds the demo users and the guide, then serves the API: python -m scripts.serve

One process instead of three, because loading Python's packages is the slow part of a start on a small server."""
import sys
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config

from app.config import get_settings
from app.db import SessionLocal
from scripts.seed import seed_core

if __name__ == "__main__":
    if len(get_settings().demo_password) < 10:
        sys.exit("Set DEMO_PASSWORD (10+ characters) first")
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    with SessionLocal() as session:
        seed_core(session, get_settings().demo_password)
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)
