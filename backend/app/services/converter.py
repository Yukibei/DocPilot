"""LibreOffice headless 格式转换：.doc → .docx、.docx → .pdf。

Windows 中文路径注意：soffice 对含中文/空格路径偶发问题，统一走 ASCII 临时目录中转。
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

from app.config import settings

# soffice 同一时刻只允许一个实例做转换（headless 多实例会互相踢 profile），全局锁串行化
_soffice_lock = threading.Lock()


class ConvertError(RuntimeError):
    pass


def _run_soffice(src: Path, out_dir: Path, target_fmt: str, timeout: int = 180) -> Path:
    soffice = settings.soffice
    if not soffice:
        raise ConvertError("未找到 LibreOffice(soffice)，请安装或在 .env 配置 SOFFICE_PATH")

    profile_dir = out_dir / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        soffice,
        "--headless",
        "--norestore",
        "--nolockcheck",
        f"-env:UserInstallation={profile_dir.as_uri()}",
        "--convert-to",
        target_fmt,
        "--outdir",
        str(out_dir),
        str(src),
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, timeout=timeout, encoding="utf-8", errors="replace"
        )
    except subprocess.TimeoutExpired as exc:
        raise ConvertError(f"转换超时({timeout}s)") from exc

    ext = target_fmt.split(":")[0]
    produced = out_dir / (src.stem + f".{ext}")
    if proc.returncode != 0 or not produced.exists():
        raise ConvertError(
            f"soffice 转换失败 rc={proc.returncode}: {(proc.stderr or proc.stdout or '')[:500]}"
        )
    return produced


def _convert(src: Path, dst: Path, target_fmt: str) -> Path:
    """经 ASCII 临时目录中转，规避中文路径问题。"""
    with _soffice_lock:
        with tempfile.TemporaryDirectory(prefix="docpilot_") as tmp:
            tmp_dir = Path(tmp)
            tmp_src = tmp_dir / f"in_{uuid.uuid4().hex[:8]}{src.suffix.lower()}"
            shutil.copyfile(src, tmp_src)
            produced = _run_soffice(tmp_src, tmp_dir, target_fmt)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(produced, dst)
    return dst


def doc_to_docx(src: Path, dst: Path) -> Path:
    """.doc（或其他 Writer 可读格式）→ .docx"""
    return _convert(src, dst, "docx:MS Word 2007 XML")


def docx_to_pdf(src: Path, dst: Path) -> Path:
    if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
        return dst  # 版本文件不可变，存在即缓存命中
    return _convert(src, dst, "pdf:writer_pdf_Export")
