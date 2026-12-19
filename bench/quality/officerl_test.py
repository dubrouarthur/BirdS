"""Offline regression tests. No real prompts, documents or scoring rules."""
import base64
import io
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import officerl as source


def fixture(app="Word", member=None):
    data = io.BytesIO()
    name, main = ("seed.docx", "word/document.xml") if app == "Word" else ("seed.pptx", "ppt/presentation.xml")
    with ZipFile(data, "w") as archive:
        for part in ("[Content_Types].xml", "_rels/.rels", main):
            archive.writestr(part, "<root/>")
        if member:
            archive.writestr(member, "invalid")
    return name, data.getvalue()


class Development(unittest.TestCase):
    def setUp(self):
        self.name, self.data = fixture()
        self.encoded = base64.b64encode(self.data).decode()
        self.meta = {"app": "Word", "target_name": self.name, "officerl_rules_task_json": "PRIVATE",
                     "seed_files": [{"name": self.name, "content_b64": self.encoded}]}
        prompt = [{"role": "user", "content": "Public brief"}]
        task = {"metadata": self.meta, "prompt": prompt}
        row = {"prompt": prompt, "extra_info": {"tools_kwargs": {"task": task}}}
        self.item = {"row_idx": 3, "row": row, "truncated_cells": []}
        row_hash = source.digest(json.dumps(row, sort_keys=True, separators=(",", ":")).encode())
        self.pin = ("Word", row_hash, source.digest(self.data))

    def test_train_only(self):
        self.assertIn("&split=train&", source.URL)
        self.assertEqual([x[0] for x in source.PINS.values()], ["Word", "PPT", "PPT", "Word"])
        with patch("urllib.request.urlopen") as http:
            with self.assertRaises(ValueError):
                source.fetch(42)
            http.assert_not_called()

    def test_solver_allowlist(self):
        with patch.dict(source.PINS, {3: self.pin}, clear=True), patch("urllib.request.urlopen") as http:
            reply = http.return_value.__enter__.return_value
            reply.headers = {"X-Revision": source.REVISION}
            reply.read.return_value = json.dumps({"rows": [self.item]}).encode()
            self.assertEqual(source.prepare(), {"train-003": (self.name, self.data, "Public brief")})
            self.assertIn("split=train&offset=3&length=1", http.call_args.args[0])

    def test_refuse_drift(self):
        with patch.dict(source.PINS, {3: self.pin}, clear=True):
            for change in ({"row_idx": 4}, {"truncated_cells": ["extra_info"]}, {"row": {}}):
                with self.assertRaises(ValueError):
                    source.verify(3, source.REVISION, json.dumps({"rows": [dict(self.item, **change)]}))
            with self.assertRaises(ValueError):
                source.verify(3, "other", json.dumps({"rows": [self.item]}))

    def test_reject_bad_seeds(self):
        for name, encoded in (("../x.docx", self.encoded), ("x.pptx", self.encoded),
                              ("seed.docx", self.encoded + "!"), ("seed.docx", "TWFu"),
                              ("seed.docx", "x" * 100001)):
            with self.assertRaises(ValueError):
                source.validate_seed(name, encoded, "Word", self.pin[2])
        for member in ("../unexpected", "word/vbaProject.bin"):
            name, data = fixture(member=member)
            with self.assertRaises(ValueError):
                source.validate_seed(name, base64.b64encode(data).decode(), "Word", source.digest(data))

    def test_pptx(self):
        name, data = fixture("PPT")
        self.assertEqual(source.validate_seed(name, base64.b64encode(data).decode(), "PPT", source.digest(data)), data)


if __name__ == "__main__":
    unittest.main()
