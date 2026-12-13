"""Counts from the private CLI's latest acknowledged todo snapshot. Never retain task text or ids."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Progress:
    done: int
    total: int

    @classmethod
    def from_step(cls, step):
        if not cls.accepted(step):
            return None
        return cls.from_args(step.get("arguments") or {})

    @staticmethod
    def accepted(step):
        # A Qwen hook may veto a change in a regular tool result.
        return (step["tool"] == "todo_write" and step["status"] == "done"
                and not str(step.get("preview") or "").startswith(
                    ("Todo creation blocked:", "Todo completion blocked:", "Failed to modify todos.")))

    @classmethod
    def from_args(cls, args):
        todos = args.get("todos")
        if not isinstance(todos, list) or not all(isinstance(t, dict) for t in todos):
            return None
        done = sum(t.get("status") in ("completed", "done") for t in todos)
        return cls(done, len(todos))

    @classmethod
    def restore(cls, row):
        data = row.get("plan")
        if isinstance(data, dict):
            done, total = data.get("done"), data.get("total")
            if type(done) is int and type(total) is int and 0 <= done <= total:
                return cls(done, total)
        return None

    @property
    def open(self):
        return self.done < self.total

    def snapshot(self):
        return {"done": self.done, "total": self.total}

    def summary(self, lang):
        if not self.total:
            return "Plan cleared" if lang == "en" else "Plan effacé"
        return f"Plan · {self.done} / {self.total}"

    def notice(self, lang):
        if lang == "en":
            return f"The plan is still open. Bird checked off {self.done} of {self.total} steps."
        return f"Le plan reste ouvert. Bird a coché {self.done} étape{'s' if self.done > 1 else ''} sur {self.total}."


def resume_chip(lang):
    """Rebuild the checklist from the request and actual files, never replay the previous commands blindly."""
    if lang == "en":
        return {"label": "Resume the plan",
                "prompt": "Continue this project. Compare the saved files with my last request, finish only the "
                          "remaining steps and verify the result."}
    return {"label": "Reprendre le plan",
            "prompt": "Reprends ce projet. Compare les fichiers enregistrés à ma dernière demande, termine "
                      "uniquement les étapes restantes et vérifie le résultat."}
