"""会话 / 文件 / 版本存储。

demo 采用：本地文件系统持久化 + 进程内索引。目录布局：
workspace/{session_id}/{file_id}/v{n}.docx | v{n}.pdf | original.<ext>
接口保持窄口径，后期可平替为 Redis/DB/OSS 实现。
"""
from __future__ import annotations

import shutil
import threading
import time
import logging
import re
import uuid
from pathlib import Path

from app.config import settings
from app.models.store import (
    SessionBrief,
    SessionMeta,
    VersionMeta,
)
from app.services.session.entities import FileEntry, Session, _new_id

META_FILE = "meta.json"
_LOG = logging.getLogger(__name__)


class Store:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()
        self._persist_lock = threading.Lock()
        self._initialize_lock = threading.Lock()
        self._initialized = False

    def initialize(self) -> None:
        """在应用启动阶段加载旧会话并清理过期数据，重复调用无副作用。"""
        if self._initialized:
            return
        with self._initialize_lock:
            if self._initialized:
                return
            self._load_sessions()
            self.cleanup_stale()
            self._initialized = True

    def create_session(self) -> Session:
        sid = _new_id("s")
        root = settings.workspace / sid
        root.mkdir(parents=True, exist_ok=True)
        sess = Session(sid, root, persist_cb=self._persist_session)
        with self._lock:
            self._sessions[sid] = sess
        sess.persist()
        return sess

    def get(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)

    def list_sessions(self) -> list[SessionBrief]:
        sessions = [SessionBrief.model_validate(s.brief()) for s in self._sessions.values()]
        return sorted(sessions, key=lambda s: s.updated_at, reverse=True)

    def drop(self, session_id: str) -> bool:
        with self._lock:
            sess = self._sessions.pop(session_id, None)
        if not sess:
            return False
        shutil.rmtree(sess.root, ignore_errors=True)
        return True

    def cleanup_stale(self, ttl_hours: float | None = None) -> int:
        """清理超过 TTL 未活动的会话目录；ttl<=0 表示禁用。返回清理数。"""
        ttl = settings.session_ttl_hours if ttl_hours is None else ttl_hours
        if ttl <= 0:
            return 0
        deadline = time.time() - ttl * 3600
        stale = [
            sid for sid, s in self._sessions.items()
            if self._last_activity(s) < deadline
        ]
        for sid in stale:
            _LOG.info("清理过期会话(>%sh 未活动): %s", ttl, sid)
            self.drop(sid)
        return len(stale)

    @staticmethod
    def _last_activity(session: Session) -> float:
        meta_path = session.root / META_FILE
        try:
            return meta_path.stat().st_mtime
        except OSError:
            return time.time()  # 无法判定时视为活跃，宁可不删

    def _load_sessions(self) -> None:
        workspace = settings.workspace
        if not workspace.exists():
            return
        for session_dir in (p for p in workspace.iterdir() if p.is_dir()):
            meta_path = session_dir / META_FILE
            if meta_path.exists():
                try:
                    meta = SessionMeta.model_validate_json(
                        meta_path.read_text(encoding="utf-8")
                    )
                except Exception as exc:
                    self._quarantine_bad_meta(meta_path, exc)
                    self._rebuild_from_fs(session_dir)
                    continue
                self._sessions[meta.session_id] = Session.from_meta(
                    meta, session_dir, persist_cb=self._persist_session
                )
            elif any(session_dir.glob("*/v1.docx")):
                # 有文件资产但 meta 缺失（写入中断等）：重建索引避免资产变孤儿
                _LOG.warning("会话缺失 meta.json，从文件系统重建: %s", session_dir.name)
                self._rebuild_from_fs(session_dir)

    def _rebuild_from_fs(self, session_dir: Path) -> None:
        """从目录结构重建最小会话索引：文件与版本可恢复，对话/计划历史丢失。"""
        sess = Session(session_dir.name, session_dir, persist_cb=self._persist_session)
        for file_dir in (p for p in session_dir.iterdir() if p.is_dir()):
            versions = sorted(
                int(m.group(1))
                for f in file_dir.glob("v*.docx")
                if (m := re.fullmatch(r"v(\d+)\.docx", f.name))
            )
            if not versions:
                continue
            entry = FileEntry(file_dir.name, file_dir.name, file_dir, on_change=sess.persist)
            entry.versions = [
                VersionMeta(version=v, note="（索引重建）", ts=file_dir.stat().st_mtime)
                for v in versions
            ]
            entry.current_version = versions[-1]
            sess.files[file_dir.name] = entry
        if sess.files:
            self._sessions[sess.session_id] = sess
            sess.persist()
            _LOG.warning(
                "会话 %s 已重建：恢复 %d 个文件，对话与计划历史不可恢复",
                sess.session_id, len(sess.files),
            )

    def _quarantine_bad_meta(self, meta_path: Path, exc: Exception) -> None:
        bad_path = meta_path.with_name(f"{META_FILE}.corrupt.{int(time.time())}")
        try:
            meta_path.replace(bad_path)
            _LOG.warning("会话元数据损坏，已隔离: %s -> %s (%s)", meta_path, bad_path, exc)
        except OSError:
            _LOG.exception("会话元数据损坏且隔离失败: %s", meta_path)

    def _persist_session(self, session: Session) -> None:
        meta_json = session.to_meta().model_dump_json()
        with self._persist_lock:
            if self._write_meta_with_retry(session, meta_json):
                return
        _LOG.error("会话 %s 持久化失败：已重试仍无法写入", session.session_id)

    def _write_meta_with_retry(self, session: Session, meta_json: str) -> bool:
        session.root.mkdir(parents=True, exist_ok=True)
        meta_path = session.root / META_FILE
        last_exc: OSError | None = None
        for attempt in range(4):
            tmp_path = session.root / f"{META_FILE}.{uuid.uuid4().hex}.tmp"
            try:
                tmp_path.write_text(meta_json, encoding="utf-8")
                tmp_path.replace(meta_path)
                return True
            except OSError as exc:
                last_exc = exc
                self._safe_unlink(tmp_path)
                time.sleep(0.05 * (attempt + 1))
        if last_exc:
            _LOG.error(
                "会话 %s 持久化失败",
                session.session_id,
                exc_info=(type(last_exc), last_exc, last_exc.__traceback__),
            )
        return False

    @staticmethod
    def _safe_unlink(path: Path) -> None:
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass


store = Store()
