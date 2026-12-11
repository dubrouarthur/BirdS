"""A deck the agent hands over is checked before it is built, and its defects go back to the model (acceptance
check in the tool loop, the mechanics of qwen-code's edit → verify → fix round; QwenLM/qwen-code, Apache-2.0).

Owner's report, 11/12/2026 (production, Bird 35B Fast): « Fais une présentation sur la tour Eiffel » gave 3 slides in
16 s — a cover whose subtitle was « … », and 2 thin slides copied from one encyclopedia card. Nothing looked at the
deck between the model's call and the file.

``defects`` reads the call's own arguments (structure only: no topic, no word of the request): an empty
placeholder, a slide with only a title, a thin slide, a title used twice, a deck shorter than a presentation when no
number was asked (the model says the number with ``total``, which the builder obeys exactly). ``review`` sends them
back as the tool's result, at most ``ROUNDS`` times in a turn; after that the deck is built from what is sound
(``clean``) and the result says what is still thin, so the answer cannot claim more than the file holds. The model
decides the outline and writes every slide; the harness only refuses to ship a defect silently."""

from __future__ import annotations

import re

ROUNDS = 2  # fix rounds per turn; then the deck is built and what is left is said
MIN_CONTENT = 6  # content slides of a presentation when the person asked for no number
MAX_CONTENT = 10
THIN_WORDS = 6  # a slide whose bullets hold fewer words than this says nothing
_HOLDER = re.compile(r"(?is)^[\s\W_]*(?:(?:todo|tbd|tbc|n/?a|lorem\s+ipsum\b.*|contenu|content|placeholder|"
                     r"sous[- ]?titre|subtitle|titre|title|texte|text|[àa]\s+compl[ée]ter|to\s+be\s+completed|"
                     r"<[^<>\n]{1,40}>|\[[^\[\]\n]{1,40}\])[\s\W_]*)?$")


def holder(text) -> bool:
    """« … », « ... », « TBD », « [à compléter] », « Sous-titre », or nothing at all."""
    return bool(_HOLDER.match(str(text or "")))


_DATE_WORD = re.compile(r"(?i)^(?:\d+(?:er|e|st|nd|rd|th)?|janv(?:ier)?|f[ée]vr(?:ier)?|mars|avr(?:il)?|mai|juin|"
                        r"juil(?:let)?|ao[uû]t|sept(?:embre)?|oct(?:obre)?|nov(?:embre)?|d[ée]c(?:embre)?|"
                        r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
                        r"sep(?:tember)?|october|november|dec(?:ember)?|lundi|mardi|mercredi|jeudi|vendredi|samedi|"
                        r"dimanche|monday|tuesday|wednesday|thursday|friday|saturday|sunday|le|the|of|du|de)$")


def written(text) -> bool:
    """A subtitle someone wrote: at least three words once the words of a date are set aside (« 11 décembre 2026 »
    and « Décembre 2026 » are dates, « Trois siècles de fer et de lumière » is a subtitle)."""
    words = re.findall(r"\w+", str(text or ""), flags=re.UNICODE)
    return not holder(text) and len([w for w in words if not _DATE_WORD.match(w)]) >= 3


def _bullets(s: dict) -> list[str]:
    return [str(b) for b in (s.get("bullets") or []) if isinstance(b, str | int | float) and not holder(b)]


def _words(texts: list[str]) -> int:
    return sum(len(re.findall(r"\w+", t, flags=re.UNICODE)) for t in texts)


