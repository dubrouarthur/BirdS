"""Python state kept between the ``run_python`` calls of one conversation, on Bird Runner, with no runner change.

Each call of ``run_python`` is a new Python process on the runner (deploy/runner/runner.py ``_LAUNCH``): a model that
reuses a variable, a function or an import of its previous call fails with a ``NameError`` (live probe of the 35B,
10/12/2026: 2 runs of 4). Claude (REPL state), ChatGPT (Jupyter) and Kimi (IPython) keep that state; Bird now does too.

How: the harness sends the model's program inside a small wrapper (``wrap``), run by the runner's usual launcher in
the conversation's own session folder (one per conversation, kept 30 min after its last use):

- before the program, what the previous runs kept is put back from ``.bird_state/`` (a hidden folder of the session,
  never listed nor handed over): the modules imported (imported again), the top-level ``def`` / ``class`` (their
  source executed again), the other values (each unpickled on its own; one that fails is dropped, not the rest);
- the program runs as ``__main__`` with its own name ``.bird_run.py``: tracebacks, warnings and ``pyfix`` see its own
  lines, never the wrapper's; as in a notebook cell, the value of a last bare expression (``sum(x)`` without
  ``print``) is printed (its ``repr``; not ``None``, not a plot call's artists). Live, the 35B ended a program on such
  a line and, the output empty, wrote a number it had not computed (3 of the 4 wrong follow-ups of 10/12/2026);
- after it, even when it raised (as in Jupyter), what can be kept is saved: values over 32 MB (100 MB in all), open
  files, generators, sockets, figures are not, and the model is told so (``note``);
- the wrapper's last stdout line is ``\\x1eBIRD-STATE {json}``: the harness removes it from the output (``split``,
  ``LiveFilter``) and reads it strictly (names only). The pickle is written and read only inside the session's own
  sandbox; the harness never unpickles anything.

Off by default (``enabled``): the model profile's ``py_state`` switch, or ``BIRD_PY_STATE=0|1``, which wins. Off, the
program sent is the model's own, byte for byte. The local mode (no runner) keeps no state.
"""

from __future__ import annotations

import base64
import json
import os
import re

MARK = "\x1eBIRD-STATE "  # the wrapper's last stdout line (« record separator », never typed by hand)
TTL_MIN = 30  # the runner keeps a session folder 30 min after its last use (RUNNER_SESSION_TTL_S)
MAX_ONE_MB, MAX_ALL_MB = 32, 100  # a value larger than this is not kept; nor beyond this in all

_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,40}$")
_REASON = re.compile(r"^[\w -]{1,40}$")
_MARKED = re.compile("\x1eBIRD-STATE [^\n]*\n?")


def enabled(cfg) -> bool:
    """State kept between runs: ``BIRD_PY_STATE`` ('0' / '1') when set, else the profile's ``py_state`` (off)."""
    env = os.environ.get("BIRD_PY_STATE", "").strip()
    if env in ("0", "1"):
        return env == "1"
    return bool(getattr(cfg, "py_state", False))


