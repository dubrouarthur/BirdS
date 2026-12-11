# Bird Agentic — le nouveau cœur d'agent (code, fichiers, documents)

État : en construction (11/12/2026). Ce document est le **contrat d'architecture** ; les sections « Mesures » et
« Ce qui reste » sont remplies au fil des passes. Code : `birds/agentic/`. Tests : `tests/agentic/`.

## 1. Pourquoi

Audit du 11/12/2026 (10 lecteurs + relecture, constats vérifiés dans le code) : le modèle servi sait écrire un jeu
complet en un appel direct, mais le harnais l'en empêche.

- aucun outil de fichiers (ni écrire, ni modifier, ni lister, ni chercher, ni vérifier) ;
- « Canevas code » = une seule génération plafonnée (3 200 jetons), jamais exécutée, livrée tronquée si coupée ;
- la création est décidée par des regex (6 formulations naturelles sur 10 n'ouvrent pas le canevas) ;
- appels d'outils en texte analysé par regex, valeurs décodées en JSON (un contenu de fichier peut être corrompu) ;
- budgets d'un modèle 4B : 10 générations, 1 536 jetons, 24 000 caractères de résultats, 240 s ;
- garde anti-répétition qui retire un outil au premier appel identique (interdit relire / revérifier) ;
- un .pptx ou .docx déposé est aplati en texte puis **régénéré** au style Bird (jamais édité) ;
- le banc de référence mesure les regex, pas le modèle ; aucune mesure réelle d'édition de documents.

## 2. Principes

1. **Tout est fichier.** Un espace de travail virtuel par conversation contient le projet (site, jeu, script) et les
   documents (pptx, docx, xlsx déposés ou créés). Le canevas n'est qu'une vue de cet espace.
2. **Le modèle décide, par appels d'outils natifs** (`/v1/chat/completions` + `tools`). Les regex ne sont que des indices.
3. **Chaque appel reçoit exactement un résultat**, erreurs comprises : une erreur est une donnée pour le modèle
   (cause + action suivante), jamais une exception ni un arrêt.
4. **Écrire, vérifier, corriger.** `check_project` rend les vraies erreurs ; la prévisualisation renvoie ses erreurs
   d'exécution au modèle sans clic.
5. **Le vrai fichier est édité.** Opérations typées appliquées au fichier d'origine (masques, mises en page, images,
   notes conservés), avec un rapport de ce qui a changé. Pas d'exécution de code arbitraire côté serveur.
6. **Budgets à l'échelle du modèle servi** : fenêtre lue sur l'endpoint, sortie bornée par la fenêtre, reprise des
   sorties coupées, compaction du contexte.
7. Mesuré avant / après en réel sur un jeu fixe (`evals/agentic/`), chiffres notés ici.

Portage : la boucle, la cascade de correspondance d'`edit_file`, la coercition d'arguments, la garde de troncature,
la compaction et la sémantique de `todo_write` sont portées de **qwen-code** (Apache-2.0, QwenLM) en Python ;
attribution dans `birds/agentic/NOTICE.md` et en tête des modules concernés.

## 3. Contrat des modules (interfaces figées)

```
birds/agentic/
  workspace.py   Workspace, WFile, WorkspaceError
  edit.py        find_match(), apply_edit()            (cascade portée de qwen-code editHelper)
  tools.py       Tool, ToolResult, ToolContext, Registry, coerce_args(), file tools, todo_write
  checks.py      check_project(workspace) -> list[Issue]   (statique ; node / navigateur si présents)
  client.py      ChatClient, ChatTurn, ToolCall, FakeChatClient
  context.py     estimate_tokens(), clamp_output(), microcompact(), summarize()
  prompt.py      system_prompt(lang, tools, skills), SKILLS
  loop.py        AgentLoop, AgenticConfig, RunResult, StopReason
  route.py       decide()  (le modèle choisit : espace de travail ou chat)
  office/
    deck.py      outline(data, window=None) -> str ; apply(data, ops) -> (bytes, list[OpResult]) ; OPS_SCHEMA
    word.py      idem pour .docx
    sheet.py     idem pour .xlsx (pont vers birds/harness/workbook quand c'est possible)
    preview.py   preview(name, data) -> dict   (vignettes SVG des diapos, HTML du document, grille du classeur)
    tools.py     read_document, edit_document, create_document  (enveloppes Tool)
birds/web/agentic_web.py   branche le cœur sur HarnessBackend (événements SSE, canevas, fichiers)
scripts/agentic_chat.py    ligne de commande (une tâche -> un dossier)
scripts/agentic_eval.py    jeu fixe en réel, --engine old|agentic
evals/agentic/             tâches + vérificateurs
```

### workspace.py

