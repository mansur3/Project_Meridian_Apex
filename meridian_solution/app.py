"""Vercel entrypoint. Puts src/ first on the path so the package is imported from this folder (where sql/, models/ and reports/ live),
whether or not Vercel also installs it, and exposes the FastAPI app as `app`.

On Linux it first loads the bundled OpenMP runtime (lib/libgomp.so.1). LightGBM links against it, and Vercel's Python image does not
ship it. The file's own name (soname) is libgomp.so.1, so once it is loaded the dynamic linker treats LightGBM's dependency as met."""
import ctypes
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if sys.platform.startswith("linux"):
    _gomp = HERE / "lib" / "libgomp.so.1"
    if _gomp.is_file():
        ctypes.CDLL(str(_gomp), mode=ctypes.RTLD_GLOBAL)

sys.path.insert(0, str(HERE / "src"))

from meridian.api import app  # noqa: E402,F401
