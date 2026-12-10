import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.getenv("GRADYN_DATA", ROOT / ".data")).resolve()
DATA.mkdir(mode=0o700, exist_ok=True, parents=True)
DATABASE_URL = os.getenv("GRADYN_DATABASE_URL", f"sqlite:///{DATA / 'gradyn.db'}")
SAMPLE = ROOT / "frontend" / "public" / "sample" / "class-8-science.pdf"
MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 30
MAX_IMAGE_PIXELS = 24_000_000
MAX_CLASS_BYTES = 100 * 1024 * 1024
MAX_CLASS_PAGES = 180