# The wrapper. ``{SRC}``: the model's program, base64. Everything lives in one function: the program's namespace is a
# fresh module ``__main__`` (so instances of its classes pickle), nothing of the wrapper is visible in it.
_WRAPPER = r'''def __bird_state__():
    import ast, base64, builtins, importlib, io, json, linecache, os, pickle, shutil, sys, traceback, types
    SRC = base64.b64decode("{SRC}").decode("utf-8")
    D, ONE, ALL = ".bird_state", {ONE} * 1048576, {ALL} * 1048576
    info = {{"kept": [], "dropped": {{}}, "restored": [], "reset": False}}
    mod = types.ModuleType("__main__")
    g = mod.__dict__
    g.update(__file__=".bird_run.py", __builtins__=builtins)
    sys.modules["__main__"] = mod
    mods, defs, kept_defs, restored = {{}}, {{}}, {{}}, {{}}

    def reset():
        shutil.rmtree(D, ignore_errors=True)
        try:
            os.remove(D)
        except OSError:
            pass
        info["reset"] = True

    def run_def(name, src):
        fn = "<earlier run: %s>" % name
        linecache.cache[fn] = (len(src), None, src.splitlines(True), fn)
        exec(compile(src, fn, "exec"), g)

    # ------------------------------------------------------------------ restore
    if os.path.lexists(D):
        try:
            if not os.path.isdir(D) or os.path.islink(D):
                raise ValueError("not a folder")
            p = os.path.join(D, "modules.json")
            mods = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {{}}
            p = os.path.join(D, "defs.json")
            defs = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {{}}
            p = os.path.join(D, "values.pkl")
            blobs = pickle.load(open(p, "rb")) if os.path.exists(p) else {{}}
            if not (isinstance(mods, dict) and isinstance(defs, dict) and isinstance(blobs, dict)):
                raise ValueError("bad state")
        except Exception:
            mods, defs, blobs = {{}}, {{}}, {{}}
            reset()
        for name, m in mods.items():
            try:
                g[name] = importlib.import_module(str(m))
                restored[name] = g[name]
            except Exception:
                info["dropped"][name] = "import failed"
        __import__("sys")  # an import statement: the runner's figure watch sees matplotlib if it came back
        # defs and values may need each other (a decorator kept as a value, an instance of a kept class): passes
        # until one puts nothing more back
        todo_defs = {{str(k): str(v) for k, v in defs.items()}}
        todo_vals = dict(blobs)
        while todo_defs or todo_vals:
            moved = False
            for name, src in list(todo_defs.items()):
                try:
                    run_def(name, src)
                except Exception:
                    continue
                restored[name], kept_defs[name], moved = g.get(name), src, True
                del todo_defs[name]
            for name, blob in list(todo_vals.items()):
                try:
                    g[name] = pickle.loads(blob)
                except Exception:
                    continue
                restored[name], moved = g[name], True
                del todo_vals[name]
            if not moved:
                break
        for name in [*todo_defs, *todo_vals]:
            info["dropped"][name] = "could not be restored"
        info["restored"] = sorted(restored)

    # ------------------------------------------------------------------ run
    linecache.cache[".bird_run.py"] = (len(SRC), None, SRC.splitlines(True), ".bird_run.py")
    tree = ast.parse(SRC, ".bird_run.py")
    last = None
    if tree.body and isinstance(tree.body[-1], ast.Expr):  # as in a notebook cell: the last bare expression is shown
        last = compile(ast.Expression(tree.body.pop().value), ".bird_run.py", "eval")
    code = compile(tree, ".bird_run.py", "exec")
    codes = (code, last)
    failed = exit_with = None
    try:
        exec(code, g)
        if last is not None:
            shown = eval(last, g)
            drawn = [shown] if not isinstance(shown, (list, tuple)) else list(shown)
            if shown is not None and not (drawn and all(
                    (type(x).__module__ or "").startswith("matplotlib") for x in drawn)):  # a plot call: the figure
                print(repr(shown))
    except SystemExit as e:
        exit_with = e
    except BaseException as e:
        failed = e

    # ------------------------------------------------------------------ save (also after an error, as in Jupyter)
    try:
        own = {{}}
        try:
            body = ast.parse(SRC).body
        except Exception:
            body = []
        lines = SRC.splitlines(True)
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                start = min([d.lineno for d in node.decorator_list] + [node.lineno])
                own[node.name] = "".join(lines[start - 1:node.end_lineno])
            elif (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                  and isinstance(node.value, ast.Lambda)):
                own[node.targets[0].id] = "".join(lines[node.lineno - 1:node.end_lineno])
            else:
                for t in ast.walk(node):  # rebound after its def: the def no longer names it
                    if isinstance(t, ast.Name) and isinstance(t.ctx, ast.Store):
                        own.pop(t.id, None)
                    elif isinstance(t, ast.alias):
                        own.pop((t.asname or t.name).split(".")[0], None)
        new_mods, new_defs, blobs, total = {{}}, {{}}, {{}}, 0
        for name, v in list(g.items()):
            if name.startswith("__") and name.endswith("__"):
                continue
            if isinstance(v, types.ModuleType):
                new_mods[name] = v.__name__
                continue
            if getattr(v, "__module__", None) == "__main__" and (callable(v) or isinstance(v, type)):
                if name in own:
                    new_defs[name] = own[name]
                    continue
                if name in kept_defs and restored.get(name) is v:
                    new_defs[name] = kept_defs[name]
                    continue
            t = type(v)
            why = None
            if isinstance(v, io.IOBase):
                why = "open file"
            elif isinstance(v, (types.GeneratorType, types.CoroutineType, types.AsyncGeneratorType)):
                why = "generator"
            elif (t.__module__ or "").split(".")[0] == "matplotlib":
                why = "figure"
            elif (t.__module__ or "").split(".")[0] in ("socket", "_socket", "threading", "_thread", "sqlite3"):
                why = "connection or lock"
            else:
                size = 0
                try:
                    if hasattr(v, "memory_usage") and hasattr(v, "columns"):
                        size = int(v.memory_usage(deep=True).sum())
                    elif hasattr(v, "memory_usage"):
                        size = int(v.memory_usage(deep=True))
                    elif isinstance(getattr(v, "nbytes", None), int):
                        size = v.nbytes
                except Exception:
                    size = 0
                if size > ONE:
                    why = "too large"
                else:
                    try:
                        blob = pickle.dumps(v, protocol=5)
                    except Exception:
                        why = "not picklable " + t.__name__
                    else:
                        if len(blob) > ONE or total + len(blob) > ALL:
                            why = "too large"
                        else:
                            blobs[name] = blob
                            total += len(blob)
            if why:
                info["dropped"][name] = "".join(c for c in why if c.isalnum() or c in " _-")[:40]
        os.makedirs(D, exist_ok=True)
        for fname, data in (("modules.json", json.dumps(new_mods).encode()), ("defs.json", json.dumps(new_defs).encode()),
                            ("values.pkl", pickle.dumps(blobs, protocol=5))):
            tmp = os.path.join(D, fname + ".tmp")
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, os.path.join(D, fname))
        info["kept"] = sorted([*new_mods, *new_defs, *blobs])[:40]
    except Exception as e:
        info["dropped"]["_state"] = ("not saved " + type(e).__name__)[:40]
    info["dropped"] = dict(list(info["dropped"].items())[:20])

    def mark():
        try:
            sys.stdout.flush()
        except Exception:
            pass
        out = sys.__stdout__
        out.write("{MARK_PY}" + json.dumps(info) + "\n")
        out.flush()

    if exit_with is not None:
        mark()
        raise exit_with
    if failed is not None:
        tb = failed.__traceback__
        while tb is not None and tb.tb_frame.f_code not in codes:
            tb = tb.tb_next
        try:
            sys.stdout.flush()
        except Exception:
            pass
        traceback.print_exception(type(failed), failed, tb if tb is not None else failed.__traceback__)
        sys.stderr.flush()
        mark()
        sys.exit(1)
    mark()


try:
    __bird_state__()
finally:
    del __bird_state__
'''


