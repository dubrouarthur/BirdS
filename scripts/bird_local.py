"""Bird local: use Bird's model on your own machine, from the chat (docs/LOCAL.md).

  1. vllm serve adubrou/Bird-S-4B --host 127.0.0.1 --port 8000      (the model server, on your machine)
  2. python scripts/bird_local.py                                    (this command)

It checks the model server (GET /v1/models, the model served, structured outputs), then starts the Bird harness on
http://127.0.0.1:8765 — the same app as the deployment, every tool running from this machine — and opens the chat
already paired with it: https://www.askbird.io/#bird-local=8765:SECRET. The pairing secret (132 bits, kept in
~/.config/bird/local.json, mode 0600) rides in the link's fragment, which never reaches a server; every API call
needs it, whatever its origin. Nothing to type.

Options: --vllm-url URL (default http://127.0.0.1:8000/v1), --model NAME, --port 8765, --allow-origin ORIGIN
(repeatable; replaces the default list), --no-browser, --new-code (a new secret: paired browsers must open the new
link), --link (print the paired link and exit: what the installers open), --open-local, --measure-gpu,
--workspace DIR, --searxng URL, --folder PATH (repeatable: a folder Bird may read, read only, kept in
~/.bird/folders.json).
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from birds.web import local  # noqa: E402

FR_EN = {
    "checking": ("Vérification du serveur du modèle sur {url} …", "Checking the model server at {url} …"),
    "down": (
        "Aucun serveur de modèle ne répond sur {url}.\nDémarrez-le dans un autre terminal, puis relancez cette commande :",
        "No model server answers at {url}.\nStart it in another terminal, then run this command again:",
    ),
    "no_models": (
        "Le serveur du modèle répond, mais ne sert pas le modèle attendu ({detail}). Modèles servis : {models}.",
        "The model server answers but does not serve the expected model ({detail}). Served: {models}.",
    ),
    "unauthorized": (
        "Le serveur du modèle demande une clé : passez-la dans BIRD_LOCAL_VLLM_KEY (jamais affichée).",
        "The model server wants a key: put it in BIRD_LOCAL_VLLM_KEY (never printed).",
    ),
    "error": (
        "Le serveur du modèle répond de façon inattendue ({detail}).",
        "The model server answers oddly ({detail}).",
    ),
    "ok": ("Modèle servi : {model}", "Model served: {model}"),
    "other_model": (
        "Ce n'est pas un modèle Bird : les modules et le routage sont réglés pour Bird ({bird}). Pour un autre, passez --model.",
        "This is not a Bird model: the modules and routing are tuned for Bird ({bird}). For another one, pass --model.",
    ),
    "structured": ("Sorties structurées : {kind}", "Structured outputs: {kind}"),
    "no_structured": (
        "Sorties structurées : non détectées (le routage reste fiable, avec un filet de réparation).",
        "Structured outputs: not detected (routing still works, with a repair net).",
    ),
    "port": (
        "Le port {port} est déjà pris : fermez l'autre Bird local ou passez --port.",
        "Port {port} is already in use: close the other Bird local or pass --port.",
    ),  # fmt: skip
    "ready": ("Bird local est prêt", "Bird local is ready"),
    "open": ("Sur cette machine   {url}", "On this machine     {url}"),
    "hosted": (
        "Dans le chat        {link}",
        "In the chat         {link}",
    ),  # fmt: skip
    "no_secret": (
        "                    (lien complet avec sa clé d'appairage : {cmd} --link)",
        "                    (full link with its pairing key: {cmd} --link)",
    ),
    "search": ("Recherche web       {kind}", "Web search          {kind}"),
    "relay_ok": (
        "Bêta de Bird local   accès enregistré sur cette machine (recherche web de Bird)",
        "Bird local beta      access saved on this machine (Bird's web search)",
    ),
    "relay_open": ("Bêta de Bird local   ouverte : rien à enregistrer", "Bird local beta      open: nothing to save"),
    "relay_refused": (
        "Bêta de Bird local   accès non enregistré ({why}) : Bird local marche, la recherche web passe par Wikipédia.\n"
        "                      Redemandez un lien d'installation sur le site (Réglages → Modèle → Bird local).",
        "Bird local beta      access not saved ({why}): Bird local works, the web search uses Wikipedia.\n"
        "                      Ask the site for a new install link (Settings → Model → Bird local).",
    ),
    "folders": (
        "Mode sécurisé       en préparation · {n} dossier(s) préparé(s), aucun fichier lu pour l'instant : {names}",
        "Secure mode         in preparation · {n} folder(s) prepared, no file read for now: {names}",
    ),
    "folders_none": (
        "Mode sécurisé       en préparation · aucun dossier préparé (Réglages → Mode sécurisé, ou --folder CHEMIN)",
        "Secure mode         in preparation · no folder prepared (Settings → Secure mode, or --folder PATH)",
    ),
    "folder_refused": ("Dossier refusé ({path}) : {why}", "Folder refused ({path}): {why}"),
    "search_relay": (
        "Recherche web       celle de Bird ({site}), rien à régler",
        "Web search          Bird's ({site}), nothing to set",
    ),
    "search_wiki": (
        "Recherche web       Wikipédia seulement. Pour toute la recherche web, relancez avec BIRD_SEARXNG_URL\n"
        "                      (votre instance SearXNG) ou BIRD_BRAVE_API_KEY.",
        "Web search          Wikipedia only. For the whole web, start again with BIRD_SEARXNG_URL\n"
        "                      (your SearXNG instance) or BIRD_BRAVE_API_KEY.",
    ),
    "capacity": (
        "Réflexion           contexte {ctx} jetons, {speed} : Auto, {levels} ; {agent}",
        "Reasoning           context {ctx} tokens, {speed}: Auto, {levels}; {agent}",
    ),
    "speed": ("{n} jetons/s", "{n} tokens/s"),
    "speed_later": ("débit mesuré au premier échange", "speed measured at the first exchange"),
    "agent_yes": ("Mode Agent possible", "Mode Agent available"),
    "agent_no": ("Mode Agent non proposé sur ce modèle local", "Mode Agent not offered on this local model"),
    "stop": (
        "Ctrl+C pour arrêter. Vos conversations restent sur cette machine.",
        "Ctrl+C to stop. Your conversations stay on this machine.",
    ),  # fmt: skip
}


def say(key: str, lang: str, **kw) -> str:
    fr, en = FR_EN[key]
    return (en if lang == "en" else fr).format(**kw)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--vllm-url", default=os.environ.get("BIRD_LOCAL_VLLM_URL") or local.DEFAULT_VLLM_URL)
    p.add_argument("--model", default=os.environ.get("BIRD_LOCAL_MODEL") or None, help="default: the model served")
    p.add_argument("--port", type=int, default=local.DEFAULT_PORT, help="loopback port of Bird local (8765)")
    p.add_argument(
        "--allow-origin",
        action="append",
        default=None,
        metavar="ORIGIN",
        help="hosted chat allowed to call Bird local (exact origin, repeatable; default https://www.askbird.io)",
    )
    p.add_argument("--no-browser", action="store_true", help="do not open the app in the browser")
    p.add_argument("--new-code", action="store_true", help="make a new pairing secret (paired browsers stop working)")
    # kept for the scripts of earlier versions: the secret is now always required
    p.add_argument("--require-code", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--open-local", action="store_true", help="open the page served here, not the hosted chat")
    p.add_argument("--link", action="store_true", help="print the link that opens the chat paired with this machine")
    # the closed beta (birds/web/local_beta.py): the installers trade their ticket for this installation's relay token
    p.add_argument("--redeem", default=None, metavar="TICKET", help=argparse.SUPPRESS)
    p.add_argument("--site", default=None, metavar="URL", help=argparse.SUPPRESS)
    p.add_argument("--measure-gpu", action="store_true", help="sample nvidia-smi: energy measured on this machine")
    p.add_argument("--workspace", default=None, help="folder the agent may read (default: a temporary folder)")
    p.add_argument(
        "--folder",
        action="append",
        default=[],
        metavar="PATH",
        help="allow Bird to read this folder (read only, repeatable; kept in ~/.bird/folders.json)",
    )
    p.add_argument("--searxng", default=None, metavar="URL", help="SearXNG instance for the web search")
    p.add_argument("--grid-intensity", type=float, default=None, metavar="G_PER_KWH", help="your grid, g CO2e/kWh")
    p.add_argument("--lang", choices=("fr", "en"), default="fr")
    p.add_argument("--skip-structured-check", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--skip-speed-check", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    if not 1024 <= args.port <= 65535:
        p.error("--port must be between 1024 and 65535")
    try:
        args.origins = local.clean_origins(args.allow_origin or os.environ.get("BIRD_LOCAL_ORIGINS", "").split(","))
    except ValueError as e:
        p.error(str(e))
    args.origins = args.origins or local.DEFAULT_ORIGINS
    return args


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # like uvicorn: a closed run's TIME_WAIT is free
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def links(args: argparse.Namespace, secret: str) -> tuple[str, str]:
    """(the link to open, the page served here), the secret in the fragment: never sent to a server. The hosted chat
    reaches the default port only (its CSP): on another port, both are the page served here."""
    here = f"http://127.0.0.1:{args.port}/#pair={secret}"
    if args.port != local.DEFAULT_PORT:
        return here, here
    return f"{args.origins[0]}/#bird-local={args.port}:{secret}", here


def without_secret(link: str) -> str:
    """The link as a log may show it: ``#bird-local=PORT`` (the chat then asks for the link), never the secret."""
    base, _, frag = link.partition("#")
    if frag.startswith("bird-local="):
        return f"{base}#{frag.split(':', 1)[0]}"
    return base


