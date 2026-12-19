"""Vercel entrypoint. Puts src/ first on the path so the package is imported from this folder (where sql/, models/ and reports/ live),
whether or not Vercel also installs it, and exposes the FastAPI app as `app`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from meridian.api import app  # noqa: E402,F401
