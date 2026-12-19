"""DocPilot 启动入口：python run.py"""
import os

os.environ.setdefault("PYTHONUTF8", "1")

import uvicorn

from app.config import settings
from app.core.logging import configure_logging

if __name__ == "__main__":
    configure_logging("api")
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=False)
