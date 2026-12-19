"""执行计划事务入口。"""
from __future__ import annotations

import shutil
import time
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document

from app.models.plan import (
    AffectedFile,
    EditPlan,
    ExecutionMode,
    OperationCheckpoint,
    PlanRecord,
)
from app.models.store import VersionMeta
from app.services.execution.context import DocCtx
from app.services.execution.errors import ExecuteError
from app.services.execution.operations import apply_operation
from app.services.execution.primitives import enable_track_revisions
from app.services.store import Session


@dataclass(frozen=True)
class ExecuteResult:
    affected_files: list[AffectedFile] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def execute_plan(
    session: Session,
    record: PlanRecord,
    execution_mode: ExecutionMode = "direct",
) -> ExecuteResult:
    """执行计划：全部成功才提交新版本；失败自动丢弃，源版本不动。"""
    plan: EditPlan = record.plan
    if plan.missing_info:
        raise ExecuteError("计划仍有未澄清项，不能执行")

    involved = _involved_files(plan)
    _validate_base_versions(session, record)
    for fid in involved:
        if fid not in session.files:
            raise ExecuteError(f"文件不存在: {fid}")

    ctxs: dict[str, DocCtx] = {}
    warnings: list[str] = []
    try:
        _open_contexts(session, involved, ctxs)
        changed = _changed_files(plan, involved)
        record.checkpoints = []
        if execution_mode == "tracked":
            for ctx in ctxs.values():
                enable_track_revisions(ctx.doc)
        for index, op in enumerate(plan.operations):
            try:
                _save_checkpoint(session, record, index, op.op, changed, ctxs)
                apply_operation(op, ctxs, warnings, index, execution_mode)
            except ExecuteError as exc:
                exc.op_index = index
                raise
            except Exception as exc:
                raise ExecuteError(f"操作#{index + 1}({op.op}) 执行异常: {exc}", index) from exc

        affected = _commit_changed_files(session, plan, involved, ctxs)
        record.status = "executed"
        record.affected_files = affected
        session.persist()
        return ExecuteResult(affected_files=affected, warnings=warnings)
    except Exception:
        record.status = "failed"
        raise
    finally:
        _cleanup_contexts(ctxs)


def rollback_to_checkpoint(
    session: Session,
    record: PlanRecord,
    before_op_index: int,
) -> ExecuteResult:
    """把受影响文件恢复到某个操作执行前，并生成新版本。"""
    if record.status != "executed":
        raise ExecuteError(f"计划状态为 {record.status}，不能撤回")
    checkpoint = next(
        (cp for cp in record.checkpoints if cp.op_index == before_op_index),
        None,
    )
    if checkpoint is None:
        raise ExecuteError(f"计划 {record.plan_id} 没有操作#{before_op_index + 1} 前的快照")
    affected: list[AffectedFile] = []
    for fid, rel_path in checkpoint.snapshots.items():
        if fid not in session.files:
            raise ExecuteError(f"文件不存在: {fid}")
        snapshot = _resolve_snapshot(session, rel_path)
        if not snapshot.exists():
            raise ExecuteError(f"撤回快照不存在: {rel_path}")
        entry = session.files[fid]
        new_v = entry.commit_version(
            snapshot,
            note=f"撤回到计划 {record.plan_id} 操作#{before_op_index + 1} 之前",
        )
        entry.parse_cache.pop(new_v, None)
        entry.diff_cache.clear()
        affected.append(AffectedFile(file_id=fid, new_version=new_v))
    session.persist()
    return ExecuteResult(affected_files=affected)


def _open_contexts(session: Session, involved: list[str], ctxs: dict[str, DocCtx]) -> None:
    for fid in involved:
        entry = session.files[fid]
        tmp = entry.root / f"tmp_{uuid.uuid4().hex[:8]}.docx"
        shutil.copyfile(entry.docx_path(), tmp)
        ctxs[fid] = DocCtx(fid, Document(str(tmp)), tmp, session.root / "assets", session.assets)