def build(args: argparse.Namespace, status: local.VllmStatus, secret: str):
    """The app: the deployment's, on the user's model server, with the local guard in front."""
    from birds.web.server import create_app
    from birds.web.settings import Settings

    base = Settings.from_env()
    s = dataclasses.replace(
        base,
        base_url=status.base_url,
        model=status.model,
        model_label="Bird local",
        api_key=os.environ.get("BIRD_LOCAL_VLLM_KEY") or None,
        searxng_url=args.searxng or base.searxng_url,
        # no engine of its own: the web search of the hosted chat the person uses, nothing to configure
        search_relay_url=None
        if (args.searxng or base.searxng_url or base.brave_api_key or base.tavily_api_key)
        else args.origins[0],
        search_relay_token=local.load_relay_token(),  # the closed beta: this installation's token, if it has one
        allow_user_endpoint=False,
        access_code=None,
        rate_limit=max(base.rate_limit, 120),
        measure_gpu=args.measure_gpu,
        grid_intensity=args.grid_intensity,
        gpu_label="Votre carte graphique",
        gpu_source=None,
        workspace=args.workspace,
        local_bird_port=args.port,
    )
    app = create_app(s)
    capacity = measure(app, s, status, args)
    cfg = local.LocalConfig(
        secret, port=args.port, origins=args.origins, vllm_url=status.base_url, model=status.model,
        structured=status.structured, measured=args.measure_gpu, folders_file=folders_file(), capacity=capacity,
    )  # fmt: skip
    local.install(app, cfg)
    return app


