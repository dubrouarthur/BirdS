"""Stop a missing file from turning into a positive completion in the portable client."""

import json
import subprocess
import sys
import zipfile

import pytest

from birds import standalone


@pytest.mark.parametrize("task", ["Explain report.docx", "Create ../report.docx", "Create folder/report.docx",
                                  "Generate x.xlsx or y.xlsx", "Write x.xlsx.py", "Create x.docx in the folder Reports",
                                  "Create a script that makes a.pptx", "Crée un guide sur le format docx"])
def test_no_incidental_office_deliverable(task):
    assert standalone.office_target(task) is None


@pytest.mark.parametrize("task", ["Create out.docx.", "Crée out.docx, une note.", "Generate `out.docx`"])
@pytest.mark.parametrize("repair", [True, False])
def test_recheck_in_the_sandbox_without_blindly_running_a_script(monkeypatch, task, repair):
    seen = []

    def rpc(self, name, args):
        if name == "head":
            return {"head": "a"}
        assert name == "office_receipt" and args == {"file": "out.docx"}
        seen.append(name)
        return {"head": "a", "status": "missing"}

    monkeypatch.setattr(standalone.Project, "rpc", rpc)
    requests = []

    def send(payload, timeout):
        requests.append(json.dumps(payload["messages"]))
        return {"choices": [{"message": {"content": "Done."}, "finish_reason": "stop"}]}

    result = standalone.session(task, model="test", effort="default", transport=send, prefix=[], delivery_checkpoints=repair)
    assert result["outstanding"] == result["answer"] == "Office file missing or invalid."
    assert len(requests) == len(seen) == 1 + int(repair)
    if repair:
        assert "package is invalid" in requests[1]


def test_receipt_rejects_empty_packages_and_links(tmp_path):
    path = tmp_path / "out.xlsx"

    def status():
        raw = json.dumps(["office_receipt", {"file": path.name}])
        reply = subprocess.run([sys.executable, "-IB", "-c", standalone.WORKER], cwd=tmp_path, check=True,
                               text=True, input=raw, capture_output=True)
        return json.loads(reply.stdout)["status"]

    assert status() == "missing"
    path.write_bytes(b"")
    assert status() == "missing"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", b"types")
        archive.writestr("_rels/.rels", b"rels")
    assert status() == "missing"
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("xl/workbook.xml", b"workbook")
    assert status() == "present"
    target = path.rename(tmp_path / "another.xlsx")
    path.symlink_to(target)
    assert status() == "missing"
