"""Store 持久化冒烟测试：验证 meta.json 可恢复会话索引。"""
from __future__ import annotations

import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings
from app.models.plan import EditPlan, PlanRecord


def main() -> None:
    old_workspace = settings.workspace_dir
    with tempfile.TemporaryDirectory(prefix="docpilot_store_") as tmp:
        settings.workspace_dir = tmp

        from app.services.store import Store

        first = Store()
        sess = first.create_session()
        entry = sess.add_file("持久化测试.docx")
        (entry.root / "v1.docx").write_bytes(b"placeholder")
        entry.add_version("初始导入")
        sess.add_message("user", "请测试持久化")

        plan = EditPlan(summary="持久化测试计划")
        sess.add_plan(PlanRecord(plan_id="p_store", plan=plan))
        sess.add_message("assistant", "这是可恢复的计划卡片", plan_id="p_store")
        entry.add_version("第二版")
        entry.set_current_version(1)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda _: sess.persist(), range(32)))
        assert not list(sess.root.glob("meta.json.*.tmp")), "并发持久化不应残留临时 meta"
        assert not (sess.root / "meta.json.tmp").exists(), "不应继续使用固定 meta 临时文件名"

        broken_root = Path(tmp) / "broken_session"
        broken_root.mkdir()
        broken_meta = broken_root / "meta.json"
        broken_meta.write_text("{bad json", encoding="utf-8")
        # 损坏会话内仍有文件资产 → 应从文件系统重建索引
        (broken_root / "f_rebuild").mkdir()
        (broken_root / "f_rebuild" / "v1.docx").write_bytes(b"x")
        (broken_root / "f_rebuild" / "v2.docx").write_bytes(b"y")

        # meta 完全缺失但有文件资产（写入中断场景）→ 同样重建
        orphan_root = Path(tmp) / "orphan_session"
        (orphan_root / "f_orphan").mkdir(parents=True)
        (orphan_root / "f_orphan" / "v1.docx").write_bytes(b"z")

        restored_store = Store()
        restored_store.initialize()
        restored = restored_store.get(sess.session_id)
        assert restored is not None, "未恢复会话"
        assert restored.messages[0].content == "请测试持久化", "消息未恢复"
        assert restored.messages[1].plan_id == "p_store", "消息关联计划未恢复"
        assert "p_store" in restored.plans, "计划未恢复"
        assert restored.brief()["message_count"] == 2, "会话摘要消息数未恢复"
        listed = restored_store.list_sessions()
        assert any(s.session_id == sess.session_id for s in listed), "历史会话列表未包含已恢复会话"

        restored_entry = restored.files.get(entry.file_id)
        assert restored_entry is not None, "文件索引未恢复"
        assert restored_entry.name == "持久化测试.docx", "文件名未恢复"
        assert restored_entry.current_version == 1, "当前版本指针未恢复"
        assert len(restored_entry.versions) == 2, "版本历史未恢复"
        assert (restored_entry.root / "meta.json").exists() is False, "文件目录不应写 meta"
        assert (restored.root / "meta.json").exists(), "会话 meta.json 未写入"
        assert list(broken_root.glob("meta.json.corrupt.*")), "损坏 meta.json 未生成隔离文件"

        rebuilt = restored_store.get("broken_session")
        assert rebuilt is not None, "损坏会话未从文件系统重建"
        assert rebuilt.files["f_rebuild"].current_version == 2, "重建后版本指针应指向最新"
        assert len(rebuilt.files["f_rebuild"].versions) == 2, "重建后版本数不对"
        assert (broken_root / "meta.json").exists(), "重建后应重新写出合法 meta.json"

        orphan = restored_store.get("orphan_session")
        assert orphan is not None, "缺 meta 的会话未重建"
        assert "f_orphan" in orphan.files, "孤儿文件资产未恢复"

        # TTL 清理：0/负值禁用；用极小正 TTL 强制全部过期
        assert restored_store.cleanup_stale(0) == 0, "ttl=0 不应清理"
        assert restored_store.cleanup_stale(-1) == 0, "负 ttl 不应清理"
        time.sleep(0.05)
        cleaned = restored_store.cleanup_stale(0.01 / 3600)  # 0.01 秒
        assert cleaned >= 3, f"TTL 过期应清理全部会话，实际 {cleaned}"
        assert restored_store.get(sess.session_id) is None, "过期会话应被清理"

    settings.workspace_dir = old_workspace
    print("[OK] Store 持久化冒烟测试全部通过（含损坏隔离/FS重建/TTL清理）")


if __name__ == "__main__":
    main()