def measure(app, s, status: local.VllmStatus, args: argparse.Namespace):
    """What the model server can hold (birds.harness.capacity): its context (vLLM max_model_len, llama.cpp n_ctx)
    and its decode speed (one short generation), so Mode Réflexion offers only the levels it can run."""
    from birds.harness.capacity import LocalModel

    cap = LocalModel(status.base_url, status.model, os.environ.get("BIRD_LOCAL_VLLM_KEY") or None,
                     max_tokens=s.max_tokens, max_seconds=s.max_seconds)  # fmt: skip
    cap.probe_context()
    llm = getattr(getattr(app.state, "server_backend", None), "llm", None)
    if llm is not None and hasattr(llm, "generate"):
        cap.attach(llm)
        if not args.skip_speed_check:
            cap.probe_speed()
            if cap.context is None:
                cap.probe_context()  # Ollama says the context of a loaded model only: the short generation loaded it
    return cap


def capacity_line(cap, lang: str) -> str:
    f = cap.fit()
    names = ", ".join(n.capitalize() for n in f.levels)
    ctx = f"{f.context:,}".replace(",", " ") if f.context else "?"
    speed = say("speed", lang, n=f"{f.speed:.0f}") if f.speed else say("speed_later", lang)
    agent = say("agent_yes" if f.agent else "agent_no", lang)
    return say("capacity", lang, ctx=ctx, speed=speed, levels=names, agent=agent)


def folders_file() -> Path:
    from birds.web.local_folders import folders_file as default

    return default()


def grant_folders(paths: list[str], lang: str) -> bool:
    """``--folder``: each path checked like one typed in the chat, kept in ~/.bird/folders.json. False on a refusal."""
    from birds.web.local_folders import FolderRefused, FolderStore, example_path

    if not paths:
        return True
    store = FolderStore(folders_file())
    ok = True
    for raw in paths:
        try:
            store.add(raw, via="cli")  # typed by the person in their own terminal: the consent
        except FolderRefused as e:
            if e.code in ("already", "inside"):
                continue  # given again at each start: nothing to say
            print(say("folder_refused", lang, path=raw, why=e.message(lang, example=example_path())))
            ok = False
    return ok


def folders_line(lang: str) -> str:
    from birds.web.local_folders import FolderStore, display

    store = FolderStore(folders_file())
    paths = store.paths()
    if not paths:
        return say("folders_none", lang)
    return say("folders", lang, n=len(paths), names=", ".join(display(p, store.system) for p in paths))


