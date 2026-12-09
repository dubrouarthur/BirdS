"""Bird Ads, the routes (birds/web/ads.py, docs/ADS.md). Everything answers 404 unless ``BIRD_ADS=1``.

- ``POST /api/ads/pick``: the page asks, after an answer, whether a sponsored card goes under it. The server decides
  from the current message only, and only for a visitor without an account or a free account on the hosted model.
- ``POST /api/ads/seen``: the page reports the card was really displayed: 1 credit, once per token.
- ``GET /api/ads/go?t=<token>``: the card's link. 3 credits once per token, then a 302 to the campaign's STORED
  link (never a URL of the request).
- ``GET /ads``: the public page for advertisers (FR / EN).
- ``/api/admin/ads…``: the owner's console (campaigns, validation, credits), behind the admin session.

Nothing here logs a message, a keyword or an address: one line per event with the kind and whether it was charged.
"""

from __future__ import annotations

import html
import json
import re
from typing import Literal

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from . import ads as ads_mod
from . import assets, tokens
from .accounts import Window

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class PickBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(max_length=8000)  # the CURRENT user message, nothing else of the conversation
    lang: Literal["fr", "en"] = "fr"
    temporary: bool = False  # a temporary chat: never an ad
    studio: bool = False  # a Bird AI Studio agent answers: never an ad
    answers: int = Field(default=1, ge=1, le=100_000)  # this answer's rank in the conversation
    shown: int = Field(default=0, ge=0, le=1000)  # ads already shown in the conversation
    last: int | None = Field(default=None, ge=1, le=100_000)  # the rank of the answer that carried the last one


class SeenBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(max_length=600)


class CampaignBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    advertiser: str = Field(max_length=200)
    title: str = Field(max_length=300)
    text: str = Field(max_length=600)
    url: str = Field(max_length=600)
    keywords: list[str] = Field(max_length=200)
    lang: str = Field(default="both", max_length=8)


class StatusBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(max_length=16)


class CreditsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    credits: int = Field(ge=-ads_mod.GRANT_MAX, le=ads_mod.GRANT_MAX)


def _log(kind: str, **extra) -> None:
    print(json.dumps({"event": "ads", "kind": kind, **extra}), flush=True)  # no message, keyword, address or id


