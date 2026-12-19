"""模板填充接口冒烟测试。"""
from __future__ import annotations

import io
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from fastapi.testclient import TestClient

from app.config import settings


def make_jinja_template(path: Path) -> None:
    doc = Document()
    doc.add_heading("采购确认函", level=1)
    doc.add_paragraph("供应商：{{ company_name }}")
    doc.add_paragraph("项目：{{ project_name }}")
    doc.add_paragraph("金额：{{ amount }}")
    doc.save(str(path))


def make_mailmerge_template(path: Path) -> None:
    doc = Document()
    doc.add_paragraph("客户：")
    paragraph = doc.paragraphs[0]
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), " MERGEFIELD customer_name \\* MERGEFORMAT ")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "«customer_name»"
    run.append(text)
    field.append(run)
    paragraph._p.append(field)
    doc.save(str(path))


def response_data(resp):
    assert resp.status_code < 400, resp.text
    payload = resp.json()
    assert payload["code"] == 0, payload
    return payload["data"]


def upload_docx(client: TestClient, sid: str, path: Path) -> str:
    with path.open("rb") as f:
        resp = client.post(
            f"/api/sessions/{sid}/files",
            files=[("files", (path.name, f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))],
        )
    return response_data(resp)[0]["file_id"]


def doc_text(blob: bytes) -> str:
    doc = Document(io.BytesIO(blob))
    return "\n".join(p.text for p in doc.paragraphs)


def main() -> None:
    old_workspace = settings.workspace_dir
    with tempfile.TemporaryDirectory(prefix="docpilot_tpl_") as tmp:
        settings.workspace_dir = tmp
        from app.main import app

        client = TestClient(app)
        sid = response_data(client.post("/api/sessions"))["session_id"]

        jinja_path = Path(tmp) / "采购确认函模板.docx"
        make_jinja_template(jinja_path)
        jinja_fid = upload_docx(client, sid, jinja_path)

        detected = response_data(client.post(
            f"/api/sessions/{sid}/template/detect",
            json={"file_id": jinja_fid},
        ))
        assert detected["engine"] == "docxtpl", detected
        assert {f["name"] for f in detected["fields"]} == {
            "amount",
            "company_name",
            "project_name",
        }

        filled = response_data(client.post(
            f"/api/sessions/{sid}/template/fill",
            json={
                "template_file_id": jinja_fid,
                "output_name": "采购确认函-单条.docx",
                "data": {
                    "company_name": "华东装备有限公司",
                    "project_name": "动车组备件采购",
                    "amount": 128000,
                },
            },
        ))
        out_fid = filled["file"]["file_id"]
        content = client.get(f"/api/sessions/{sid}/files/{out_fid}/content").content
        assert "华东装备有限公司" in doc_text(content)
        assert filled["engine"] == "docxtpl"

        batch_resp = client.post(
            f"/api/sessions/{sid}/template/batch",
            json={
                "template_file_id": jinja_fid,
                "output_name": "批量确认函.zip",
                "rows": [
                    {"output_name": "确认函.docx", "data": {"company_name": "甲公司", "project_name": "A项目", "amount": 1}},
                    {"output_name": "确认函.docx", "data": {"company_name": "乙公司", "project_name": "B项目", "amount": 2}},
                ],
            },
        )
        assert batch_resp.status_code == 200, batch_resp.text
        with zipfile.ZipFile(io.BytesIO(batch_resp.content)) as zf:
            names = sorted(zf.namelist())
            assert names == ["确认函.docx", "确认函_2.docx"], names
            assert "乙公司" in doc_text(zf.read("确认函_2.docx"))

        merge_path = Path(tmp) / "客户模板.docx"
        make_mailmerge_template(merge_path)
        merge_fid = upload_docx(client, sid, merge_path)
        merge_detected = response_data(client.post(
            f"/api/sessions/{sid}/template/detect",
            json={"file_id": merge_fid},
        ))
        assert merge_detected["engine"] == "mailmerge", merge_detected
        assert merge_detected["fields"][0]["name"] == "customer_name"

        merge_filled = response_data(client.post(
            f"/api/sessions/{sid}/template/fill",
            json={
                "template_file_id": merge_fid,
                "data": {"customer_name": "中车客户"},
            },
        ))
        merge_out_fid = merge_filled["file"]["file_id"]
        merge_content = client.get(f"/api/sessions/{sid}/files/{merge_out_fid}/content").content
        assert "中车客户" in doc_text(merge_content)

    settings.workspace_dir = old_workspace
    print("[OK] 模板填充接口冒烟测试通过（detect/fill/batch，含双引擎）")


if __name__ == "__main__":
    main()
