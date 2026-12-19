"""端到端链路测试（真实 LLM）：
上传 A(.doc)+B(.docx) → 对话提出"复制+润色"需求 → 接收 EditPlan → 确认执行 → 校验产物 → 下载。
运行：先用 bash scripts/backend/start.sh 启动服务，再执行 bash scripts/backend/e2e.sh。
"""
import json
import shutil
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

BASE = "http://127.0.0.1:8000/api"
SAMPLE = Path(__file__).resolve().parents[2] / Path("动车组零部件采购（技术部分）.doc")
CACHED = Path(__file__).parent / "_cache_sample.docx"


def req(method: str, path: str, body: dict | None = None) -> dict:
    r = urllib.request.Request(
        BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(r, timeout=600) as resp:
        return json.loads(resp.read())["data"]


def upload(sid: str, path: Path, name: str) -> dict:
    boundary = "----docpilotboundary"
    data = path.read_bytes()
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="files"; filename="{name}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8")
    body = head + data + f"\r\n--{boundary}--\r\n".encode()
    r = urllib.request.Request(
        f"{BASE}/sessions/{sid}/files", method="POST", data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(r, timeout=600) as resp:
        return json.loads(resp.read())["data"][0]


def chat_sse(sid: str, message: str) -> dict:
    """返回 {plan_id, plan} 或 {text}。"""
    r = urllib.request.Request(
        f"{BASE}/sessions/{sid}/chat", method="POST",
        data=json.dumps({"message": message}).encode(),
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
    )
    result: dict = {}
    with urllib.request.urlopen(r, timeout=600) as resp:
        event = None
        for raw in resp:
            line = raw.decode("utf-8").rstrip("\n")
            if line.startswith("event: "):
                event = line[7:].strip()
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                if event == "status":
                    print(f"  [status] {data['stage']}: {data['detail'][:80]}")
                elif event == "plan":
                    result = {"plan_id": data["plan_id"], "plan": data["plan"]}
                elif event == "final_text":
                    result.setdefault("text", data["text"])
                elif event == "error":
                    raise RuntimeError("SSE error: " + data["message"])
    return result


def main() -> None:
    # 准备 B 文档
    from docx import Document
    b_path = Path(__file__).parent / "_target_b.docx"
    doc = Document()
    doc.add_heading("采购评审报告", level=0)
    doc.add_heading("一、项目概述", level=1)
    doc.add_paragraph("本报告用于对动车组零部件采购（技术部分）进行评审汇总，评审依据为招标文件。")
    doc.add_heading("二、供应商产品情况", level=1)
    doc.add_paragraph("供应商提供的产品清单如下：")
    doc.add_heading("三、评审结论", level=1)
    doc.add_paragraph("综合评审意见：合格。")
    doc.save(str(b_path))

    sid = req("POST", "/sessions")["session_id"]
    print("session:", sid)

    if not CACHED.exists():
        from app.services import converter
        converter.doc_to_docx(SAMPLE, CACHED)
    t0 = time.time()
    fa = upload(sid, CACHED, "动车组零部件采购（技术部分）.docx")
    fb = upload(sid, b_path, "采购评审报告.docx")
    print(f"上传完成 {time.time()-t0:.1f}s  A={fa['file_id']}  B={fb['file_id']}")
    a_struct = req("GET", f"/sessions/{sid}/files/{fa['file_id']}/structure")
    b_struct = req("GET", f"/sessions/{sid}/files/{fb['file_id']}/structure")
    print(f"解析完成 A={a_struct['block_count']}块  B={b_struct['block_count']}块")

    print("\n>>> 对话：跨文档复制表格 + 润色")
    t0 = time.time()
    r = chat_sse(
        sid,
        "把《动车组零部件采购（技术部分）》里 C1-1 技术规格建议书部分那张产品清单表"
        "（就是有 产品名称/产品代号/数量 列的那张 9 行的表）复制到《采购评审报告》"
        "的'供应商提供的产品清单如下'这句话后面。然后把《采购评审报告》里'综合评审意见'"
        "那一段润色得更正式详细一些。",
    )
    print(f"规划耗时 {time.time()-t0:.1f}s")
    assert "plan_id" in r, f"未产出计划: {r.get('text', '')[:300]}"
    plan = r["plan"]
    print("计划:", plan["summary"])
    for op in plan["operations"]:
        print("  -", json.dumps(op, ensure_ascii=False)[:150])
    if plan["missing_info"]:
        print("  missing_info:", [m["question"] for m in plan["missing_info"]])

    print("\n>>> 确认执行")
    t0 = time.time()
    answers = {m["key"]: (m["options"][0] if m.get("options") else "按你的理解处理") for m in plan["missing_info"]}
    result = req("POST", f"/sessions/{sid}/plans/{r['plan_id']}/confirm", {"answers": answers})
    print(f"执行耗时 {time.time()-t0:.1f}s ->", json.dumps(result, ensure_ascii=False)[:300])
    assert result.get("executed"), f"未执行: {result}"

    # 校验产物
    aff = result["affected_files"]
    struct = req("GET", f"/sessions/{sid}/files/{fb['file_id']}/structure")
    tbls = [b for b in struct["blocks"] if b["kind"] == "tbl"]
    texts = "\n".join(b.get("text", "") for b in struct["blocks"])
    print(f"\nB 文档现有 {struct['block_count']} 块, {len(tbls)} 张表")
    for t in tbls:
        print("  表格", t["id"], f"{t['rows']}x{t['cols']}", t["preview"][0] if t["preview"] else "")
    assert any(t["rows"] == 9 and t["cols"] == 3 for t in tbls), "9x3 产品清单表未复制过来"
    print("\n润色后的评审结论段：")
    for b in struct["blocks"]:
        if "评审意见" in b.get("text", "") or "综合评审" in b.get("text", ""):
            print("  ", b["text"][:200])

    # 下载
    url = f"{BASE}/sessions/{sid}/files/{fb['file_id']}/download"
    out = Path(__file__).parent / "_e2e_result.docx"
    with urllib.request.urlopen(url, timeout=120) as resp:
        out.write_bytes(resp.read())
    print(f"\n下载 OK: {out} ({out.stat().st_size//1024}KB)")
    print("\n[OK] 端到端（真实 LLM）链路全部通过")


if __name__ == "__main__":
    main()