```python
class WorkspaceError(Exception): ...
@dataclass
class WFile:
    path: str            # posix, relatif, sans « .. » ; dossiers autorisés (src/game.js)
    data: str | bytes    # str = texte ; bytes = binaire (pptx, docx, xlsx, png…)
    version: int = 1     # +1 à chaque écriture
    seen: int = 0        # version lue par le modèle (0 : jamais) — règle « lire avant de modifier »
    origin: str = "model"   # "user" (déposé) | "canvas" (déjà ouvert) | "model"
class Workspace:
    MAX_FILES = 200; MAX_FILE_CHARS = 400_000; MAX_TOTAL_CHARS = 4_000_000; MAX_BINARY = 12_000_000
    @staticmethod
    def norm(path) -> str                       # lève WorkspaceError (absolu, « .. », vide, trop long)
    def exists(path) -> bool
    def get(path) -> WFile                      # WorkspaceError si absent (message avec les noms proches)
    def list(prefix: str = "") -> list[WFile]   # triés
    def read_text(path) -> str                  # WorkspaceError si binaire
    def read_bytes(path) -> bytes
    def write(path, data, origin="model") -> str   # "created" | "updated" ; applique les limites
    def delete(path) -> None
    def move(src, dst) -> None
    def mark_seen(path) -> None
    def snapshot() -> None                      # point de référence pour changes()
    def changes() -> list[dict]                 # [{"path","op":"created|updated|deleted","added":n,"removed":n}]
    def tree(max_entries=80) -> str             # arbre compact pour l'invite
    @classmethod
    def from_canvas(cls, doc: dict | None) -> "Workspace"    # document « code » de birds.canvas.code
    def to_canvas(self, entry: str | None = None) -> dict | None   # {"code": {...}} au format birds.canvas.code
    @classmethod
    def from_dir(cls, root) -> "Workspace" ; def to_dir(self, root) -> None
```

### tools.py

```python
@dataclass
class ToolResult:
    text: str                 # pour le modèle
    ok: bool = True
    display: dict | None = None   # pour l'interface (diff, liste de tâches, aperçu) — jamais du texte du modèle
@dataclass
class ToolContext:
    workspace: Workspace
    config: "AgenticConfig"
    lang: str = "fr"
    todos: list[dict] = field(default_factory=list)
    extra: dict = field(default_factory=dict)    # ponts : http, search, harness Context…
@dataclass
class Tool:
    name: str; description: str; parameters: dict     # JSON Schema (type object)
    kind: str                                         # "read" | "edit" | "check" | "think" | "fetch" | "make"
    run: Callable[[ToolContext, dict], ToolResult]
    def spec(self) -> dict                            # {"type":"function","function":{...}} (format OpenAI)
class Registry:
    def __init__(self, tools: list[Tool]); def specs(self) -> list[dict]; def names(self) -> list[str]
    def call(self, ctx, name, raw_args: str | dict, *, incomplete=False) -> ToolResult
        # nom inconnu -> erreur + noms proches ; JSON réparé ; coerce_args ; validation jsonschema -> erreur lisible ;
        # incomplete (sortie coupée) + kind "edit" -> refus : « écris un squelette puis complète par edit_file »
def file_tools() -> list[Tool]
```

Outils de fichiers (noms et arguments figés) :

| outil | arguments | notes |
|---|---|---|
| `list_files` | `path?` | arbre avec tailles (lignes) |
| `read_file` | `path`, `offset?` (ligne, base 1), `limit?` | lignes numérotées, en-tête « Lignes A-B sur N » ; binaire bureautique -> renvoie vers `read_document` |
| `write_file` | `path`, `content` | crée ou remplace ; un fichier existant doit avoir été lu (`seen == version`) ; résultat d'une ligne + problèmes statiques du fichier |
| `edit_file` | `path`, `old_string`, `new_string`, `replace_all?` | cascade : exact -> unicode normalisé -> lignes (trimEnd) -> indentation relâchée (si unique, ré-indente) ; 0 correspondance : les lignes les plus proches du fichier sont citées |
| `delete_file` | `path` | |
| `search_files` | `pattern` (regex), `path?`, `limit?` | `fichier:ligne: texte` |
| `check_project` | `path?` | voir checks.py ; rend « OK » ou la liste des problèmes |
| `todo_write` | `todos: [{content, status: pending\|in_progress\|completed}]` | remplace la liste ; au plus un `in_progress` |

### client.py