def safe_console(*streams) -> None:
    """A Windows console or a redirected output in cp1252 cannot print « ─ » or « → »: replace, never crash."""
    for stream in streams or (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main(argv: list[str] | None = None) -> int:
    safe_console()
    args = parse_args(argv)
    lang = args.lang
    if args.redeem is not None:  # the installers, once: never the ticket or the token in a log
        import platform

        try:
            got = local.redeem(args.site or args.origins[0], args.redeem.strip(), platform.system() or "Bird local")
        except Exception as e:  # noqa: BLE001 - network, refusal: Bird local works all the same (Wikipedia search)
            print(say("relay_refused", lang, why=str(e)[:80]), flush=True)
            return 1
        print(say("relay_ok" if got else "relay_open", lang), flush=True)
        return 0
    if args.link:  # the installers: the link to open, read from the 0600 file (never from bird.log)
        # read only: a secret made here would not be the running Bird local's (no secret: the page asks for it)
        stored = local.load_secret()
        hosted, here = links(args, stored) if stored else (without_secret(link) for link in links(args, "-"))
        print(here if args.open_local else hosted)
        return 0
    print(say("checking", lang, url=args.vllm_url), flush=True)
    status = local.probe_vllm(
        args.vllm_url, model=args.model, api_key=os.environ.get("BIRD_LOCAL_VLLM_KEY") or None,
        check_structured=not args.skip_structured_check,
    )  # fmt: skip
    if not status.ok:
        if status.status == "down":
            from birds.harness.llm import normalize_base_url

            vport = (normalize_base_url(args.vllm_url).split("://", 1)[1].split("/", 1)[0].rpartition(":")[2]) or "8000"
            print(say("down", lang, url=status.base_url))
            print(
                "\n    "
                + local.vllm_command(args.model or local.DEFAULT_MODEL, int(vport) if vport.isdigit() else 8000)
            )
            print()
        else:
            print(say(status.status, lang, detail=status.detail, models=", ".join(status.models) or "-"))
        return 2
    print(say("ok", lang, model=status.model))
    if not args.model and "bird" not in (status.model or "").lower():
        print(say("other_model", lang, bird=local.DEFAULT_MODEL))
    print(say("structured", lang, kind=status.structured) if status.structured else say("no_structured", lang))
    if not port_free(args.port):
        print(say("port", lang, port=args.port))
        return 3
    if not grant_folders(args.folder, lang):
        return 2
    secret = local.load_or_create_secret(rotate=args.new_code)
    app = build(args, status, secret)
    hosted, here = links(args, secret)
    # a terminal shows the links with their secret (one click, nothing to type); a redirected output (bird.log of
    # the installers) never holds it: the installer reads the link with --link
    tty = bool(getattr(sys.stdout, "isatty", lambda: False)())
    show = (lambda link: link) if tty else without_secret  # noqa: E731
    bar = "─" * 64
    print(f"\n{bar}\n  {say('ready', lang)}\n\n  {say('open', lang, url=show(here))}")
    if args.port == local.DEFAULT_PORT:  # the hosted chat reaches the default port only (its CSP)
        print("  " + say("hosted", lang, link=show(hosted)))
    if not tty:
        print("  " + say("no_secret", lang, cmd=f"{Path(sys.executable).name} scripts/bird_local.py"))
    # which search the turns will use: SearXNG, Brave, or only Wikipedia (said, never silent)
    from birds.web.settings import Settings

    env = Settings.from_env()
    sx = args.searxng or env.searxng_url
    if not (sx or env.brave_api_key or env.tavily_api_key):
        print("  " + say("search_relay", lang, site=args.origins[0].split("://", 1)[-1]))
    elif sx or env.brave_api_key:
        from urllib.parse import urlsplit

        kinds = ([f"SearXNG ({urlsplit(sx).hostname})"] if sx else []) + (["Brave"] if env.brave_api_key else [])
        print("  " + say("search", lang, kind=" puis ".join(kinds) if lang == "fr" else " then ".join(kinds)))
    else:
        print("  " + say("search_wiki", lang))
    print("  " + folders_line(lang))
    cap = getattr(app.state.bird_local, "capacity", None)
    if cap is not None:
        print("  " + capacity_line(cap, lang))
    print(f"\n  {say('stop', lang)}\n{bar}\n", flush=True)
    if not args.no_browser:
        # the person stays on Bird's web page, already connected to this machine (or the page served here)
        # the hosted chat may only reach the default port (its CSP): another port opens the page served here
        target = here if args.open_local else hosted
        threading.Timer(1.0, lambda: webbrowser.open(target)).start()
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")  # loopback only, never 0.0.0.0
    return 0


if __name__ == "__main__":
    sys.exit(main())
