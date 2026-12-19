"""会话、文件与版本的进程内实体。"""
from __future__ import annotations

import threading
import time
import uuid
import shutil
from pathlib import Path
from typing import Callable, Literal

from app.models.agent_run import AgentRun
from app.models.plan import PlanRecord
from app.models.store import (
    ActivityMeta,
    AssetBrief,
    AssetMeta,
    FileBrief,
    FileMeta,
    ExecutionStepMeta,
    MessageMeta,
    PlanBrief,
    SessionBrief,
    SessionMeta,
    VersionMeta,
)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


class FileEntry:
    def __init__(
        self,
        file_id: str,
        name: str,
        root: Path,
        on_change: Callable[[], None] | None = None,
    ):
        self.file_id = file_id
        self.name = name
        self.root = root
        self.current_version = 1
        self.versions: list[VersionMeta] = []
        self.parse_cache: dict[int, dict[str, object]] = {}
        self.tool_cache: dict[tuple[object, ...], str] = {}
        self.diff_cache: dict[tuple[int, int], dict[str, object]] = {}
        self._on_change = on_change

    def docx_path(self, version: int | None = None) -> Path:
        v = version or self.current_version
        return self.root / f"v{v}.docx"

    def pdf_path(self, version: int | None = None) -> Path:
        v = version or self.current_version
        return self.root / f"v{v}.pdf"

    def next_version_path(self) -> Path:
        return self.root / f"v{self.max_version + 1}.docx"

    @property
    def max_version(self) -> int:
        return max((v.version for v in self.versions), default=0)

    def add_version(self, note: str) -> int:
        v = self.max_version + 1
        self.versions.append(VersionMeta(version=v, note=note, ts=time.time()))
        self.current_version = v
        self._notify_changed()
        return v

    def commit_version(
        self,
        source: Path,
        note: str,
        *,
        move: bool = False,
        notify: bool = True,
    ) -> int:
        """先落位 DOCX，再推进版本元数据，避免持久化半成品版本。"""
        version = self.max_version + 1
        destination = self.docx_path(version)
        if move:
            source.replace(destination)
        else:
            shutil.copyfile(source, destination)
        self.versions.append(VersionMeta(version=version, note=note, ts=time.time()))
        self.current_version = version
        if notify:
            self._notify_changed()
        return version

    def set_current_version(self, version: int) -> None:
        self.current_version = version
        self._notify_changed()

    def brief(self) -> dict[str, object]:
        current_path = self.docx_path()
        return FileBrief(
            file_id=self.file_id,
            name=self.name,
            size_bytes=current_path.stat().st_size if current_path.exists() else 0,
            current_version=self.current_version,
            versions=self.versions,
        ).model_dump()

    def to_meta(self) -> FileMeta:
        return FileMeta.model_validate(self.brief())

    @classmethod
    def from_meta(
        cls,
        meta: FileMeta,
        root: Path,
        on_change: Callable[[], None] | None = None,
    ) -> "FileEntry":
        entry = cls(meta.file_id, meta.name, root, on_change=on_change)
        entry.current_version = meta.current_version
        entry.versions = list(meta.versions)
        return entry

    def _notify_changed(self) -> None:
        if self._on_change:
            self._on_change()