def register(app, s, *, guard_request, check_access, api_error, client_ip, mode_of, member_of) -> ads_mod.Ads:
    """``mode_of(request)``: "server" | "demo" | "user" | None; ``member_of(request)``: the signed-in person or None."""
    ads = app.state.ads = ads_mod.from_settings(s)
    go_window = Window(30, 60)  # clicks per network and per minute, in this process

    def closed():
        return api_error(404, "not_found", "not found")

    def audience(request: Request) -> str | None:
        """Why this request never gets an ad, or None: the hosted model only (never Bird local, the secure mode, a
        visitor's own endpoint, the scripted demo unless BIRD_ADS_DEMO), a visitor or a free account only."""
        if getattr(app.state, "bird_local", None) is not None or getattr(s, "local_llm", None) is not None:
            return "local"
        mode = mode_of(request)
        if mode == "demo":
            if not ads.demo:
                return "mode"
        elif mode != "server" or getattr(app.state, "server_backend", None) is None:
            return "mode"
        member = member_of(request)
        if member is not None and getattr(member, "tier", "free") != "free":
            return "tier"  # « pro » (and any tier that is not the free one): no ad
        return None

    @app.post("/api/ads/pick")
    def ads_pick(body: PickBody, request: Request) -> dict:
        if not ads.enabled:
            raise closed()
        guard_request(request)
        check_access(request)
        why = audience(request)
        if why is None and body.temporary:
            why = "temporary"
        if why is None and body.studio:
            why = "studio"
        if why is None and not ads.paced(body.answers, body.shown, body.last):
            why = "pace"
        if why is not None:
            return {"ad": None, "why": why}
        campaign, why = ads.pick(body.message, body.lang, client_ip(request))
        if campaign is None:
            if why == "unavailable":
                _log("pick", ok=False)
            return {"ad": None, "why": why}
        token = ads.seal(campaign)
        return {"ad": {**campaign.card(), "token": token, "go": "/api/ads/go?t=" + token}, "why": "ok"}

    @app.post("/api/ads/seen")
    def ads_seen(body: SeenBody, request: Request) -> dict:
        if not ads.enabled:
            raise closed()
        guard_request(request)
        try:
            got = ads.charge(body.token, "view")
        except tokens.TokenError:
            raise api_error(400, "bad_token", "this token is not valid") from None
        except ads_mod.AdsUnavailable:
            _log("view", ok=False)
            raise api_error(503, "ads_unavailable", "try again shortly") from None
        _log("view", ok=got["ok"], charged=got["charged"])
        return {"ok": True}  # never the balance, the charge or the campaign's state to a browser

    @app.get("/api/ads/go", include_in_schema=False)
    def ads_go(request: Request, t: str = ""):
        """The card's link: only ever to the campaign's stored URL. A forged token is a 404; a token past its
        life, a replay or a store that is away never charges."""
        if not ads.enabled:
            raise closed()
        if not go_window.allow(ads_mod.quota_mod.network(client_ip(request))):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        try:
            got = ads.charge(t, "click")
        except tokens.TokenError:
            raise closed() from None
        except ads_mod.AdsUnavailable:
            _log("click", ok=False)
            return RedirectResponse("/", status_code=302)  # no link is known without the store: back to Bird
        _log("click", ok=got["ok"], charged=got["charged"])
        return RedirectResponse(got["url"] if got["ok"] and got["url"] else "/", status_code=302,
                                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})  # fmt: skip

    @app.get("/ads", include_in_schema=False)
    def ads_page(request: Request) -> HTMLResponse:
        if not ads.enabled:
            raise closed()
        asked = request.query_params.get("lang")
        lang = asked if asked in ("fr", "en") else assets.page_lang(request.headers.get("accept-language"))
        return HTMLResponse(page_html(lang, getattr(s, "ads_contact", None)),
                            headers={"Cache-Control": "no-cache", "Vary": "Accept-Language"})  # fmt: skip

    return ads


def register_admin(app, ads: ads_mod.Ads, adm, api_error) -> None:
    """« Annonces » in the owner's console: every route behind the admin session (``adm.gate``); a write also wants
    the same origin and the X-Bird-Admin header."""
    from .admin import audit

    def store(request: Request, *, write: bool = False):
        p = adm.gate(request, write=write)
        if not ads.enabled:
            raise api_error(404, "not_found", "not found")
        if ads.store is None:
            raise api_error(503, "no_database", "Bird's database is not configured on this deployment")
        return p, ads.store

    def run(call):
        try:
            return call()
        except ads_mod.AdsUnavailable:
            raise api_error(503, "unavailable", "the database did not answer, try again shortly") from None

    def cid(raw: str) -> str:
        value = (raw or "").lower()
        if not _UUID.fullmatch(value):
            raise api_error(404, "not_found", "not found")
        return value

    def fields(body: CampaignBody) -> dict:
        try:
            return ads_mod.clean_campaign(body.model_dump())
        except ads_mod.AdError as e:
            raise api_error(422, e.code, e.message) from None

    def found(campaign) -> dict:
        if campaign is None:
            raise api_error(404, "not_found", "no such campaign")
        return {"ok": True, "campaign": campaign.admin()}

    @app.get("/api/admin/ads", include_in_schema=False)
    def admin_ads(request: Request) -> dict:
        _, st = store(request)
        rows = [c.admin() for c in run(st.list)]
        totals = {k: sum(r[k] for r in rows) for k in ("views", "clicks", "spent", "balance")}
        return {"rows": rows, "total": len(rows), "totals": totals, "demo": ads.demo,
                "pricing": {"view": ads_mod.VIEW_COST, "click": ads_mod.CLICK_COST, "min": ads_mod.MIN_BALANCE},
                "limits": {"title": ads_mod.TITLE_MAX, "text": ads_mod.TEXT_MAX, "advertiser": ads_mod.NAME_MAX,
                           "keywords": [ads_mod.KEYWORDS_MIN, ads_mod.KEYWORDS_MAX]}}  # fmt: skip

    @app.post("/api/admin/ads", include_in_schema=False)
    def admin_ads_create(body: CampaignBody, request: Request) -> dict:
        p, st = store(request, write=True)
        clean = fields(body)
        campaign = run(lambda: st.create(clean))
        audit("ads_create", p["via"], True, campaign.id)
        return found(campaign)

    @app.post("/api/admin/ads/{campaign_id}", include_in_schema=False)
    def admin_ads_update(campaign_id: str, body: CampaignBody, request: Request) -> dict:
        p, st = store(request, write=True)
        campaign_id, clean = cid(campaign_id), fields(body)
        campaign = run(lambda: st.update(campaign_id, clean))
        audit("ads_update", p["via"], campaign is not None, campaign_id)
        return found(campaign)

    @app.post("/api/admin/ads/{campaign_id}/status", include_in_schema=False)
    def admin_ads_status(campaign_id: str, body: StatusBody, request: Request) -> dict:
        p, st = store(request, write=True)
        campaign_id = cid(campaign_id)
        if body.status not in ads_mod.STATUSES:
            raise api_error(422, "bad_status", "status is pending, active, paused or rejected")
        campaign = run(lambda: st.set_status(campaign_id, body.status))
        audit("ads_" + body.status, p["via"], campaign is not None, campaign_id)
        return found(campaign)

    @app.post("/api/admin/ads/{campaign_id}/credits", include_in_schema=False)
    def admin_ads_credits(campaign_id: str, body: CreditsBody, request: Request) -> dict:
        p, st = store(request, write=True)
        campaign_id = cid(campaign_id)
        if body.credits == 0:
            raise api_error(422, "bad_credits", "credits is a number other than 0")
        campaign = run(lambda: st.grant(campaign_id, body.credits))
        audit("ads_credits", p["via"], campaign is not None, campaign_id, credits=body.credits)
        return found(campaign)


