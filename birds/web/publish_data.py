"""The data plan of an app of the code canvas, and the SQL Bird writes from it (docs/PUBLISH.md § Garder les données).

An app that needs to keep data says so with **one small file in the project**, ``bird.data.json``: its tables, their
columns and who may read them. It is a fact of the project (a file, versioned with the rest), never the model's
prose: this module reads it with a strict schema, and anything it does not recognise means « no data plan » (the
dialog then shows no data step at all).

    {"version": 1,
     "tables": [{"name": "guests", "access": "public-read",
                 "columns": [{"name": "name", "type": "text", "required": true},
                             {"name": "plus_one", "type": "boolean"}]}]}

``access``: ``public-read`` (anyone reads; a signed-in person writes their own rows) or ``owner-only`` (a signed-in
person reads and writes their own rows, nobody else's). Bird adds three columns to every table (``id``,
``created_at``, ``user_id``) and they may not be declared.

The SQL is generated here, by the server, from the validated plan only:

- every identifier matches ``^[a-z][a-z0-9_]{0,39}$`` (so it is safe quoted, and as a literal), every type comes
  from a closed list;
- row level security is enabled on every table, with policies named ``bird_*``;
- nothing destructive: ``create table if not exists``, ``add column if not exists`` (nullable), policies created
  only when absent. No drop, no truncate, no delete, no change of a column's type. The one thing Bird changes in
  place is its own read policy (``alter policy "bird_read"``), so that who may read a table is always what the plan
  says now: a table that goes from ``public-read`` to ``owner-only`` is no longer readable by anyone;
- a table that exists and that Bird did not create (no ``bird:`` comment) is a **conflict**: Bird touches nothing.

Pure functions: no network here (``publish_supabase.py`` talks to Supabase, ``publish_data_web.py`` holds the routes).
"""

from __future__ import annotations

import hashlib
import json
import re

FILE = "bird.data.json"  # written by the app's author (the model, through its normal file tool, or the person)
CONFIG_FILE = "bird.supabase.json"  # generated at publication: the project's address and its publishable key
MAX_BYTES = 20_000
MAX_TABLES = 12
MAX_COLUMNS = 30
MARK = "bird:1"  # the comment on a table Bird created
ACCESS = ("public-read", "owner-only")
# the plan's types and the one Postgres type each becomes
TYPES = {"text": "text", "number": "double precision", "integer": "bigint", "boolean": "boolean", "date": "date",
         "datetime": "timestamptz", "json": "jsonb"}  # fmt: skip
OWN = ("id", "created_at", "user_id")  # Bird's own columns, on every table
_IDENT = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_REF = re.compile(r"^[a-z]{20}$")  # a Supabase project ref (Management API: 20 lower-case letters)
_PUBLISHABLE = re.compile(r"^sb_publishable_[A-Za-z0-9_-]{10,200}$")
_JWT = re.compile(r"^[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}$")


def ident(name) -> bool:
    """A table or column name Bird accepts: lower-case ASCII, digits and underscores, a letter first, never a
    name of Postgres's own (``pg_…``)."""
    return isinstance(name, str) and bool(_IDENT.match(name)) and not name.startswith("pg_")


def _no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def parse(raw) -> dict | None:
    """The validated plan, or None: absent, too large, not JSON, or anything outside the schema (an unknown key, a
    name or a type Bird does not accept, a duplicate). Never an exception, never a partial plan."""
    if not isinstance(raw, (bytes, bytearray)) or not raw or len(raw) > MAX_BYTES:
        return None
    try:
        doc = json.loads(bytes(raw).decode("utf-8"), object_pairs_hook=_no_duplicates)
    except (ValueError, RecursionError):
        return None
    if not isinstance(doc, dict) or set(doc) != {"version", "tables"} or doc["version"] != 1 or doc["version"] is True:
        return None
    tables = doc["tables"]
    if not isinstance(tables, list) or not 1 <= len(tables) <= MAX_TABLES:
        return None
    out, seen = [], set()
    for t in tables:
        if not isinstance(t, dict) or set(t) != {"name", "access", "columns"}:
            return None
        if not ident(t["name"]) or t["name"] in seen or t["access"] not in ACCESS:
            return None
        seen.add(t["name"])
        cols = t["columns"]
        if not isinstance(cols, list) or not 1 <= len(cols) <= MAX_COLUMNS:
            return None
        made, names = [], set()
        for c in cols:
            if not isinstance(c, dict) or not {"name", "type"} <= set(c) or not set(c) <= {"name", "type", "required"}:
                return None
            if not ident(c["name"]) or c["name"] in names or c["name"] in OWN:
                return None
            if not isinstance(c["type"], str) or c["type"] not in TYPES or not isinstance(c.get("required", False), bool):
                return None
            names.add(c["name"])
            made.append({"name": c["name"], "type": c["type"], "required": c.get("required", False)})
        out.append({"name": t["name"], "access": t["access"], "columns": made})
    return {"version": 1, "tables": out}