class Session:
    def __init__(
        self,
        session_id: str,
        root: Path,
        persist_cb: Callable[["Session"], None] | None = None,
    ):
        self.session_id = session_id
        self.root = root
        self.files: dict[str, FileEntry] = {}
        self.assets: dict[str, AssetMeta] = {}
        self.messages: list[MessageMeta] = []
        self.activities: list[ActivityMeta] = []
        self.plans: dict[str, PlanRecord] = {}
        self.runs: dict[str, AgentRun] = {}
        self.updated_at = 0.0
        self.lock = threading.Lock()
        self._persist_cb = persist_cb

    def add_file(self, name: str) -> FileEntry:
        fid = _new_id("f")
        froot = self.root / fid
        froot.mkdir(parents=True, exist_ok=True)
        entry = FileEntry(fid, name, froot, on_change=self.persist)
        self.files[fid] = entry
        self.persist()
        return entry

    def add_asset(
        self,
        name: str,
        content_type: str,
        size: int,
        extension: str,
        kind: Literal["image", "reference"] = "image",
        extracted_text: str = "",
    ) -> AssetMeta:
        aid = _new_id("a")
        asset = AssetMeta(
            asset_id=aid,
            kind=kind,
            name=name,
            content_type=content_type,
            size=size,
            extension=extension,
            extracted_text=extracted_text,
            text_chars=len(extracted_text),
        )
        (self.root / "assets").mkdir(parents=True, exist_ok=True)
        self.assets[aid] = asset
        self.persist()
        return asset

    def add_activity(
        self,
        stage: str,
        title: str,
        detail: str = "",
        status: Literal["running", "completed", "failed"] = "completed",
    ) -> ActivityMeta:
        item = ActivityMeta(
            activity_id=_new_id("act"),
            stage=stage,
            title=title,
            detail=detail,
            status=status,
            ts=time.time(),
        )
        self.activities.append(item)
        self.activities = self.activities[-300:]
        self.persist()
        return item

    def asset_path(self, asset_id: str) -> Path:
        asset = self.assets[asset_id]
        return self.root / "assets" / f"{asset.asset_id}{asset.extension}"

    def reference_text_path(self, asset_id: str) -> Path:
        return self.root / "assets" / f"{asset_id}.extracted.txt"

    def read_reference_text(self, asset_id: str) -> str:
        asset = self.assets[asset_id]
        if asset.extracted_text:
            return asset.extracted_text
        path = self.reference_text_path(asset_id)
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def remove_file(self, file_id: str) -> None:
        self.files.pop(file_id, None)
        self.persist()

    def add_message(
        self,
        role: Literal["user", "assistant"],
        content: str,
        plan_id: str | None = None,
        execution_steps: list[ExecutionStepMeta] | None = None,
    ) -> MessageMeta:
        msg = MessageMeta(
            message_id=_new_id("m"),
            role=role,
            content=content,
            plan_id=plan_id,
            execution_steps=execution_steps or [],
            ts=time.time(),
        )
        self.messages.append(msg)
        self.persist()
        return msg

    def add_plan(self, record: PlanRecord) -> None:
        if not record.base_versions:
            file_ids: set[str] = set()
            for operation in record.plan.operations:
                for file_id in (
                    getattr(getattr(operation, "source", None), "file_id", None),
                    getattr(getattr(operation, "target", None), "file_id", None),
                    getattr(operation, "file_id", None),
                ):
                    if file_id in self.files:
                        file_ids.add(file_id)
            record.base_versions = {
                file_id: self.files[file_id].current_version for file_id in file_ids
            }
        self.plans[record.plan_id] = record
        self.persist()

    def brief(self) -> dict[str, object]:
        return SessionBrief(
            session_id=self.session_id,
            updated_at=self.updated_at,
            files=[FileBrief.model_validate(f.brief()) for f in self.files.values()],
            assets=[
                AssetBrief(
                    asset_id=a.asset_id,
                    kind=a.kind,
                    name=a.name,
                    content_type=a.content_type,
                    size=a.size,
                    text_chars=a.text_chars or len(a.extracted_text),
                    source_complete=a.source_complete,
                    page_count=a.page_count,
                    missing_text_pages=a.missing_text_pages,
                ).model_dump()
                for a in self.assets.values()
            ],
            activity_count=len(self.activities),
            message_count=len(self.messages),
            plans={
                pid: PlanBrief(status=r.status, summary=r.plan.summary)
                for pid, r in self.plans.items()
            },
        ).model_dump()

    def persist(self) -> None:
        if self._persist_cb:
            self._persist_cb(self)

    def to_meta(self) -> SessionMeta:
        self.updated_at = time.time()
        return SessionMeta(
            session_id=self.session_id,
            updated_at=self.updated_at,
            files=[f.to_meta() for f in self.files.values()],
            assets=list(self.assets.values()),
            messages=self.messages,
            activities=self.activities,
            plans=list(self.plans.values()),
            runs=list(self.runs.values()),
        )

    @classmethod
    def from_meta(
        cls,
        meta: SessionMeta,
        root: Path,
        persist_cb: Callable[["Session"], None] | None = None,
    ) -> "Session":
        sess = cls(meta.session_id, root, persist_cb=persist_cb)
        sess.updated_at = meta.updated_at
        sess.assets = {a.asset_id: a for a in meta.assets}
        sess.messages = list(meta.messages)
        sess.activities = list(meta.activities)
        sess.plans = {p.plan_id: p for p in meta.plans}
        sess.runs = {run.run_id: run for run in meta.runs}
        for file_meta in meta.files:
            froot = root / file_meta.file_id
            sess.files[file_meta.file_id] = FileEntry.from_meta(
                file_meta, froot, on_change=sess.persist
            )
        return sess
