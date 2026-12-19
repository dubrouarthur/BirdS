"""Model-independent read progress. Run the same session through both distributions."""

import json
import subprocess
import sys

import pytest

from birds import standalone
from birds.canvas.work import _target


def test_distinct_pages_remain_in_context(monkeypatch):
    def rpc(self, name, args):
        return {"head": "a", "output": f"page_marker_{args.get('start', 1)}."}

    monkeypatch.setattr(standalone.Project, "rpc", rpc)
    history = []

    def send(payload, timeout):
        history.append(json.dumps(payload["messages"]))
        if len(history) > 8:
            return {"choices": [{"message": {"content": "Reviewed."}, "finish_reason": "stop"}]}
        args = {"path": "app.py", "start": (len(history) - 1) * 199 + 1}
        call = {"function": {"name": "project_read", "arguments": args}}
        return {"choices": [{"message": {"tool_calls": [call]}, "finish_reason": "tool_calls"}]}

    result = standalone.session("Read eight pages.", model="test", effort="default", transport=send, prefix=[])
    assert result["stop"] == "answer"
    assert len(history) == 9
    for start in range(1, 1500, 199):
        assert f"page_marker_{start}." in history[-1]


def test_both_pagination_schemas_have_consistent_progress():
    assert _target("project_read", {"path": "a", "start": 200}) == _target(
        "project_read", {"path": "a", "from_line": 200})
    assert _target("project_read", {"path": "a"}) == _target("project_read", {"path": "a", "start": 1})
    assert _target("project_write", {"path": "a", "start": 300}) == "project_write:a"


@pytest.mark.parametrize("width", [1, 101, 3200])
def test_page_boundaries_report_exact_resume_line(tmp_path, width):
    (tmp_path / "source.txt").write_text(("v" * width + "\n") * 205)
    cursor = 1
    for _ in range(2):
        data = ["project_read", {"path": "source.txt", "start": cursor}]
        response = subprocess.run([sys.executable, "-IB", "-c", standalone.WORKER], cwd=tmp_path, check=True,
                                  input=json.dumps(data), text=True, capture_output=True)
        text = json.loads(response.stdout)["output"]
        assert len(text) <= 14000
        lines = text.splitlines()[1:]
        marker = lines.pop() if lines and lines[-1].startswith("Next page:") else None
        for line in lines:
            assert line == f"{cursor}: " + "v" * width
            cursor += 1
        if cursor == 206:
            assert marker is None
            return
        assert marker == f"Next page: project_read start={cursor}"