def defects(args: dict, total: int | None = None) -> list[str]:
    """What is wrong with the deck as called, in the model's terms (slide numbers as it gave them, 1-based)."""
    out: list[str] = []
    slides = [s for s in args.get("slides") or [] if isinstance(s, dict)]
    if holder(args.get("title")):
        out.append("the deck's title is empty or a placeholder: give the real title")
    sub = args.get("subtitle")
    if sub is None or not str(sub).strip():
        # live 11/12/2026 (deck F, looked at): a cover with the title, the date and « 11 diapositives », no sentence
        out.append("the title slide has no subtitle: give `subtitle`, one written phrase of 4 to 12 words that says "
                   "what the deck shows or its angle (the builder adds the date itself)")
    elif holder(sub):
        out.append("the subtitle is an empty placeholder (« … »): write a real subtitle, one phrase of 4 to 12 "
                   "words that says what the deck shows or its angle")
    elif not written(sub):
        out.append(f"the subtitle (« {str(sub)[:50]} ») is only a date or a word: write one phrase of 4 to 12 words "
                   "that says what the deck shows or its angle (the builder adds the date itself)")
    seen: dict[str, int] = {}
    for i, s in enumerate(slides, 1):
        title = str(s.get("title") or "")
        raw = [b for b in (s.get("bullets") or [])]
        good = _bullets(s)
        if holder(title):
            out.append(f"slide {i} has no real title")
        if not good:
            out.append(f"slide {i} (« {title[:50]} ») has only a title" + (
                " (its bullets are placeholders)" if raw else "") + ": write its 3 to 5 bullets")
        elif len(raw) != len(good):
            out.append(f"slide {i} (« {title[:50]} ») holds a placeholder bullet (« … », « à compléter »): replace "
                       "it with real content or remove it")
        elif len(good) < 2 or _words(good) < THIN_WORDS:
            out.append(f"slide {i} (« {title[:50]} ») is thin ({len(good)} bullet{'s' if len(good) > 1 else ''}, "
                       f"{_words(good)} words): 3 to 5 bullets, each a concrete fact (a date, a figure, a name)")
        key = " ".join(re.findall(r"\w+", title.lower(), flags=re.UNICODE))
        if key and key in seen:
            out.append(f"slides {seen[key]} and {i} have the same title (« {title[:50]} »): merge them or name "
                       "what each one adds")
        elif key:
            seen[key] = i
    if not total and len(slides) < MIN_CONTENT:
        out.append(f"the deck holds {len(slides)} content slide{'s' if len(slides) != 1 else ''}: a presentation is "
                   f"a title slide (made from `title`), {MIN_CONTENT} to {MAX_CONTENT} content slides and a closing "
                   "slide with the key takeaways. If the person asked for a number of slides, give it as `total`; "
                   "otherwise plan the outline, gather what is missing with your tools (several sources, not one "
                   "card) and give the full deck. If your tools gave no more, keep to the facts you hold and give "
                   "each one its slide (what it is, where, who and why, when, the key figures, what it is today, "
                   "the takeaways), 2 to 4 bullets each: never an invented figure, and never another kind of file "
                   "(the person asked for slides)")
    return out


def clean(args: dict) -> tuple[dict, list[str]]:
    """The deck without what must never ship: a placeholder subtitle or bullet, a slide left with only a title.
    Returns (arguments, what was removed, for the tool's result)."""
    out, removed = dict(args), []
    if out.get("subtitle") is not None and holder(out.get("subtitle")):
        out.pop("subtitle")
        removed.append("the placeholder subtitle")
    slides = []
    for i, s in enumerate(args.get("slides") or [], 1):
        if not isinstance(s, dict):
            slides.append(s)
            continue
        good = _bullets(s)
        if not good:
            removed.append(f"slide {i} (« {str(s.get('title') or '')[:50]} », only a title)")
            continue
        slides.append({**s, "bullets": good} if len(good) != len(s.get("bullets") or []) else s)
    if slides:
        out["slides"] = slides
    return out, removed


def review(args: dict, ctx, total: int | None = None) -> tuple[dict, str]:
    """(arguments to build, a note for the tool's result). Raises ToolError with the defects while fix rounds are
    left in this turn (``ctx.deck_rounds``)."""
    from birds.harness.guard import ToolError

    found = defects(args, total)
    if not found:
        return args, ""
    done = int(getattr(ctx, "deck_rounds", 0) or 0)
    # Production, 11/12/2026 (« Fais une présentation sur la tour Eiffel »): the model sent the SAME 5-slide deck
    # three times; the third identical call was stopped by the loop's repetition guard and the person got no deck
    # at all. A deck that comes back unchanged is the best the model has: it is built now, its weak points said.
    import hashlib
    import json

    key = hashlib.sha256(json.dumps(args, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()
    same = key == getattr(ctx, "deck_last", None)
    ctx.deck_last = key
    if done < ROUNDS and not same:
        ctx.deck_rounds = done + 1
        last = (" This is the last fix round: your next make_slides call is built as it is, and what is still "
                "weak is told to the person.") if done + 1 >= ROUNDS else ""
        raise ToolError("the deck is not ready, nothing was built. Fix these and call make_slides again with the "
                        "whole deck:\n- " + "\n- ".join(found[:12]) + last)
    fixed, removed = clean(args)
    left = defects(fixed, total)
    note = ""
    if removed:
        note += " Removed before building: " + "; ".join(removed[:8]) + "."
    if left:
        note += " Still weak, say so plainly to the person: " + "; ".join(left[:6]) + "."
    return fixed, note


def pending(ctx) -> bool:
    """A deck was sent back for a fix in this turn and none was built since: the turn still owes its slides."""
    return bool(getattr(ctx, "deck_rounds", 0)) and not getattr(ctx, "deck_built", False)


def no_other_file(ctx, tool: str) -> None:
    """Live 11/12/2026 (« Fais une présentation sur la tour Eiffel », one card of facts): the 4-slide deck was sent
    back, and the model called make_document with the same content, then said the presentation was made. The call
    goes back once: the person asked for slides."""
    from birds.harness.guard import ToolError

    if pending(ctx) and not getattr(ctx, "deck_swap_told", False):
        ctx.deck_swap_told = True
        raise ToolError(f"{tool} was not run: the person asked for a presentation and its deck was sent back for a "
                        "fix, not refused for good. Call make_slides again with the whole deck (one idea per "
                        "slide, from the facts you hold); a document is not what was asked.")