def plan_of(files: dict) -> dict | None:
    """The plan of a version's files (``{path: bytes}``): the root ``bird.data.json``, validated."""
    return parse(files.get(FILE))


def summary(plan: dict) -> list[dict]:
    """The plan for the page: names, access, columns. Nothing else exists in it."""
    return [{"name": t["name"], "access": t["access"],
             "columns": [{"name": c["name"], "type": c["type"], "required": c["required"]} for c in t["columns"]]}
            for t in plan["tables"]]  # fmt: skip


# ------------------------------------------------------------------ SQL, from the validated plan only


def _q(name: str) -> str:
    """A quoted identifier. Only a name ``ident`` accepted reaches this (checked again: this is the last gate)."""
    if not ident(name) and name not in OWN:
        raise ValueError("identifier")
    return '"' + name + '"'


def _policy(table: str, name: str, body: str, *, again: str = "") -> str:
    """A policy created when absent; ``again``: what an existing one is set back to (``alter policy``: its roles and
    its condition; the command a policy is for cannot change, and need not)."""
    keep = f"  else\n    alter policy {_q(name)} on public.{_q(table)} {again};\n" if again else ""
    return (f"  if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = '{table}' "
            f"and policyname = '{name}') then\n    create policy {_q(name)} on public.{_q(table)} {body};\n"
            f"{keep}  end if;\n")  # fmt: skip


def table_sql(table: dict) -> str:
    """One statement (a ``do`` block, so it is applied whole or not at all) that leaves ``table`` as the plan says:
    created when absent, its missing columns added (nullable: an existing row is never refused), row level
    security on, Bird's policies present, its read policy set to the plan's access, the grants the policies need.
    Running it twice changes nothing."""
    name = table["name"]
    if not ident(name) or table["access"] not in ACCESS:
        raise ValueError("table")
    t = f"public.{_q(name)}"
    cols = ['"id" uuid primary key default gen_random_uuid()', '"created_at" timestamptz not null default now()',
            '"user_id" uuid not null default auth.uid() references auth.users (id) on delete cascade']  # fmt: skip
    adds = ""
    for c in table["columns"]:
        if c["name"] in OWN or c["type"] not in TYPES:
            raise ValueError("column")
        kind = TYPES[c["type"]]
        cols.append(f"{_q(c['name'])} {kind}" + (" not null" if c.get("required") else ""))
        adds += f"  alter table {t} add column if not exists {_q(c['name'])} {kind};\n"
    own = '((select auth.uid()) = "user_id")'
    who = ("to anon, authenticated using (true)" if table["access"] == "public-read"
           else f"to authenticated using {own}")  # fmt: skip
    grants = (f"  grant select on {t} to anon;\n" if table["access"] == "public-read" else "") + \
        f"  grant select, insert, update, delete on {t} to authenticated;\n"  # fmt: skip
    return ("do $bird$\nbegin\n"
            f"  create table if not exists {t} (\n    " + ",\n    ".join(cols) + "\n  );\n"
            + adds
            + f"  alter table {t} enable row level security;\n"
            + _policy(name, "bird_read", "for select " + who, again=who)
            + _policy(name, "bird_insert", f"for insert to authenticated with check {own}")
            + _policy(name, "bird_update", f"for update to authenticated using {own} with check {own}")
            + _policy(name, "bird_delete", f"for delete to authenticated using {own}")
            + grants
            + f"  comment on table {t} is '{MARK}';\n"
            "end\n$bird$;")  # fmt: skip


def look_sql(plan: dict) -> str:
    """A read-only question: which of the plan's tables exist in ``public``, who made them (the comment), whether
    row level security is on, their columns, and who Bird's read policy lets read (its roles and its condition)."""
    names = ", ".join("'" + t["name"] + "'" for t in plan["tables"] if ident(t["name"]))
    return ("select c.relname as name, coalesce(obj_description(c.oid, 'pg_class'), '') as note, "
            "c.relrowsecurity as rls, coalesce((select json_agg(a.attname order by a.attnum) from pg_attribute a "
            "where a.attrelid = c.oid and a.attnum > 0 and not a.attisdropped), '[]'::json) as columns, "
            "(select json_build_object('roles', array_to_json(p.roles), 'qual', p.qual) from pg_policies p "
            "where p.schemaname = 'public' and p.tablename = c.relname and p.policyname = 'bird_read') as reader "
            "from pg_class c join pg_namespace n on n.oid = c.relnamespace "
            f"where n.nspname = 'public' and c.relname in ({names})")  # fmt: skip