```python
@dataclass
class ToolCall: id: str; name: str; arguments: str; incomplete: bool = False   # arguments = JSON brut
@dataclass
class ChatTurn:
    content: str; reasoning: str; tool_calls: list[ToolCall]
    finish_reason: str          # "stop" | "tool_calls" | "length" | "cancelled"
    prompt_tokens: int | None; completion_tokens: int | None; seconds: float
class ChatClient:
    def __init__(self, base_url, model, api_key=None, *, temperature=0.6, timeout=300.0, transport=None, egress=None)
    def chat(self, messages, *, tools=None, max_tokens=4096, thinking=True, on_delta=None, deadline=None,
             cancel=None, response_format=None, extra=None) -> ChatTurn
        # flux SSE ; on_delta({"type": "text"|"reasoning"|"tool", ...}) ; appels d'outils en deltas assemblés ;
        # repli : appels écrits en texte (<tool_call>…</tool_call>, JSON ou XML Qwen) repris hors des blocs de code ;
        # finish_reason "length" -> tool_calls[-1].incomplete = True si ses arguments ne sont pas un JSON complet
    def context_window(self) -> int | None      # lu sur /v1/models (meta.n_ctx, max_model_len), mis en cache
class FakeChatClient:                            # tests : une liste de ChatTurn (ou de fonctions messages -> ChatTurn)
```

Erreurs réseau : `birds.harness.llm.EndpointError` (réutilisée telle quelle, mêmes `kind`).

### loop.py

```python
class StopReason(str, Enum): DONE, MAX_ROUNDS, TIMEOUT, CANCELLED, LOOP, ERROR
@dataclass
class AgenticConfig:
    context_tokens: int = 32768     # remplacé par client.context_window() quand il est connu
    max_rounds: int = 40
    max_output_tokens: int = 8192   # par génération, borné par la fenêtre (context.clamp_output)
    wall_seconds: float = 240.0
    max_result_chars: int = 12000
    keep_results: int = 6           # microcompaction : résultats d'outils récents gardés entiers
    compact_at: float = 0.7         # part de la fenêtre qui déclenche la compaction
    continue_max: int = 3           # reprises d'une réponse coupée
    thinking: bool = True
    lang: str = "fr"
@dataclass
class RunResult:
    answer: str; stop_reason: StopReason; rounds: int
    steps: list[dict]               # {"tool","args","ok","text","seconds"}
    todos: list[dict]; changes: list[dict]
    prompt_tokens: int; completion_tokens: int; seconds: float
    messages: list[dict]            # la conversation complète (pour la reprise et l'export d'entraînement)
class AgentLoop:
    def __init__(self, client, registry: Registry, config: AgenticConfig, *, on_event=None, cancel=None)
    def run(self, user: str | list, workspace: Workspace, *, history=None, system=None, extra=None) -> RunResult
```

Événements (`on_event(dict)`) : `round` {n}, `text` {delta}, `reasoning` {delta}, `tool_start` {id, name, args},
`tool_end` {id, name, ok, text, display}, `file` {path, op}, `todos` {todos}, `compact` {kept, dropped}, `done` {stop_reason}.

Règles de la boucle :

- tour sans appel d'outil = réponse finale ; **sauf** si la liste de tâches a des éléments non terminés ou si des
  fichiers écrits ont des problèmes `check_project` non vus : un rappel est injecté (au plus 2 fois) ;
- `finish_reason == "length"` : texte -> reprise (« continue exactement où tu t'es arrêté », avec les 1 200 derniers
  caractères) ; appel d'outil d'écriture incomplet -> résultat d'erreur de troncature ;
- même (outil, erreur) 3 fois -> consigne d'arrêt de ce chemin ; même appel identique 3 fois de suite sans
  écriture entre-temps -> `LOOP` après un rappel ; relire ou revérifier après une écriture n'est jamais une boucle ;
- lectures en parallèle, écritures en série, ordre conservé ;
- avant chaque génération : `microcompact` (anciens résultats d'outils et anciens `content` de `write_file`
  remplacés par une ligne) puis, au-delà de `compact_at`, résumé structuré (`context.summarize`) ;
- `prompt + max_tokens <= fenêtre` toujours (marge 5 %) ;
- à l'approche de `wall_seconds` (reste < 25 s) : plus d'outils, une dernière génération courte dit ce qui est fait et
  ce qui reste (`TIMEOUT`), la liste de tâches est rendue pour une reprise au tour suivant.

### office/

```python
@dataclass
class OpResult: index: int; op: str; ok: bool; detail: str     # detail : ce qui a changé, ou pourquoi c'est refusé
def outline(data: bytes, window: str | None = None) -> str     # carte lisible : identifiants stables, textes, tableaux
def apply(data: bytes, ops: list[dict]) -> tuple[bytes, list[OpResult]]   # ne lève jamais pour une opération fausse
OPS_SCHEMA: dict                                                # JSON Schema de la liste d'opérations
def preview(name: str, data: bytes) -> dict                    # {"kind","name","pages":[{"svg"|"html"|"grid",…}],"meta"}
```

Le fichier d'origine est ouvert et réenregistré (python-pptx, python-docx, openpyxl) : masques, mises en page,
thème, images, graphiques, notes et animations non touchés restent tels quels. Chaque opération rend ce qu'elle a
changé ; une opération impossible est refusée avec sa raison, les autres s'appliquent.

## 4. Mesures

(à remplir : avant / après en réel, `docs/measures/agentic-2026-12-11*.json`)

## 5. Ce qui reste

(à remplir)
