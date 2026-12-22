"""WSGI entry point for Vercel and other managed Python hosts."""
import os
from pathlib import Path
import sys

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
if os.environ.get("VERCEL") == "1":
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/goal-ai-matplotlib")

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from src.app import app