def wrap(code: str) -> str:
    """The program sent to the runner instead of ``code``: the same program, with the conversation's Python state put
    back before it and saved after it."""
    src = base64.b64encode(str(code).encode("utf-8")).decode("ascii")
    return _WRAPPER.format(SRC=src, ONE=MAX_ONE_MB, ALL=MAX_ALL_MB, MARK_PY="\\x1eBIRD-STATE ")


def _names(v, cap: int) -> list[str]:
    return [str(x) for x in v if isinstance(x, str) and _NAME.match(x)][:cap] if isinstance(v, list) else []


def split(stdout: str) -> tuple[str, dict | None]:
    """(the output without the wrapper's line, what it said or None). The program can print a line that looks like
    it: every such line is removed, only the last is read, and only names and short reasons are kept from it."""
    text = str(stdout or "")
    found = _MARKED.findall(text)
    if not found:
        return text, None
    clean = _MARKED.sub("", text)
    try:
        raw = json.loads(found[-1][len(MARK):].strip())
    except ValueError:
        return clean, None
    if not isinstance(raw, dict):
        return clean, None
    dropped = raw.get("dropped") if isinstance(raw.get("dropped"), dict) else {}
    info = {
        "kept": _names(raw.get("kept"), 40),
        "dropped": {k: v for k, v in list(dropped.items())[:20]
                    if isinstance(k, str) and _NAME.match(k) and isinstance(v, str) and _REASON.match(v)},
        "restored": _names(raw.get("restored"), 200),
        "reset": raw.get("reset") is True,
    }  # fmt: skip
    return clean, info


class LiveFilter:
    """The output while the program runs, without the wrapper's line: from a ``\\x1e`` on, the text is held until the
    end of its line, then dropped if it is the wrapper's, shown otherwise."""

    def __init__(self, tell):
        self.tell, self.held = tell, ""

    def __call__(self, data: dict) -> None:
        if not isinstance(data, dict) or data.get("stream") != "stdout" or not isinstance(data.get("text"), str):
            self.tell(data)
            return
        text, out = self.held + data["text"], ""
        self.held = ""
        while text:
            at = text.find("\x1e")
            if at < 0:
                out, text = out + text, ""
                break
            out, text = out + text[:at], text[at:]
            end = text.find("\n")
            if end < 0:
                if MARK.startswith(text[: len(MARK)]) or text.startswith(MARK):
                    self.held = text  # perhaps the wrapper's line: wait for its end
                else:
                    out += text
                text = ""
                break
            line, text = text[: end + 1], text[end + 1 :]
            if not line.startswith(MARK):
                out += line
        if out:
            self.tell({**data, "text": out})


def note(info: dict | None) -> str:
    """What the model is told after a run (English, like the rest of the tool's text); empty when nothing to say."""
    if not info:
        return ""
    parts = []
    if info.get("reset"):
        parts.append("Earlier variables could not be restored; define them again.")
    kept = info.get("kept") or []
    if kept:
        parts.append(f"Kept for your next run_python call in this conversation ({TTL_MIN} min): {', '.join(kept)}.")
    dropped = {k: v for k, v in (info.get("dropped") or {}).items() if not k.startswith("_")}
    if dropped:
        parts.append("Not kept: " + ", ".join(f"{k} ({v})" for k, v in dropped.items()) + ".")
    if "_state" in (info.get("dropped") or {}):
        parts.append("The state could not be saved this time: the next run starts empty.")
    return " ".join(parts)


def card(info: dict | None) -> dict | None:
    """What the « Exécution » card says of the state: names, counts, nothing else."""
    if not info:
        return None
    kept = list(info.get("kept") or [])
    return {"restored": len(info.get("restored") or []), "kept": kept[:12], "kept_n": len(kept),
            "dropped": len(info.get("dropped") or {}), "reset": bool(info.get("reset"))}  # fmt: skip