# ---------------------------------------------------------------- the public page /ads

MARK = ('<svg class="ad-mark" viewBox="0 0 64 56" aria-hidden="true" focusable="false"><path d="M5 49C15 45.5 26 40.5 '
        '36 34.5c3-1.8 5.2-5.1 8.4-7.1 3.9-2.4 8.6-1.5 10.8 1.9L61.5 30.4l-5.6 2.3c-1 3.1-3.4 5.7-6.9 7.4C38 45.2 22 '
        '49.5 5 49z"/><path d="M40.5 31.5C38.5 21 30 10.5 14.5 5.5c4.2 6.8 6.2 14.2 8.2 20.9 1.3 4.3 3.3 8.2 6.8 '
        '11.3z"/><path d="M43.5 28.5c.5-7.8 3.8-15.8 10.8-22.3-1 5.9-.3 10.7-.8 15.3-.3 3.2-1.7 5.8-4.6 7.6z"/></svg>')  # fmt: skip

PAGE_TEXT = {
    "fr": {
        "title": "Bird Ads · la publicité contextuelle, sans profil",
        "desc": "Bird Ads : des annonces choisies d'après le message en cours, jamais d'après la personne. "
                "1 crédit par affichage, 3 crédits par clic.",
        "skip": "Aller au contenu",
        "open": "Ouvrir Bird",
        "other": "English",
        "other_lang": "en",
        "eyebrow": "Bird Ads",
        "beta": "Bêta",
        "h1": "La bonne annonce, au bon moment. Sans rien savoir de la personne.",
        "lead": "Bird Ads place votre message sous une réponse de Bird quand la question s'y prête, et seulement "
                "là. Le choix se fait d'après les mots du message en cours : pas de profil, pas d'historique, pas "
                "de traceur.",
        "sample_h": "À quoi ressemble une annonce",
        "sample_p": "Une carte sobre, toujours sous la réponse, toujours étiquetée « Sponsorisé ». Jamais dans le "
                    "texte de Bird.",
        "sample_q": "Quel vélo électrique choisir pour aller au travail ?",
        "sample_tag": "Sponsorisé",
        "sample_by": "Cycles Hirondelle (exemple)",
        "sample_title": "Le vélo électrique qui aime les côtes",
        "sample_text": "Essai gratuit de 14 jours, atelier d'entretien inclus la première année.",
        "sample_why": "Pourquoi cette annonce ?",
        "sample_note": "Exemple fictif",
        "how_h": "Comment ça marche",
        "how": [
            ("Vous décrivez votre campagne", "Un nom, un titre de 60 caractères, un texte de 140, un lien https et "
             "2 à 20 mots-clés, en français, en anglais ou les deux."),
            ("L'équipe Bird la valide", "Chaque campagne est relue avant tout affichage. Rien ne part en ligne "
             "sans cette validation."),
            ("Bird l'affiche quand la question s'y prête", "Vos mots-clés sont comparés au message en cours, mot "
             "pour mot. Pas de correspondance, pas d'annonce."),
        ],
        "price_h": "Des tarifs en crédits, lisibles",
        "price_view": "1 crédit",
        "price_view_l": "par affichage",
        "price_view_p": "Compté quand la carte est réellement apparue à l'écran.",
        "price_click": "3 crédits",
        "price_click_l": "par clic",
        "price_click_p": "Compté une seule fois par annonce affichée, au passage vers votre site.",
        "price_note": "Achat de crédits en bêta : les crédits sont attribués par l'équipe Bird. Une campagne "
                      "s'arrête d'elle-même sous 3 crédits : jamais de dépassement.",
        "promise_h": "Ce que nous promettons aux personnes qui utilisent Bird",
        "promises": [
            ("Contextuel, rien d'autre", "L'annonce est choisie d'après le message en cours. Ni profil, ni "
             "historique, ni centre d'intérêt déduit."),
            ("Aucun traceur", "Pas de cookie publicitaire, pas de pixel. Le navigateur ne contacte aucun tiers : "
             "tout passe par le serveur de Bird."),
            ("Des sujets tenus à l'écart", "Santé, argent personnel, politique, religion, sexualité, enfants, "
             "justice, détresse : jamais d'annonce. Dans le doute, pas d'annonce."),
            ("De la mesure", "Une annonce au plus par réponse, jamais deux réponses de suite, quatre au plus "
             "par conversation."),
            ("Toujours identifiable", "« Sponsorisé », le nom de l'annonceur et « Pourquoi cette annonce ? » "
             "sur chaque carte. Le modèle ne voit jamais les annonces."),
            ("Des espaces sans annonce", "L'offre Pro, les conversations temporaires, Bird local, le mode "
             "sécurisé, Bird AI Studio et l'API n'en affichent jamais."),
        ],
        "measure_h": "Ce que vous mesurez",
        "measure_p": "Par campagne : les affichages, les clics et les crédits dépensés. Rien sur les personnes : "
                     "ni message, ni adresse, ni identifiant. C'est le prix d'une publicité que l'on peut regarder "
                     "en face.",
        "cta_h": "Lancer une campagne",
        "cta_p": "Bird Ads ouvre en bêta, avec un petit nombre d'annonceurs. Les crédits sont attribués par "
                 "l'équipe.",
        "cta_contact": "Écrire à l'équipe",
        "foot": "Bird, l'IA conçue en France. Rapprocher les besoins de l'énergie disponible.",
    },
    "en": {
        "title": "Bird Ads · contextual advertising, no profile",
        "desc": "Bird Ads: ads chosen from the current message, never from the person. 1 credit per display, "
                "3 credits per click.",
        "skip": "Skip to content",
        "open": "Open Bird",
        "other": "Français",
        "other_lang": "fr",
        "eyebrow": "Bird Ads",
        "beta": "Beta",
        "h1": "The right ad at the right moment. Knowing nothing about the person.",
        "lead": "Bird Ads places your message under one of Bird's answers when the question calls for it, and "
                "only there. The choice is made from the words of the current message: no profile, no history, no "
                "tracker.",
        "sample_h": "What an ad looks like",
        "sample_p": "A sober card, always under the answer, always labelled \"Sponsored\". Never inside Bird's "
                    "text.",
        "sample_q": "Which electric bike should I pick for commuting?",
        "sample_tag": "Sponsored",
        "sample_by": "Swallow Cycles (sample)",
        "sample_title": "The electric bike that loves hills",
        "sample_text": "Free 14-day trial, first year of servicing included.",
        "sample_why": "Why this ad?",
        "sample_note": "Fictitious example",
        "how_h": "How it works",
        "how": [
            ("You describe your campaign", "A name, a 60-character title, a 140-character text, an https link and "
             "2 to 20 keywords, in French, in English or both."),
            ("The Bird team validates it", "Every campaign is reviewed before any display. Nothing goes live "
             "without that validation."),
            ("Bird shows it when the question calls for it", "Your keywords are compared with the current "
             "message, word for word. No match, no ad."),
        ],
        "price_h": "Clear pricing, in credits",
        "price_view": "1 credit",
        "price_view_l": "per display",
        "price_view_p": "Counted when the card has really appeared on screen.",
        "price_click": "3 credits",
        "price_click_l": "per click",
        "price_click_p": "Counted once per displayed ad, on the way to your site.",
        "price_note": "Credit purchase is in beta: credits are granted by the Bird team. A campaign stops by "
                      "itself under 3 credits: never an overrun.",
        "promise_h": "What we promise the people who use Bird",
        "promises": [
            ("Contextual, nothing else", "The ad is chosen from the current message. No profile, no history, no "
             "inferred interest."),
            ("No tracker", "No advertising cookie, no pixel. The browser contacts no third party: everything "
             "goes through Bird's server."),
            ("Subjects kept apart", "Health, personal money, politics, religion, sexuality, children, legal "
             "matters, distress: never an ad. When in doubt, no ad."),
            ("Restraint", "One ad at most per answer, never on two answers in a row, four at most per "
             "conversation."),
            ("Always identifiable", "\"Sponsored\", the advertiser's name and \"Why this ad?\" on every card. The "
             "model never sees the ads."),
            ("Ad-free spaces", "The Pro plan, temporary chats, Bird local, the secure mode, Bird AI Studio and "
             "the API never show any."),
        ],
        "measure_h": "What you measure",
        "measure_p": "Per campaign: displays, clicks and credits spent. Nothing about people: no message, no "
                     "address, no identifier. That is the price of advertising you can look in the eye.",
        "cta_h": "Start a campaign",
        "cta_p": "Bird Ads opens in beta, with a small number of advertisers. Credits are granted by the team.",
        "cta_contact": "Write to the team",
        "foot": "Bird, the AI designed in France. Bringing needs closer to available energy.",
    },
}


