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
        todos = args.get("todos") if isinstance(args, dict) else None
        if not isinstance(todos, list) or not all(isinstance(t, dict) for t in todos):
            return None
        completed = [i for i, t in enumerate(todos) if t.get("status") in ("completed", "done")]
        if not any("blockedBy" in todos[i] for i in completed):
            return cls(len(completed), len(todos))

        # Qwen references tasks by exact string ID. Unknown or ambiguous IDs cannot prove a prerequisite.
        index = {}
        for i, task in enumerate(todos):
            key = task.get("id")
            if isinstance(key, str) and 0 < len(key) <= 500 and key.strip():
                index[key] = i if key not in index else None

        ready, waiting, children = [], {}, {}
        for i in completed:
            deps = todos[i].get("blockedBy", [])
            if (not isinstance(deps, list) or any(not isinstance(d, str) or index.get(d) is None for d in deps)
                    or len(set(deps)) != len(deps)):
                continue
            if not deps:
                ready.append(i)
                continue
            waiting[i] = len(deps)
            for dep in deps:
                children.setdefault(index[dep], []).append(i)

        # Credit a completed row only after every prerequisite has itself earned credit. Cycles and
        # open chains stay unresolved without recursion, and independent work still counts.
        done = 0
        while ready:
            done += 1
            for child in children.get(ready.pop(), ()):
                waiting[child] -= 1
                if not waiting[child]:
                    ready.append(child)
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


def timeout_choices(lang, *, office=False):
    """Offer an editable next request. Never replay a command or a write on timeout."""
    if lang == "en":
        resume = ("Resume my last document request from the latest available file. Keep my edits, finish only "
                  "the missing changes and check the result." if office else resume_chip(lang)["prompt"])
        return [{"label": "Resume", "kind": "fill", "prompt": resume},
                {"label": "Review progress", "kind": "fill",
                 "prompt": "Without changing anything, show what was saved and what remains to be done."}]
    resume = ("Reprends ma demande sur le dernier fichier disponible. Conserve mes retouches, termine uniquement "
              "les modifications manquantes et vérifie le résultat." if office else resume_chip(lang)["prompt"])
    return [{"label": "Reprendre", "kind": "fill", "prompt": resume},
            {"label": "Faire le point", "kind": "fill",
             "prompt": "Sans rien modifier, indique ce qui a été enregistré et ce qui reste à faire."}]