def _commit_changed_files(
    session: Session,
    plan: EditPlan,
    involved: list[str],
    ctxs: dict[str, DocCtx],
) -> list[AffectedFile]:
    changed_files = _changed_files(plan, involved)
    published: list[tuple[str, Path, int]] = []
    try:
        for fid in changed_files:
            entry = session.files[fid]
            ctx = ctxs[fid]
            ctx.save_with_package_updates(ctx.tmp_path)
            _validate_docx(ctx.tmp_path)
            version = entry.max_version + 1
            destination = entry.root / f"v{version}.docx"
            shutil.copyfile(ctx.tmp_path, destination)
            published.append((fid, destination, version))
    except Exception:
        for _, destination, _ in published:
            destination.unlink(missing_ok=True)
        raise

    affected: list[AffectedFile] = []
    now = time.time()
    for fid, _, version in published:
        entry = session.files[fid]
        entry.versions.append(
            VersionMeta(version=version, note=plan.summary[:120], ts=now)
        )
        entry.current_version = version
        entry.parse_cache.pop(version, None)
        entry.diff_cache.clear()
        affected.append(AffectedFile(file_id=fid, new_version=version))
    return affected


def _validate_docx(path: Path) -> None:
    with zipfile.ZipFile(path) as package:
        corrupt_member = package.testzip()
        if corrupt_member:
            raise ExecuteError(f"生成的 DOCX 包损坏: {corrupt_member}")
    Document(str(path))


def _validate_base_versions(session: Session, record: PlanRecord) -> None:
    for fid, expected in record.base_versions.items():
        entry = session.files.get(fid)
        if entry is None:
            raise ExecuteError(f"计划所依据的文件已不存在: {fid}")
        if entry.current_version != expected:
            raise ExecuteError(
                f"计划已过期：{entry.name} 在计划生成后已从 v{expected} 变为 "
                f"v{entry.current_version}，请重新生成计划"
            )


def _save_checkpoint(
    session: Session,
    record: PlanRecord,
    op_index: int,
    op_type: str,
    changed_files: list[str],
    ctxs: dict[str, DocCtx],
) -> None:
    if not changed_files:
        return
    checkpoint_dir = session.root / "checkpoints" / record.plan_id / f"op_{op_index:03d}"
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    snapshots: dict[str, str] = {}
    for fid in changed_files:
        ctx = ctxs[fid]
        snapshot = checkpoint_dir / f"{fid}.docx"
        ctx.save_with_package_updates(snapshot)
        snapshots[fid] = _relative_to_session(session, snapshot)
    record.checkpoints.append(
        OperationCheckpoint(op_index=op_index, op_type=op_type, snapshots=snapshots)
    )


def _relative_to_session(session: Session, path: Path) -> str:
    return path.relative_to(session.root).as_posix()


def _resolve_snapshot(session: Session, rel_path: str) -> Path:
    path = session.root / rel_path
    resolved = path.resolve()
    root = session.root.resolve()
    if root not in resolved.parents and resolved != root:
        raise ExecuteError(f"非法快照路径: {rel_path}")
    return resolved


def _cleanup_contexts(ctxs: dict[str, DocCtx]) -> None:
    for ctx in ctxs.values():
        if ctx.tmp_path.exists():
            try:
                ctx.tmp_path.unlink()
            except OSError:
                pass


def _involved_files(plan: EditPlan) -> list[str]:
    involved: list[str] = []
    for op in plan.operations:
        for fid in (
            getattr(getattr(op, "source", None), "file_id", None),
            getattr(getattr(op, "target", None), "file_id", None),
            getattr(op, "file_id", None),
        ):
            if fid and fid not in involved:
                involved.append(fid)
    return involved


def _changed_files(plan: EditPlan, involved: list[str]) -> list[str]:
    changed: list[str] = []

    def mark(fid: str | None) -> None:
        if fid and fid not in changed:
            changed.append(fid)

    for op in plan.operations:
        if op.op == "copy_blocks":
            mark(op.target.file_id)
        elif op.op == "move_blocks":
            mark(op.target.file_id)
            mark(op.source.file_id)
        elif op.op in ("delete_blocks", "polish_text", "text_to_table", "apply_format_preset"):
            mark(op.source.file_id)
        elif op.op in ("replace_text", "table_to_text", "update_cells", "unmerge_table"):
            mark(op.file_id)
        elif op.op in (
            "insert_paragraphs",
            "insert_image",
            "insert_table",
            "insert_toc",
            "insert_formula",
            "insert_footnote",
            "insert_caption",
        ):
            mark(op.target.file_id)
    return [fid for fid in involved if fid in changed]