def contact_href(value: str | None) -> str | None:
    """BIRD_ADS_CONTACT as a link: an address (mailto:) or an https URL; anything else is not shown."""
    value = (value or "").strip()
    if re.fullmatch(r"[\w.+-]{1,64}@[\w-]+(\.[\w-]+)+", value):
        return "mailto:" + value
    try:
        return ads_mod.clean_url(value)
    except ads_mod.AdError:
        return None


def page_html(lang: str, contact: str | None = None) -> str:
    """The advertisers' page: drawn here, no script but the theme's, the app's own tokens (light and dark)."""
    tx = PAGE_TEXT["en" if lang == "en" else "fr"]
    e = html.escape
    b = f"/static/v/{assets.version()}/"
    sheets = "".join(f'<link rel="stylesheet" href="{b}{n}" />' for n in (assets.BUNDLE, "ads.css"))
    steps = "".join(f'<li class="ad-step"><span class="ad-step-n" aria-hidden="true">{i}</span><h3>{e(h)}</h3>'
                    f"<p>{e(p)}</p></li>" for i, (h, p) in enumerate(tx["how"], 1))  # fmt: skip
    promises = "".join(f'<li class="ad-promise"><h3>{e(h)}</h3><p>{e(p)}</p></li>' for h, p in tx["promises"])
    href = contact_href(contact)
    cta = (f'<a class="btn btn-primary" href="{e(href)}" rel="noopener noreferrer">{e(tx["cta_contact"])}</a>'
           if href else "")  # fmt: skip
    sample = (
        f'<div class="ad-sample" aria-label="{e(tx["sample_note"])}"><p class="ad-sample-q">{e(tx["sample_q"])}</p>'
        f'<div class="ad-card ad-card-static"><div class="ad-head"><span class="ad-tag">{e(tx["sample_tag"])}</span>'
        f'<span class="ad-by">{e(tx["sample_by"])}</span></div><div class="ad-link"><span class="ad-title">'
        f'{e(tx["sample_title"])}</span><span class="ad-text">{e(tx["sample_text"])}</span>'
        f'<span class="ad-host">example.org</span></div><p class="ad-why-static">{e(tx["sample_why"])}</p></div>'
        f'<p class="ad-sample-note">{e(tx["sample_note"])}</p></div>'
    )
    return (
        f'<!doctype html><html lang="{lang}" class="ad-html"><head><meta charset="utf-8" />'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />'
        '<meta name="color-scheme" content="light dark" /><meta name="referrer" content="no-referrer" />'
        f'<title>{e(tx["title"])}</title><meta name="description" content="{e(tx["desc"])}" />'
        f'<link rel="icon" href="{b}brand/favicon.svg" type="image/svg+xml" />{sheets}'
        f'<script src="{b}theme.js"></script></head><body class="ad-page">'
        f'<a class="ad-skip" href="#ad-main">{e(tx["skip"])}</a>'
        f'<header class="ad-top"><a class="ad-brand" href="/" aria-label="Bird">{MARK}<span>Bird</span>'
        f'<span class="ad-brand-sub">Ads</span></a><nav class="ad-top-nav" aria-label="Bird Ads">'
        f'<a class="btn btn-quiet" href="/ads?lang={tx["other_lang"]}" lang="{tx["other_lang"]}" '
        f'hreflang="{tx["other_lang"]}">{e(tx["other"])}</a>'
        f'<a class="btn btn-primary" href="/">{e(tx["open"])}</a></nav></header>'
        f'<main class="ad-main" id="ad-main"><section class="ad-hero"><p class="ad-eyebrow">{e(tx["eyebrow"])}'
        f'<span class="ad-beta">{e(tx["beta"])}</span></p><h1>{e(tx["h1"])}</h1>'
        f'<p class="ad-lead">{e(tx["lead"])}</p></section>'
        f'<section class="ad-sec ad-sec-sample" aria-labelledby="ad-h-sample"><div><h2 id="ad-h-sample">'
        f'{e(tx["sample_h"])}</h2><p>{e(tx["sample_p"])}</p></div>{sample}</section>'
        f'<section class="ad-sec" aria-labelledby="ad-h-how"><h2 id="ad-h-how">{e(tx["how_h"])}</h2>'
        f'<ol class="ad-steps">{steps}</ol></section>'
        f'<section class="ad-sec" aria-labelledby="ad-h-price"><h2 id="ad-h-price">{e(tx["price_h"])}</h2>'
        f'<ul class="ad-prices"><li class="ad-price"><strong>{e(tx["price_view"])}</strong>'
        f'<span class="ad-price-l">{e(tx["price_view_l"])}</span><p>{e(tx["price_view_p"])}</p></li>'
        f'<li class="ad-price"><strong>{e(tx["price_click"])}</strong><span class="ad-price-l">'
        f'{e(tx["price_click_l"])}</span><p>{e(tx["price_click_p"])}</p></li></ul>'
        f'<p class="ad-note"><span class="ad-beta">{e(tx["beta"])}</span>{e(tx["price_note"])}</p></section>'
        f'<section class="ad-sec" aria-labelledby="ad-h-promise"><h2 id="ad-h-promise">{e(tx["promise_h"])}</h2>'
        f'<ul class="ad-promises">{promises}</ul></section>'
        f'<section class="ad-sec" aria-labelledby="ad-h-measure"><h2 id="ad-h-measure">{e(tx["measure_h"])}</h2>'
        f'<p class="ad-measure">{e(tx["measure_p"])}</p></section>'
        f'<section class="ad-cta" aria-labelledby="ad-h-cta"><h2 id="ad-h-cta">{e(tx["cta_h"])}</h2>'
        f'<p>{e(tx["cta_p"])}</p>{cta}</section>'
        f'<footer class="ad-foot">{MARK}<p>{e(tx["foot"])}</p></footer></main></body></html>'
    )
