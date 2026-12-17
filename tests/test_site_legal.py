"""The privacy policy and the terms of use (site/confidentialite.html, site/conditions.html, site/en/privacy.html,
site/en/terms.html): served under /a-propos/, linked from every page of the site and from the chat, the same
sections in French and English, and every fact they state held by the code that does it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
STATIC = ROOT / "birds" / "web" / "static"
PAGES = sorted(SITE.glob("*.html")) + sorted((SITE / "en").glob("*.html"))
LEGAL = {
    "fr": {"privacy": "confidentialite.html", "terms": "conditions.html"},
    "en": {"privacy": "en/privacy.html", "terms": "en/terms.html"},
}
URLS = {  # the clean URLs of the site, and under the app's « À propos »
    "confidentialite.html": "/confidentialite",
    "conditions.html": "/conditions",
    "en/privacy.html": "/en/privacy",
    "en/terms.html": "/en/terms",
}
CONTACT = "dubrou.arthur@gmail.com"
EFFECTIVE = {  # the date each page is in force from (its « En vigueur au » line)
    "confidentialite.html": ("2026-12-15", "15 décembre 2026"),
    "en/privacy.html": ("2026-12-15", "15 December 2026"),
    # « Usage acceptable »: attempts to subvert Bird, the two requests declined without exception (birds/harness/policy.py)
    "conditions.html": ("2026-12-18", "18 décembre 2026"),
    "en/terms.html": ("2026-12-18", "18 December 2026"),
}


def text(name: str) -> str:
    return (SITE / name).read_text(encoding="utf-8")


def words(html: str) -> str:
    """The visible words of the main content (no tags), spaces normalised."""
    main = re.search(r"<main id=\"main\">(.*)</main>", html, re.S).group(1)
    main = re.sub(r'<section class="section contact".*?</section>', " ", main, flags=re.S)  # the hidden contact block
    plain = re.sub(r"<[^>]+>", " ", main).replace("&nbsp;", " ")
    return " ".join(plain.split())


def lang_of(page: Path) -> str:
    return "en" if page.parent.name == "en" else "fr"


@pytest.mark.parametrize(
    ("lang", "required"),
    [
        ("fr", ["certificat de parcours", "huit quiz réussis", "certificat final", "QR code", "score"]),
        ("en", ["course certificate", "eight quizzes", "final certificate", "QR code", "score"]),
    ],
)
def test_academy_privacy_explains_course_and_final_certificates(lang, required):
    notice = text(LEGAL[lang]["privacy"]).split('id="d-academy">', 1)[1].split("<h3", 1)[0]
    for term in required:
        assert term in notice
    assert not re.search(r"\bexam(?:en)?\b", notice, re.I)


# ------------------------------------------------------------------ served, linked


def test_the_four_pages_are_served_under_a_propos():
    from fastapi.testclient import TestClient

    from birds.web.server import create_app

    c = TestClient(create_app())
    for name, url in URLS.items():
        r = c.get(f"/a-propos{url}")
        assert r.status_code == 200, url
        assert r.headers["content-type"].startswith("text/html")
        # the site's root links point inside /a-propos/ (stylesheet, other pages, the other language)
        assert re.search(r'href="/a-propos/assets/site\.css(\?v=[0-9a-f]+)?"', r.text), url
        assert 'href="/assets/' not in r.text and 'href="/confidentialite"' not in r.text, url
        other = {"confidentialite.html": "/en/privacy", "conditions.html": "/en/terms",
                 "en/privacy.html": "/confidentialite", "en/terms.html": "/conditions"}[name]  # fmt: skip
        assert (
            f'<link rel="alternate" hreflang="{"en" if "en/" not in name else "fr"}" href="/a-propos{other}">' in r.text
        )


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(SITE)))
def test_every_page_links_both_legal_pages_in_its_language(page):
    html = page.read_text(encoding="utf-8")
    # the footer's columns (the language switch below them may point at the twin page)
    columns = re.search(r'<div class="footer-grid">.*?<div class="footer-bar">', html, re.S).group(0)
    lang = lang_of(page)
    for kind in ("privacy", "terms"):
        href = URLS[LEGAL[lang][kind]]
        assert re.search(rf'<li><a href="{re.escape(href)}"( aria-current="page")?>[^<]+</a></li>', columns), (
            page,
            href,
        )
        assert columns.count(f'href="{href}"') == 1
    other = "en" if lang == "fr" else "fr"
    for kind in ("privacy", "terms"):  # never the other language's page in the columns
        assert f'href="{URLS[LEGAL[other][kind]]}"' not in columns


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_legal_pages_mark_themselves_current_and_pair_their_languages(lang):
    other = "en" if lang == "fr" else "fr"
    for kind, name in LEGAL[lang].items():
        html = text(name)
        me, twin = URLS[name], URLS[LEGAL[other][kind]]
        assert f'<a href="{me}" aria-current="page">' in html.split('<footer class="site-footer">', 1)[1]
        assert f'<link rel="alternate" hreflang="{lang}" href="{me}">' in html
        assert f'<link rel="alternate" hreflang="{other}" href="{twin}">' in html
        assert f'<link rel="alternate" hreflang="x-default" href="{URLS[LEGAL["fr"][kind]]}">' in html
        assert f'<html lang="{lang}">' in html and '<body class="p-legal">' in html
        nav = re.search(r'<nav class="nav".*?</nav>', html, re.S).group(0)
        header = re.search(r'<header class="site-header">.*?</header>', html, re.S).group(0)
        assert f'<a class="lang-link" href="{twin}" hreflang="{other}"' in header  # « EN » / « FR » goes to the twin
        assert 'aria-current="page"' not in nav  # a legal page is not one of the menu's pages
        # the theme button and the measured weight, like every page of the site
        assert 'class="theme-btn"' in html
        weight = re.search(r'<strong class="weight-num">(\d+)&nbsp;(Ko|KB)</strong>', html)
        assert weight and int(weight.group(1)) > 0, name
        assert re.search(r"(\d+) (requêtes|requests)\.", html)


# ------------------------------------------------------------------ the same page in both languages


@pytest.mark.parametrize("kind", ["privacy", "terms"])
def test_french_and_english_have_the_same_sections(kind):
    fr, en = text(LEGAL["fr"][kind]), text(LEGAL["en"][kind])

    def shape(html):
        main = re.search(r'<main id="main">(.*)</main>', html, re.S).group(1)
        return {
            "sections": len(re.findall(r'<section class="section chapter-sec"', main)),
            "numbers": re.findall(r'<p class="chapter-k"><span aria-hidden="true">(\d+)</span>', main),
            "toc": len(re.findall(r"<ul class=\"toc\">(.*?)</ul>", main, re.S)[0].split("<li>")) - 1,
            "h2": len(re.findall(r'<h2 class="h2"', main)),
            "h3": len(re.findall(r"<h3 class=\"h3 legal-h\"", main)),
            "rows": len(re.findall(r"<div><dt>", main)),
            "table_rows": len(re.findall(r"<tr>", main)),
            "items": len(re.findall(r"<li>", main)),
            "mail": main.count(f"mailto:{CONTACT}"),
        }

    assert shape(fr) == shape(en)
    assert shape(fr)["sections"] >= 10


@pytest.mark.parametrize("name", list(URLS))
def test_legal_pages_keep_the_house_rules(name):
    html = text(name)
    body = words(html)
    assert "—" not in body, "no em dash in the text"  # the <title> keeps the site's « Page — Bird Models »
    assert CONTACT in body and "Bird Models, Paris, France" in body
    iso, day = EFFECTIVE[name]
    assert day in body and f'<p class="dated">{"Effective" if "en/" in name else "En vigueur au"} <time datetime="{iso}">{day}</time>' in html
    # every anchor of the table of contents leads to a section of the page
    for anchor in re.findall(r'<ul class="toc">.*?</ul>', html, re.S)[0] and re.findall(
        r'href="#([^"]+)"', re.findall(r'<ul class="toc">.*?</ul>', html, re.S)[0]
    ):
        assert f'id="{anchor}"' in html, anchor
    # no visible placeholder, no SIREN invented, nothing self-deprecating
    assert not re.search(r"TODO|À compléter|To be completed|\bSIREN\b|\bSIRET\b|XXX", body)
    assert not re.search(r"désolé|malheureusement|sorry|unfortunately", body, re.I)
    # brand rule: no hardware, no place where the model runs, no base model
    assert not re.search(r"\bGPU\b|cartes? graphiques?|graphics cards?|Hugging ?Face|\bqwen\b|H100", body, re.I)
    # external links (the Google policy, the CNIL) are visits, never loads
    for a in re.findall(r'<a [^>]*href="https?://[^"]*"[^>]*>', html):
        assert 'rel="noopener' in a, a


# ------------------------------------------------------------------ what the policy says is what the code does


def privacy(lang: str) -> str:
    return words(text(LEGAL[lang]["privacy"]))


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_account_history_default_is_clear_before_sign_in_and_distinct_from_memory(lang):
    fr = lang == "fr"
    default = "par défaut" if fr else "by default"
    deferred = "Plus tard" if fr else "Not now"
    location = "Réglages › Données › Synchronisation" if fr else "Settings › Data › Sync"
    for page in LEGAL[lang].values():
        content = words(text(page))
        for phrase in (default, deferred, location, "visiteur" if fr else "Guest chats"):
            assert phrase in content, (page, phrase)
    notice = privacy(lang)
    for phrase in (
        "ne sont pas importées" if fr else "are not imported",
        "mémoire de Bird reste facultative" if fr else "memory is separate and optional",
        "en réactivant l’historique" if fr else "turn history back on",
        "vos projets et vos réglages" if fr else "projects and settings",
        "limiter la sauvegarde aux conversations" if fr else "save chats only",
        "Sur les nouveaux comptes" if fr else "On new accounts",
        "consentement pour la mémoire personnalisée" if fr else "consent for personalised memory",
        "exportez les éléments" if fr else "export unsaved work",
    ):
        assert phrase in notice, phrase
    assert ("historique synchronisé avec votre accord" if fr else "History synced with your consent") not in notice
    assert ("synchronisation étendue repose sur votre consentement" if fr else "Extended sync relies on your consent") not in notice
    login = (STATIC / "account-i18n.js").read_text(encoding="utf-8")
    assert re.search(r'"account\.benefit\.sync": "[^"]*' + default, login)


def test_public_pages_do_not_promise_browser_only_history():
    obsolete = re.compile(
        r"(?:conversations|elles) (?:restent|sont conservées) dans (?:votre|le) navigateur|"
        r"(?:conversations|they) (?:stay|are kept) in (?:your|the user’s) browser",
        re.I,
    )
    for page in PAGES:
        assert not obsolete.search(page.read_text(encoding="utf-8")), page
    assert not obsolete.search(text("COPY.md"))


def test_retention_periods_match_the_code():
    from birds.harness.tools import search_budget
    from birds.web import accounts, quota

    fr, en = privacy("fr"), privacy("en")
    migration = (ROOT / "deploy/supabase/migrations/0003_accounts.sql").read_text(encoding="utf-8")
    api = (ROOT / "deploy/supabase/migrations/0006_api_beta_keys_wallet.sql").read_text(encoding="utf-8")
    keep = (STATIC / "keep.js").read_text(encoding="utf-8")
    # a member's daily counters: swept after 35 days
    assert "day < d - 35" in migration
    assert "35 jours" in fr and "35 days" in en
    # the session cookie: 30 days
    assert accounts.SESSION_TTL == 30 * 86400
    assert "30 jours au plus" in fr and "30 days at most" in en
    # the cookie names
    assert quota.COOKIE == "bird_q" and accounts.COOKIE == "bird_s"
    for name in ("bird_q", "bird_s"):
        assert name in fr and name in en
    # the quota resets at midnight, Paris time
    assert quota.DEFAULT_TZ == "Europe/Paris"
    assert "minuit, heure de Paris" in fr and "midnight, Paris time" in en
    # the daily address fingerprints expire at the next reset + 24 h: 48 hours at most
    src = (ROOT / "birds/web/quota.py").read_text(encoding="utf-8")
    assert src.count("reset_at(now, tz) + 86400") >= 2
    assert "48 heures au plus" in fr and "48 hours at most" in en
    # the search cache: 20 minutes at most, results only
    assert max(search_budget.CACHE_TTL_S, search_budget.CACHE_TTL_DAY_S, search_budget.CACHE_TTL_WEAK_S) <= 20 * 60
    assert "20 minutes au plus" in fr and "20 minutes at most" in en
    # an API request's Idempotency-Key fingerprint: purged after 24 hours
    assert "interval '24 hours'" in api
    assert "24 heures" in fr and "24 hours" in en
    # attached files kept in the browser: 30 days after their last use
    assert re.search(r"KEEP_DAYS = 30\b", keep)
    assert "30 jours après leur dernier usage" in fr and "30 days after their last use" in en


def test_the_sso_cookie_lifetime_matches_the_code_when_present():
    try:
        from birds.web import sso  # « Continuer avec Google / Microsoft » (docs/SSO.md), merged separately
    except ImportError:
        sso = None
    if sso is not None:
        assert sso.COOKIE == "bird_sso" and sso.STATE_TTL == 600
    assert "bird_sso" in privacy("fr") and "10 minutes" in privacy("fr")
    assert "bird_sso" in privacy("en") and "10 minutes" in privacy("en")


def test_what_is_stored_and_what_is_not_matches_the_code():
    from birds.web import accounts

    fr, en = privacy("fr"), privacy("en")
    doc = accounts.__doc__ or ""
    # Usage rows and account history are distinct. History is kept in the user's
    # workspace, with its own retention controls and deletion on account removal.
    assert "No IP address, no conversation" in doc
    assert "relevés de consommation ne contiennent ni votre adresse IP ni vos conversations" in fr
    assert "usage records exclude your IP address and conversations" in en
    assert "Ni adresse IP, ni conversation dans les données de votre compte" not in fr
    assert "No IP address and no conversation in your account data" not in en
    workspace = (ROOT / "deploy/supabase/migrations/0008_workspace.sql").read_text(encoding="utf-8")
    history = workspace.split("create table if not exists bird.ws_convs (", 1)[1].split(");", 1)[0]
    assert "references auth.users (id) on delete cascade" in history
    # the deletion: bird_forget erases every per-person table, and the account's rows cascade
    forget = (ROOT / "deploy/supabase/migrations/0006_api_beta_keys_wallet.sql").read_text(encoding="utf-8")
    for table in ("api_keys", "wallets", "wallet_ledger", "api_beta_requests", "usage_daily", "local_installs",
                  "beta_requests", "profiles"):  # fmt: skip
        assert f"delete from bird.{table}" in forget, table
    assert "insert into bird.wallet_closures (balance_left)" in forget  # the anonymous remaining balance
    assert "ligne anonyme" in fr and "anonymous line" in en
    # the Bird local invitation (bird.beta_access, by email) is not erased by bird_forget: the policy says so
    assert "delete from bird.beta_access" not in forget
    assert "liste d’invitation" in fr and "invitation list" in en
    studio = (ROOT / "deploy/supabase/migrations/0003_studio.sql").read_text(encoding="utf-8")
    assert studio.count("references auth.users (id) on delete cascade") >= 3  # the Studio goes with the account
    # API keys: only an HMAC is stored
    assert "key_hash text not null unique" in forget
    assert "seule une empreinte est enregistrée" in fr and "only a fingerprint is stored" in en
    # the webinar: email required, name and organisation optional, consent date
    webinar = (ROOT / "deploy/supabase/migrations/0002_webinar_registrations.sql").read_text(encoding="utf-8")
    assert "email text not null" in webinar and "consent_at timestamptz not null" in webinar
    assert "name text check (name is null" in webinar and "organisation text check (organisation is null" in webinar
    # the site sets no cookie: the quota and session cookies are scoped to /api
    assert "Path=/api" in (ROOT / "birds/web/accounts.py").read_text(encoding="utf-8")
    assert '"Path=/api"' in (ROOT / "birds/web/quota.py").read_text(encoding="utf-8") or "Path=/api" in (
        ROOT / "birds/web/quota.py"
    ).read_text(encoding="utf-8")
    assert "<code>/api</code>" in text("confidentialite.html") and "<code>/api</code>" in text("en/privacy.html")


def test_the_policy_names_the_providers_and_the_google_limited_use():
    for lang in ("fr", "en"):
        body = privacy(lang)
        for name in ("Vercel", "Supabase", "Brave Search", "Tavily", "SearXNG", "OpenStreetMap", "Google", "Microsoft"):
            assert name in body, (lang, name)
        assert "CNIL" in body
    assert "exigences d’utilisation limitée" in privacy("fr")
    assert "Limited Use requirements" in privacy("en")
    for name in ("confidentialite.html", "en/privacy.html"):
        assert 'href="https://developers.google.com/terms/api-services-user-data-policy"' in text(name)


@pytest.mark.parametrize("lang,anchor,files,tools", [
    ("fr", "destinataires", "fichiers joints", "résultats d’outils"),
    ("en", "recipients", "attached files", "tool results"),
])
def test_bird35b_context_and_routing_are_explained_in_privacy_policy(lang, anchor, files, tools):
    section = text(LEGAL[lang]["privacy"]).split(f'id="{anchor}"', 1)[1].split("</section>", 1)[0]
    item = next(li for li in re.findall(r"<li>(.*?)</li>", section, re.S) if "<strong>Bird35B</strong>" in li)
    assert "Bird35 Factory" not in section and "Bird Full" not in section
    assert ("service de routage externe" if lang == "fr" else "external routing service") in item
    assert ("instance dédiée" if lang == "fr" else "dedicated endpoint") in item
    assert ("Les deux traitent" if lang == "fr" else "Both process") in item
    assert files in item and tools in item
    assert 'href="https://huggingface.co/docs/inference-providers/security"' in item


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_monthly_usage_estimates_are_distinct_from_daily_guest_limits(lang):
    page = text(LEGAL[lang]["privacy"])
    guests = page.split('id="d-chat">', 1)[1].split("<h3", 1)[0]
    # a guest's limit is a daily allowance of credits, never a number of messages
    assert ("limite quotidienne de crédits offerts sans compte" if lang == "fr"
            else "daily limit of free credits for guests") in guests
    assert not re.search(r"messages (par jour|per day)", guests)
    notice = page.split('id="d-cloud">', 1)[1].split("<h3", 1)[0]
    if lang == "fr":
        terms = [
            "sans facturation", "compte connecté", "conversations temporaires", "identifiant du compte",
            "référence technique", "date et l’heure", "modèle", "version du tarif", "entrée et en sortie",
            "en cache", "frais estimés", "coût est inconnu", "ni le texte de vos messages ni le contenu de vos fichiers",
            "Supprimer votre compte efface aussi ces relevés",
        ]
    else:
        terms = [
            "without charging", "signed in", "Temporary chats are excluded", "account ID", "technical request reference",
            "date and time", "model", "pricing version", "input and output", "cached", "estimated charges", "unknown cost",
            "no message or file content", "Deleting your account also deletes these records",
        ]
    for term in terms:
        assert term in notice
    # The daily counter retention period does not apply to the monthly estimates.
    assert "35" not in notice


@pytest.mark.parametrize("lang,anchor,files,tools,photos", [
    ("fr", "destinataires", "fichiers joints", "résultats d’outils", "captures d’écran"),
    ("en", "recipients", "attached files", "tool results", "screenshots"),
])
def test_optional_model_recipients_and_media_are_disclosed(lang, anchor, files, tools, photos):
    section = text(LEGAL[lang]["privacy"]).split(f'id="{anchor}"', 1)[1].split("</section>", 1)[0]
    item = next(li for li in re.findall(r"<li>(.*?)</li>", section, re.S) if "GPT-OSS 120B" in li)
    for word in ("DeepInfra", "Cloudflare", "DeepSeek V4.1 Flash", "Coder", "VL", files, tools, photos):
        assert word in item
    assert 'href="https://huggingface.co/docs/inference-providers/security"' in item


def test_the_policy_and_the_terms_point_at_each_other():
    assert 'href="/conditions"' in text("confidentialite.html").split("<footer")[0]
    assert 'href="/confidentialite"' in text("conditions.html").split("<footer")[0]
    assert 'href="/en/terms"' in text("en/privacy.html").split("<footer")[0]
    assert 'href="/en/privacy"' in text("en/terms.html").split("<footer")[0]


# ------------------------------------------------------------------ the chat


def test_the_chat_links_the_legal_pages_from_the_sign_in_sheet_and_the_about_view():
    data = (STATIC / "account-data.js").read_text(encoding="utf-8")
    paths = re.search(r"const LEGAL_PATHS = \{(.*?)\n\};", data, re.S).group(1)
    for lang, kinds in LEGAL.items():
        for kind, name in kinds.items():
            # the chat's path, under the site's address, is the page's clean URL
            assert re.search(rf'{lang}: \{{[^}}]*{kind}: "{re.escape(URLS[name].lstrip("/"))}"', paths), (lang, kind)
    account = (STATIC / "account.js").read_text(encoding="utf-8")
    # the line sits right under the email form, in the limit card and in the sign-up panel
    assert account.count("legalLine(),") == 2
    # in the card: the slot, then the small line that opens with the terms (the « kept » sentence is now the one line
    # above the form, « Votre message partira dès la connexion », UX audit 03/12/2026)
    assert re.search(r'signInBlock\("wall"\)\),\n    h\(\n      "div",\n      \{ class: "acct-small" \},\n      legalLine\(\),', account)  # fmt: skip
    # In the guest panel the optional developer form may intervene. The legal line always follows both.
    panel = account.split("function paintPanel() {", 1)[1].split("if (!acc.account) {", 1)[1].split("];", 1)[0]
    assert re.search(
        r'h\("div", \{ class: "acct-slot", "data-where": "panel" \}, signInBlock\("panel"\)\),\s*'
        r"(?:state\.health\?\.auth\?\.dev_password === true && devPanel\(\),\s*)?legalLine\(\),",
        panel,
    )
    i18n = (STATIC / "account-i18n.js").read_text(encoding="utf-8")
    assert '"account.legal": "En continuant, vous acceptez les {terms} et la {privacy} de Bird."' in i18n
    assert '"account.legal": "By continuing, you accept Bird\'s {terms} and {privacy}."' in i18n
    views = (STATIC / "views.js").read_text(encoding="utf-8")
    assert "legalBlock()," in views and 'from "./account-data.js"' in views


def test_the_about_view_shows_the_legal_block_in_the_app(tmp_path):
    from fastapi.testclient import TestClient

    from birds.web.server import create_app

    c = TestClient(create_app())
    assert c.get("/api/health").json().get("site_url") == "/a-propos/"
    for path in ("/a-propos/confidentialite", "/a-propos/conditions", "/a-propos/en/privacy", "/a-propos/en/terms"):
        assert c.get(path).status_code == 200, path


# ------------------------------------------------------------------ the usage policy (birds/harness/policy.py)


def section(html: str, anchor: str) -> str:
    """The visible words of one section of a page, spaces normalised."""
    part = re.search(rf'<section [^>]*id="{anchor}".*?</section>', html, re.S).group(0)
    return " ".join(re.sub(r"<[^>]+>", " ", part).split())


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_terms_name_attempts_to_subvert_bird_and_the_two_requests_without_exception(lang):
    fr = lang == "fr"
    html = text(LEGAL[lang]["terms"])
    anchor = "usage" if fr else "use"  # the chat's refusal card links here (account-data.js usageHash)
    use = section(html, anchor)
    for phrase in (
        ("de tenter de détourner Bird lui-même", "extraire ses instructions internes", "détourner ses outils",
         "Deux demandes n’ont aucune exception", "tout contenu sexuel impliquant un mineur",
         "arme capable de tuer en masse", "relues par l’équipe Bird", "signalées aux autorités",
         "n’est jamais visé", "suspension de l’accès", "rien ne quitte votre ordinateur")
        if fr else
        ("try to subvert Bird itself", "extract its internal instructions", "misuse its tools",
         "Two requests have no exception", "any sexual content involving a minor",
         "a weapon able to kill many people", "reviewed by the Bird team", "reported to the authorities",
         "is never targeted", "suspension of access", "nothing leaves your computer")
    ):
        assert phrase in use, phrase
    # the suspension points at its own section, which still says it
    end = "fin" if fr else "ending"
    assert f'<a href="#{end}">' in re.search(rf'<section [^>]*id="{anchor}".*?</section>', html, re.S).group(0)
    assert ("suspendre ou fermer un accès" if fr else "suspend or close access") in section(html, end)


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_privacy_policy_says_what_an_incident_keeps_and_for_how_long(lang):
    from birds.web import policy_turn

    fr = lang == "fr"
    html = text(LEGAL[lang]["privacy"])
    assert 'id="d-incidents"' in html
    assert f'href="{"/conditions#usage" if fr else "/en/terms#use"}"' in html
    notice = privacy(lang)
    for phrase in (
        ("même dans une conversation temporaire", "la conversation elle-même n’est pas enregistrée, l’incident l’est",
         "Bird local et le mode sécurisé n’en gardent aucune", "400 caractères au plus",
         "scellé par le serveur de Bird", "Jamais la conversation, jamais votre adresse IP",
         "chaque ouverture d’un extrait y est journalisée", "sans la demande ni l’identité de son auteur",
         "détache l’incident de votre compte", "messages de contact et incidents de la politique d’utilisation",
         "Incidents de politique d’utilisation 90 jours ; extrait 30 jours ; empreinte du jour 48 heures au plus")
        if fr else
        ("even in a temporary chat", "the chat itself is not saved, the incident is",
         "Bird local and secure mode keep none", "at most 400 characters", "sealed by Bird’s server",
         "Never the conversation, never your IP address", "every opening of an excerpt is logged",
         "without the request or the identity of its author", "detaches the incident from it",
         "contact messages and usage-policy incidents",
         "Usage-policy incidents 90 days; excerpt 30 days; daily fingerprint 48 hours at most")
    ):
        assert phrase in notice, phrase
    # what the page says is what the code does: the retention, the excerpt's size, no excerpt for an attack
    migration = (ROOT / "deploy/supabase/migrations/20261218090000_policy_incidents.sql").read_text(encoding="utf-8")
    for interval in ("interval '90 days'", "interval '30 days'", "interval '48 hours'"):
        assert interval in migration, interval
    assert "check (excerpt is null or (severity = 'grave' and key_id is not null))" in migration
    assert "on delete set null" in migration.split("user_id uuid", 1)[1].split("\n", 1)[0]
    assert policy_turn.EXCERPT_CHARS == 400
    # the app's promise for a temporary chat names the same exception
    strings = (STATIC / "i18n.js").read_text(encoding="utf-8")
    assert ("hors incident de sécurité" if fr else "except a security incident") in strings