def _reader(raw) -> str | None:
    """Who Bird's read policy lets read, from ``look_sql``'s ``reader``: ``public-read`` (``anon`` among its roles,
    condition ``true``), ``owner-only`` (signed-in people, their own rows), ``other`` (anything else), None (no
    such policy)."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return "other"
    if raw is None:
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("roles"), list):
        return "other"
    roles = {str(r) for r in raw["roles"]}
    qual = " ".join(str(raw.get("qual") or "").split()).lower()
    if roles == {"anon", "authenticated"} and qual == "true":
        return "public-read"
    if roles == {"authenticated"} and "auth.uid()" in qual and "user_id" in qual and qual != "true":
        return "owner-only"
    return "other"


def seen(rows) -> dict[str, dict]:
    """``look_sql``'s answer, read defensively: {table: {"ours", "rls", "columns"}}."""
    out = {}
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not ident(r.get("name")):
            continue
        cols = r.get("columns")
        if isinstance(cols, str):
            try:
                cols = json.loads(cols)
            except ValueError:
                cols = []
        out[r["name"]] = {"ours": str(r.get("note") or "").startswith("bird:"), "rls": r.get("rls") is True,
                          "columns": [c for c in cols if isinstance(c, str)] if isinstance(cols, list) else [],
                          "reader": _reader(r.get("reader"))}  # fmt: skip
    return out


def actions(plan: dict, existing: dict[str, dict]) -> list[dict]:
    """What publishing would do to each table: ``create`` it, ``extend`` one Bird made (the columns to add),
    ``access``: set who may read it back to the plan's (its read policy says otherwise, e.g. the plan went from
    ``public-read`` to ``owner-only``), ``keep`` it as it is, or ``conflict``: a table of that name exists and Bird
    did not make it (nothing is done). ``reaccess`` marks an extended table whose readers change too."""
    out = []
    for t in plan["tables"]:
        have = existing.get(t["name"])
        if have is None:
            out.append({"name": t["name"], "action": "create", "add": []})
        elif not have["ours"]:
            out.append({"name": t["name"], "action": "conflict", "add": []})
        else:
            add = [c["name"] for c in t["columns"] if c["name"] not in have["columns"]]
            moved = have.get("reader") not in (None, t["access"])  # None: no read policy yet, the SQL creates it
            act = "extend" if add else "access" if moved else "keep"
            out.append({"name": t["name"], "action": act, "add": add, **({"reaccess": True} if moved and add else {})})
    return out


def digest(ref: str, plan: dict, acts: list[dict]) -> str:
    """What the signed card stands for on the data side: the project, the SQL of every table, what each will do."""
    text = ref + "\n" + "\n".join(table_sql(t) for t in plan["tables"]) + "\n" + json.dumps(acts, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:32]


# ------------------------------------------------------------------ the file the published app reads


def valid_ref(ref) -> bool:
    return isinstance(ref, str) and bool(_REF.match(ref))


def api_url(ref: str) -> str:
    """The project's API address (the form Supabase documents for every project: ``https://<ref>.supabase.co``)."""
    if not valid_ref(ref):
        raise ValueError("ref")
    return f"https://{ref}.supabase.co"


def public_key(keys) -> str | None:
    """The key a browser may hold, out of GET /v1/projects/{ref}/api-keys: the ``publishable`` one, else the legacy
    ``anon`` one. Never a ``secret`` key, never ``service_role``: those are not even looked at."""
    rows = [k for k in keys if isinstance(k, dict)] if isinstance(keys, list) else []
    for k in rows:
        if k.get("type") == "publishable" and isinstance(k.get("api_key"), str) and _PUBLISHABLE.match(k["api_key"]):
            return k["api_key"]
    for k in rows:
        key = k.get("api_key")
        if k.get("type") in ("legacy", None) and k.get("name") == "anon" and isinstance(key, str) and _JWT.match(key) \
                and _jwt_role(key) == "anon":  # fmt: skip
            return key
    return None


def _jwt_role(token: str) -> str:
    import base64

    try:
        body = token.split(".")[1]
        return str(json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))).get("role") or "")
    except (ValueError, IndexError, AttributeError):
        return ""


def config_file(ref: str, key: str, plan: dict) -> bytes:
    """``bird.supabase.json``, added to the published files: what the app needs to reach its database from the
    browser, and nothing a browser may not hold (no secret key, no database password: Bird has neither here)."""
    doc = {"url": api_url(ref), "publishableKey": key, "tables": [t["name"] for t in plan["tables"]]}
    return (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode()
