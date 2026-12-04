"""Professional emails for the corporate v2 mix: reply, follow-up (relance), polite refusal, negotiation, announcement.

Each scenario returns the facts the user gives and the paragraphs of the email built from them. ``build`` turns it
into a conversation: the email written in the answer (subject line first), or a ``draft_email`` call when the user
gives the address (the harness's own tool result, then one sentence); sometimes a second turn asks for a shorter or
firmer version and the whole email is shown again (continuity of a deliverable).
"""

from __future__ import annotations

import datetime

from birds.synth.corporate_v2_base import (
    Ctx,
    Ex,
    Person,
    call,
    de,
    draft_result,
    eur,
    style_prompt,
    system_msg,
    tools_for,
)

# ---------------------------------------------------------------- shared pieces

CLOSE = {
    "formal": (["Je reste à votre disposition pour tout complément.", "Je vous remercie par avance de votre retour.",
                "Je reste joignable si vous souhaitez en parler de vive voix."],
               ["I remain at your disposal should you need anything further.", "Thank you in advance for your reply.",
                "I am happy to discuss this by phone if that is easier."]),
    "firm": (["Je vous remercie de faire le nécessaire dans ce délai.", "Je compte sur votre retour rapide."],
             ["Thank you for taking care of this within that time.", "I look forward to your prompt reply."]),
    "friendly": (["Merci d'avance !", "N'hésite pas si tu as besoin d'autre chose.",
                  "Merci encore pour ton aide."],
                 ["Thanks in advance!", "Let me know if you need anything else.",
                  "Thanks again for your help."]),
}  # fmt: skip
SIGN_OFF = {
    "formal": (["Bien cordialement,", "Cordialement,", "Bien à vous,"], ["Kind regards,", "Best regards,", "Yours sincerely,"]),
    "firm": (["Cordialement,", "Bien cordialement,"], ["Regards,", "Kind regards,"]),
    "friendly": (["Belle journée,", "À bientôt,", "Bonne journée,"], ["Best,", "Cheers,", "All the best,"]),
}  # fmt: skip


def greeting(c: Ctx, to, formal: bool) -> str:
    if c.fr:
        return f"Bonjour {to.civil('fr')}," if formal else f"Bonjour {to.first},"
    # no random draw here: a French and an English rendering of one scenario stay draw for draw (translation pairs)
    return f"Dear {to.civil('en')}," if formal else (f"Hello {to.first}," if len(to.first) % 2 else f"Hi {to.first},")


def signature(c: Ctx, named: bool) -> str:
    if not named:
        return "[Votre nom]" if c.fr else "[Your name]"
    # the name and the title the user gave (« Signe Claire Diallo, responsable RH »), nothing more
    return f"{c.me.name}\n{c.role[0].upper() + c.role[1:]}"


def body(c: Ctx, sc: dict, paras: list[str], named: bool, short: bool = False) -> str:
    reg = "friendly" if sc["tone"] == "friendly" else "firm" if sc["tone"] == "firm" else "formal"
    i = 0 if c.fr else 1
    # a scenario whose last paragraph already closes sets close="" (no « je reste disponible » twice); a shorter
    # version drops the closing sentence
    close = sc["close"] if "close" in sc else c.rng.choice(CLOSE[reg][i])
    if short:
        close = ""
    parts = [greeting(c, sc["to"], sc["formal"]), *paras]
    if close:
        parts.append(close)
    parts.append(f"{c.rng.choice(SIGN_OFF[reg][i])}\n{signature(c, named)}")
    return "\n\n".join(parts)


def tu_vous(c: Ctx, formal: bool, vous: str, tu: str) -> str:
    """The email's own register (to its recipient), not the user's."""
    return vous if formal else tu


# ---------------------------------------------------------------- scenarios


def sc_invoice(c: Ctx) -> dict:
    rng = c.rng
    client, to = c.org2(rng.choice(["pme", "eti", "collectivite"])), c.person()
    ref = f"FA-{rng.choice([2026, 2026, 2025])}-{rng.randint(100, 2999):04d}"
    amount = eur(rng.randrange(480, 48000, 10), c.lang, 0)
    level = rng.choice([1, 1, 2, 2, 3])
    days = rng.choice({1: [8, 10, 12, 15, 21], 2: [25, 30, 38, 45], 3: [50, 60, 75, 90]}[level])
    d_due = c.someday(0, 200)
    d_now = d_due + datetime.timedelta(days=days)  # today, in the scenario: the due date plus the days overdue
    due, pay_by = c.day(d_due), c.day(c.after(d_now, 7, 15))
    lvl = {1: c.t("une première relance courtoise", "a first, courteous reminder"),
           2: c.t("une deuxième relance, plus ferme", "a second, firmer reminder"),
           3: c.t("une dernière relance avant recouvrement", "a final reminder before collection")}[level]  # fmt: skip
    ask = c.t(
        f"Rédige {lvl} pour la facture {ref} de {amount} adressée à {client['name']}, échue le {due} "
        f"({days} jours de retard). Interlocuteur : {to.civil('fr')}." + (f" Paiement attendu avant le {pay_by}." if level > 1 else ""),
        f"Write {lvl} for invoice {ref} ({amount}) sent to {client['name']}, due on {due} ({days} days overdue). "
        f"Contact: {to.civil('en')}." + (f" Payment expected by {pay_by}." if level > 1 else ""),
    )  # fmt: skip
    if level == 1:
        paras = [c.t(f"Sauf erreur de notre part, la facture {ref} d'un montant de {amount}, arrivée à échéance le {due}, "
                     "n'a pas encore été réglée.",
                     f"Unless I am mistaken, invoice {ref} for {amount}, which fell due on {due}, has not yet been paid."),
                 c.t("Il s'agit peut-être d'un simple oubli : pourriez-vous vérifier de votre côté et nous indiquer la date "
                     "de règlement prévue ? Je vous joins une copie de la facture.",
                     "It may simply have been overlooked: could you check on your side and let me know the expected "
                     "payment date? A copy of the invoice is attached."),
                 c.t("Si le paiement a été effectué entre-temps, merci de ne pas tenir compte de ce message.",
                     "If payment has been made in the meantime, please disregard this message.")]  # fmt: skip
        subj, tone = c.t(f"Facture {ref} – rappel d'échéance", f"Invoice {ref} – payment reminder"), "formal"
    elif level == 2:
        paras = [c.t(f"Malgré notre précédent rappel, la facture {ref} de {amount}, échue depuis le {due}, reste impayée à "
                     f"ce jour, soit {days} jours de retard.",
                     f"Despite our previous reminder, invoice {ref} for {amount}, due on {due}, remains unpaid today, "
                     f"{days} days past its due date."),
                 c.t(f"Je vous remercie de procéder au règlement avant le {pay_by}, ou de me faire savoir sans attendre si "
                     "un point bloque de votre côté (bon de commande, litige, coordonnées bancaires).",
                     f"Please arrange payment by {pay_by}, or let me know straight away if something is holding it up on "
                     "your side (purchase order, dispute, bank details).")]  # fmt: skip
        subj, tone = c.t(f"Deuxième relance – facture {ref}", f"Second reminder – invoice {ref}"), "firm"
    else:
        paras = [c.t(f"Nos relances concernant la facture {ref} de {amount}, échue le {due}, sont restées sans réponse.",
                     f"Our reminders about invoice {ref} for {amount}, due on {due}, have gone unanswered."),
                 c.t(f"Sans règlement de votre part avant le {pay_by}, nous serons contraints de confier ce dossier à notre "
                     "service de recouvrement, ce que nous souhaitons éviter compte tenu de nos bonnes relations.",
                     f"Without payment by {pay_by}, we will have to pass this file to our collection department, which we "
                     "would rather avoid given our good relationship."),
                 c.t("Si un échéancier peut vous aider, je suis prêt à l'étudier : il suffit de me le proposer d'ici là.",
                     "If a payment plan would help, I am willing to consider one: just send me a proposal before then.")]  # fmt: skip
        if c.fr and c.me.female:
            paras[-1] = paras[-1].replace("je suis prêt", "je suis prête")
        subj, tone = c.t(f"Dernière relance avant recouvrement – facture {ref}",
                         f"Final reminder before collection – invoice {ref}"), "firm"
    think = c.t(f"Relance de niveau {level} : rappeler la référence, le montant et l'échéance, rester factuel"
                f"{', fixer une date' if level > 1 else ', laisser la porte ouverte à un oubli'}. Pas de menace juridique "
                "que l'utilisateur n'a pas demandée.",
                f"Reminder level {level}: restate the reference, amount and due date, stay factual"
                f"{', set a date' if level > 1 else ', allow for an oversight'}. No legal threat the user did not ask for.")  # fmt: skip
    return {"kind": "relance", "ask": ask, "to": to, "org": client, "formal": True, "subject": subj, "paras": paras,
            "short": paras[:2], "tone": tone, "think": think}  # fmt: skip


def sc_quote_chase(c: Ctx) -> dict:
    rng = c.rng
    client, to = c.org2(), c.person()
    ref = f"DV-2026-{rng.randint(10, 899):03d}"
    d_sent = c.someday(0, 250)
    amount = eur(rng.randrange(900, 65000, 50), c.lang)
    sent, valid = c.day(d_sent), c.day(c.after(d_sent, 30, 90))
    # (in the email: « votre », in the user's request: « leur »)
    whats = rng.choice([("la refonte de votre site internet", "the redesign of your website", "leur site internet",
                         "their website"),
                        ("la maintenance annuelle de votre parc informatique", "the annual maintenance of your IT equipment",
                         "leur parc informatique", "their IT equipment"),
                        ("l'aménagement de vos nouveaux bureaux", "the fit-out of your new offices", "leurs nouveaux bureaux",
                         "their new offices"),
                        ("la formation de vos équipes à la sécurité", "safety training for your teams",
                         "la formation de leurs équipes à la sécurité", "safety training for their teams"),
                        ("le remplacement de votre système de chauffage", "the replacement of your heating system",
                         "leur système de chauffage", "their heating system"),
                        ("la fourniture de mobilier pour votre accueil", "furniture for your reception area",
                         "le mobilier de leur accueil", "furniture for their reception area")])  # fmt: skip
    what, about = whats[0 if c.fr else 1], whats[2 if c.fr else 3]
    ask = c.t(f"Relance {to.civil('fr')} ({client['name']}) sur le devis {ref} de {amount} pour {about}, envoyé le {sent} "
              f"et valable jusqu'au {valid}. Pas de réponse depuis.",
              f"Follow up with {to.civil('en')} ({client['name']}) on quote {ref} for {amount} covering {about}, sent on "
              f"{sent} and valid until {valid}. No answer since.")  # fmt: skip
    paras = [c.t(f"Je reviens vers vous au sujet de notre devis {ref} pour {what}, que je vous ai transmis le {sent}.",
                 f"I am following up on our quote {ref} for {what}, which I sent you on {sent}."),
             c.t(f"Avez-vous pu en prendre connaissance ? Je serais heureux d'en ajuster le contenu si certains points ne "
                 f"correspondent pas tout à fait à vos attentes. Pour rappel, cette proposition de {amount} reste valable "
                 f"jusqu'au {valid}.",
                 f"Have you had a chance to look at it? I would be glad to adjust it if some points do not quite match "
                 f"what you need. As a reminder, this {amount} proposal remains valid until {valid}."),
             c.t("Un échange de quinze minutes cette semaine vous conviendrait-il pour en parler ?",
                 "Would a short call this week suit you to go through it?")]  # fmt: skip
    if c.fr and c.me.female:
        paras[1] = paras[1].replace("Je serais heureux", "Je serais heureuse")
    think = c.t("Relance commerciale : rappeler le devis, sa validité, proposer d'ajuster et un appel court, sans insister.",
                "Sales follow-up: recall the quote and its validity, offer to adjust it and a short call, without pushing.")
    return {"kind": "relance", "ask": ask, "to": to, "org": client, "formal": True,
            "subject": c.t(f"Votre devis {ref}", f"Your quote {ref}"), "paras": paras, "short": [paras[0], paras[2]],
            "tone": "formal", "think": think, "close": ""}  # fmt: skip


def sc_missing_doc(c: Ctx) -> dict:
    rng = c.rng
    sup, to = c.org2(), c.person()
    doc = rng.choice([("l'attestation d'assurance responsabilité civile à jour", "an up-to-date liability insurance certificate"),
                      ("le bon de commande signé", "the signed purchase order"),
                      ("vos coordonnées bancaires (RIB)", "your bank details"),
                      ("la fiche de données de sécurité du produit", "the product safety data sheet"),
                      ("le planning d'intervention validé", "the approved work schedule"),
                      ("la liste des participants", "the list of participants")])  # fmt: skip
    why = rng.choice([("finaliser votre référencement fournisseur", "complete your supplier registration"),
                      ("lancer la commande", "release the order"),
                      ("préparer le dossier de clôture", "prepare the closing file"),
                      ("caler l'intervention avec nos équipes", "schedule the work with our teams")])  # fmt: skip
    by = c.date(weekday=True)
    friendly = rng.random() < 0.35
    d, w = doc[0 if c.fr else 1], why[0 if c.fr else 1]
    ask = c.t(f"Mail à {to.name} ({sup['name']}) pour lui redemander {d} : on en a besoin avant {by} pour {w}."
              + (" On se tutoie." if friendly else ""),
              f"Email to {to.name} ({sup['name']}) asking again for {d}; we need it before {by} to {w}."
              + (" We're on first-name terms." if friendly else ""))  # fmt: skip
    if friendly:
        paras = [c.t(f"Petit rappel : il me manque encore {d} pour {w}.", f"Quick reminder: I still need {d} to {w}."),
                 c.t(f"Peux-tu me transmettre ce document avant {by} ? Sans cette pièce, je ne peux pas avancer de mon côté.",
                     f"Could you send it before {by}? Without it, I can't move forward on my side.")]
    else:
        paras = [c.t(f"Afin de {w}, il nous manque encore {d}.", f"In order to {w}, we still need {d}."),
                 c.t(f"Pourriez-vous nous transmettre ce document avant {by} ? Sans cette pièce, nous ne pourrons pas poursuivre.",
                     f"Could you send it to us before {by}? Without this document, we will not be able to proceed.")]
    think = c.t("Demande courte : le document, la date limite, la raison. Ton aligné sur la relation.",
                "Short request: the document, the deadline, the reason. Tone matched to the relationship.")
    return {"kind": "relance", "ask": ask, "to": to, "org": sup, "formal": not friendly,
            "subject": c.t(f"Document manquant – {d}", f"Missing document – {d}"), "paras": paras, "short": paras,
            "tone": "friendly" if friendly else "neutral", "think": think}  # fmt: skip


def sc_refuse_discount(c: Ctx) -> dict:
    rng = c.rng
    client, to = c.org2(rng.choice(["pme", "eti"])), c.person()
    asked, maxi = rng.choice([10, 12, 15, 20]), rng.choice([3, 4, 5])
    order = eur(rng.randrange(6000, 120000, 500), c.lang)
    alt = rng.choice([("la livraison offerte", "free delivery"), ("un paiement à 45 jours", "45-day payment terms"),
                      ("une journée de formation incluse", "one training day included"),
                      ("une extension de garantie d'un an", "a one-year warranty extension")])[0 if c.fr else 1]  # fmt: skip
    ask = c.t(f"{client['name']} demande {asked} % de remise sur une commande de {order}. Je ne peux pas aller au-delà de "
              f"{maxi} %, mais je peux proposer {alt}. Réponds à {to.civil('fr')} poliment, sans fermer la porte.",
              f"{client['name']} is asking for a {asked}% discount on a {order} order. I can't go beyond {maxi}%, but I can "
              f"offer {alt}. Reply to {to.civil('en')} politely, without closing the door.")  # fmt: skip
    paras = [c.t(f"Merci pour votre retour et pour votre intérêt pour notre offre de {order}.",
                 f"Thank you for coming back to us and for your interest in our {order} offer."),
             c.t(f"Une remise de {asked} % n'est malheureusement pas envisageable : nos prix sont déjà calculés au plus juste. "
                 f"Je peux en revanche vous accorder {maxi} % et y ajouter {alt}.",
                 f"Unfortunately a {asked}% discount is not possible for us: our prices are already tightly calculated. I "
                 f"can, however, offer {maxi}% and add {alt}."),
             c.t("J'espère que cette proposition vous permettra d'avancer ; je reste disponible pour en discuter.",
                 "I hope this proposal helps you move forward, and I am happy to discuss it.")]  # fmt: skip
    think = c.t(f"Refuser {asked} % sans braquer : remercier, dire non clairement, proposer {maxi} % plus {alt}, laisser une "
                "ouverture.",
                f"Decline {asked}% without putting them off: thank them, say no clearly, offer {maxi}% plus {alt}, keep the "
                "door open.")  # fmt: skip
    return {"kind": "refus", "ask": ask, "to": to, "org": client, "formal": True,
            "subject": c.t("Votre demande de remise", "Your discount request"), "paras": paras,
            "short": paras[1:], "tone": "formal", "think": think, "close": ""}  # fmt: skip


def sc_refuse_candidate(c: Ctx) -> dict:
    rng = c.rng
    to = c.person()
    job = rng.choice([("chargé de clientèle", "account manager"), ("comptable fournisseurs", "accounts payable clerk"),
                      ("technicien de maintenance", "maintenance technician"), ("chef de projet digital", "digital project manager"),
                      ("assistant RH", "HR assistant"), ("acheteur", "buyer")])[0 if c.fr else 1]  # fmt: skip
    met = c.day(c.someday(0, 300))
    keep = rng.random() < 0.5
    ask = c.t(f"Réponse négative à {to.name}, {'reçue' if to.female else 'reçu'} en entretien le {met} pour le poste {de(job)}. On a retenu un profil plus "
              "expérimenté sur notre secteur. Reste chaleureux." + (" Propose de garder son CV si d'accord." if keep else ""),
              f"Negative answer to {to.name}, interviewed on {met} for the {job} role. We chose a candidate with more "
              "experience in our sector. Keep it warm." + (" Offer to keep their CV on file if they agree." if keep else ""))  # fmt: skip
    paras = [c.t(f"Je vous remercie pour le temps que vous nous avez consacré lors de notre entretien du {met} pour le poste "
                 f"{de(job)}.",
                 f"Thank you for the time you gave us at our interview on {met} for the {job} role."),
             c.t("Après réflexion, nous avons retenu une candidature dont l'expérience correspond plus directement à notre "
                 "secteur. Cette décision ne remet pas en cause la qualité de votre parcours, que nous avons apprécié.",
                 "After careful consideration, we have chosen a candidate whose experience matches our sector more "
                 "directly. This decision is no reflection on the quality of your background, which we appreciated.")]  # fmt: skip
    if keep:
        paras.append(c.t("Avec votre accord, nous aimerions conserver votre candidature pour de prochaines opportunités ; "
                         "il vous suffit de nous le confirmer en réponse à ce message.",
                         "With your consent, we would like to keep your application on file for future openings; just "
                         "confirm by replying to this message."))  # fmt: skip
    paras.append(c.t("Je vous souhaite pleine réussite dans vos recherches.", "I wish you every success in your search."))
    think = c.t("Refus de candidature : remercier, motif général et respectueux, pas de détail blessant, souhait sincère.",
                "Rejection: thank them, a general and respectful reason, nothing hurtful, a sincere good wish.")
    return {"kind": "refus", "ask": ask, "to": to, "org": c.org2("pme"), "formal": True,
            "subject": c.t(f"Votre candidature au poste {de(job)}", f"Your application for the {job} role"),
            "paras": paras, "short": [paras[1], paras[-1]], "tone": "formal", "think": think, "close": ""}  # fmt: skip


def sc_refuse_request(c: Ctx) -> dict:
    rng = c.rng
    org, to = c.org2(rng.choice(["association", "pme", "collectivite"])), c.person()
    req = rng.choice([("un partenariat de sponsoring pour leur événement", "a sponsorship partnership for their event",
                       "votre proposition de partenariat", "your partnership proposal"),
                      ("un stand sur leur salon professionnel", "a stand at their trade fair",
                       "votre invitation à exposer", "your invitation to exhibit"),
                      ("une intervention de notre directeur à leur conférence", "a talk by our director at their conference",
                       "votre invitation à intervenir", "your invitation to speak")])  # fmt: skip
    nxt = rng.choice([2027, 2027, 2028])
    ask = c.t(f"{to.name} {de(org['name'])} nous propose {req[0]}. Le budget de l'année est déjà engagé : refuse poliment, "
              f"propose d'en reparler pour {nxt}.",
              f"{to.name} from {org['name']} is offering us {req[1]}. This year's budget is already committed: decline "
              f"politely and suggest talking again for {nxt}.")  # fmt: skip
    paras = [c.t(f"Je vous remercie pour {req[2]}, qui a retenu toute notre attention.",
                 f"Thank you for {req[3]}, which we considered carefully."),
             c.t("Notre budget de l'année étant déjà entièrement engagé, nous ne sommes malheureusement pas en mesure d'y "
                 "donner suite cette fois-ci.",
                 "As this year's budget is already fully committed, we are unfortunately unable to take it forward this "
                 "time."),
             c.t(f"Le sujet nous intéresse toutefois : je serais ravi d'en reparler pour {nxt}, au moment où nous préparons "
                 "nos engagements.",
                 f"We are interested in the subject, though: I would be glad to discuss it again for {nxt}, when we plan "
                 "our commitments.")]  # fmt: skip
    if c.fr and c.me.female:
        paras[2] = paras[2].replace("je serais ravi", "je serais ravie")
    return {"kind": "refus", "ask": ask, "to": to, "org": org, "formal": True, "subject": c.t("Votre proposition", "Your proposal"),
            "paras": paras, "short": paras[1:], "tone": "formal", "close": "",
            "think": c.t("Refus pour raison budgétaire, sans fermer la porte : remercier, expliquer, proposer une date.",
                         "Budget-based refusal that keeps the door open: thank, explain, suggest a timing.")}  # fmt: skip


def sc_nego_supplier(c: Ctx) -> dict:
    rng = c.rng
    sup, to = c.org2(rng.choice(["pme", "eti"])), c.person()
    hike, target = rng.choice([6, 7, 8, 9, 10, 12]), rng.choice([2, 3, 4])
    volume, years = eur(rng.randrange(40000, 900000, 5000), c.lang), rng.choice([4, 5, 6, 8, 10, 12])
    goods = rng.choice([("les emballages", "packaging"), ("les fournitures de bureau", "office supplies"),
                        ("les pièces détachées", "spare parts"), ("le transport", "transport services"),
                        ("les matières premières", "raw materials"), ("la maintenance", "maintenance")])[0 if c.fr else 1]  # fmt: skip
    date_ = c.date()
    ask = c.t(f"Notre fournisseur {sup['name']} annonce +{hike} % sur {goods} au {date_}. On pèse {volume} d'achats par an chez "
              f"eux depuis {years} ans. Je veux limiter à {target} % ou étaler la hausse. Mail de négociation à "
              f"{to.civil('fr')}, ferme mais cordial.",
              f"Our supplier {sup['name']} announces a {hike}% increase on {goods} from {date_}. We buy {volume} a year from "
              f"them and have done for {years} years. I want to cap it at {target}% or phase it. Negotiation email to "
              f"{to.civil('en')}, firm but friendly.")  # fmt: skip
    paras = [c.t(f"Nous avons bien reçu votre courrier annonçant une hausse de {hike} % sur {goods} à compter du {date_}.",
                 f"We have received your letter announcing a {hike}% increase on {goods} from {date_}."),
             c.t(f"Nous comprenons que vos coûts évoluent. Cette hausse reste toutefois difficile à absorber pour nous : elle "
                 f"s'applique à un volume annuel de {volume}, confié à votre entreprise depuis {years} ans.",
                 f"We understand that your costs are changing. This increase is nonetheless hard for us to absorb: it "
                 f"applies to an annual volume of {volume}, which we have entrusted to you for {years} years."),
             c.t(f"Nous vous proposons donc de limiter la hausse à {target} %, ou à défaut de l'étaler sur plusieurs "
                 "échéances. Pourriez-vous également nous communiquer les éléments qui la justifient ?",
                 f"We therefore propose to cap the increase at {target}%, or failing that to phase it in over several "
                 "steps. Could you also share the figures behind it?"),
             c.t("Je vous propose d'en discuter lors d'un rendez-vous dans les prochains jours.",
                 "I suggest we discuss it at a meeting in the coming days.")]  # fmt: skip
    think = c.t(f"Négociation : reconnaître la contrainte du fournisseur, poser nos leviers (volume {volume}, {years} ans de "
                f"relation), formuler deux options ({target} % ou étalement), demander les justificatifs, proposer un rendez-vous.",
                f"Negotiation: acknowledge the supplier's constraint, state our leverage ({volume} volume, {years} years), "
                f"give two options ({target}% or phasing), ask for the justification, propose a meeting.")  # fmt: skip
    return {"kind": "nego", "ask": ask, "to": to, "org": sup, "formal": True,
            "subject": c.t(f"Hausse tarifaire au {date_}", f"Price increase from {date_}"), "paras": paras,
            "short": [paras[0], paras[2]], "tone": "firm", "think": think, "close": ""}  # fmt: skip


def sc_nego_terms(c: Ctx) -> dict:
    rng = c.rng
    client, to = c.org2(rng.choice(["eti", "collectivite", "pme"])), c.person()
    asked, offer, deposit = rng.choice([75, 90]), rng.choice([45, 60]), rng.choice([20, 30])
    amount = eur(rng.randrange(15000, 400000, 1000), c.lang)
    ask = c.t(f"{client['name']} veut payer à {asked} jours sur une commande de {amount}. Notre maximum, c'est {offer} jours, "
              f"ou {asked} jours avec un acompte de {deposit} % à la commande. Réponds à {to.civil('fr')}.",
              f"{client['name']} wants {asked}-day payment terms on a {amount} order. Our maximum is {offer} days, or "
              f"{asked} days with a {deposit}% deposit on order. Reply to {to.civil('en')}.")  # fmt: skip
    paras = [c.t(f"Merci pour votre commande de {amount} et pour votre message concernant les conditions de paiement.",
                 f"Thank you for your {amount} order and for your message about payment terms."),
             c.t(f"Un délai de {asked} jours n'est pas compatible avec notre trésorerie. Nous pouvons vous proposer deux "
                 f"options :\n- un paiement à {offer} jours ;\n- un paiement à {asked} jours, avec un acompte de {deposit} % à la "
                 "commande.",
                 f"A {asked}-day term does not work with our cash flow. We can offer you two options:\n- payment at {offer} "
                 f"days;\n- payment at {asked} days, with a {deposit}% deposit on order."),
             c.t("Dites-moi celle qui vous convient le mieux et je mettrai à jour le bon de commande en conséquence.",
                 "Let me know which suits you best and I will update the purchase order accordingly.")]  # fmt: skip
    think = c.t(f"Deux options claires ({offer} jours, ou {asked} jours avec {deposit} % d'acompte), une décision simple à "
                "prendre pour le client.",
                f"Two clear options ({offer} days, or {asked} days with a {deposit}% deposit), an easy decision for the client.")
    return {"kind": "nego", "ask": ask, "to": to, "org": client, "formal": True,
            "subject": c.t("Conditions de paiement de votre commande", "Payment terms for your order"), "paras": paras,
            "short": paras[1:], "tone": "formal", "think": think}  # fmt: skip


def sc_raise(c: Ctx) -> dict:
    rng = c.rng
    boss = c.person()
    years = rng.choice([2, 3, 4, 5])
    wins = rng.sample([("j'ai repris le portefeuille de deux collègues partis", "I took over two departed colleagues' accounts"),
                       ("le délai de traitement des dossiers est passé de 12 à 7 jours", "file processing time went from 12 to 7 days"),
                       ("j'ai formé les trois derniers arrivants", "I trained the last three new joiners"),
                       ("j'ai piloté le changement de logiciel de facturation", "I led the switch to the new billing software"),
                       ("mon équipe a dépassé son objectif annuel", "my team beat its annual target")], 2)  # fmt: skip
    w = [x[0 if c.fr else 1] for x in wins]
    ask = c.t(f"Aide-moi à écrire à ma manager, {boss.name}, pour demander un entretien sur ma rémunération. Je suis là depuis "
              f"{years} ans ; arguments : {w[0]} ; {w[1]}. Ton posé, pas revendicatif.",
              f"Help me write to my manager, {boss.name}, to ask for a meeting about my pay. I've been here {years} years; "
              f"arguments: {w[0]}; {w[1]}. Calm tone, not confrontational.")  # fmt: skip
    if not boss.female:
        ask = ask.replace("ma manager", "mon manager").replace("my manager", "my manager")
    paras = [c.t("J'aimerais te proposer un point dans les prochaines semaines pour faire le bilan de mon poste et parler de "
                 "ma rémunération." if c.tu else
                 "J'aimerais vous proposer un point dans les prochaines semaines pour faire le bilan de mon poste et parler "
                 "de ma rémunération.",
                 "I would like to suggest a meeting in the coming weeks to review my role and discuss my pay."),
             c.t(f"Depuis mon arrivée il y a {years} ans, mes responsabilités ont évolué : {w[0]}, et {w[1]}.",
                 f"Since I joined {years} years ago, my responsibilities have grown: {w[0]}, and {w[1]}."),
             c.t("Je souhaite que ma rémunération reflète cette évolution, et je suis ouvert à en discuter selon le calendrier "
                 "qui t'arrange." if c.tu else
                 "Je souhaite que ma rémunération reflète cette évolution, et je suis ouvert à en discuter selon le "
                 "calendrier qui vous arrange.",
                 "I would like my pay to reflect this, and I am open to discussing it whenever suits you.")]  # fmt: skip
    if c.fr and c.me.female:
        paras[2] = paras[2].replace("je suis ouvert", "je suis ouverte")
    return {"kind": "nego", "ask": ask, "to": boss, "org": c.org, "formal": False if c.tu else True,
            "subject": c.t("Demande d'entretien", "Request for a meeting"), "paras": paras, "short": paras,
            "tone": "neutral", "close": "",
            "think": c.t("Demande d'entretien : poser l'objet, deux faits concrets, une ouverture. Pas de montant que "
                         "l'utilisateur n'a pas donné.",
                         "Meeting request: state the purpose, two concrete facts, an opening. No figure the user did not "
                         "give.")}  # fmt: skip


def sc_reply_delay(c: Ctx) -> dict:
    rng = c.rng
    client, to = c.org2(), c.person()
    d_old = c.someday(0, 250)
    ref, old, new = f"CMD-{rng.randint(10000, 99999)}", c.day(d_old), c.day(c.after(d_old, 7, 35))
    cause = rng.choice([("une rupture chez notre fournisseur de composants", "a shortage at our component supplier"),
                        ("un incident sur notre ligne de production", "an incident on our production line"),
                        ("un retard du transporteur", "a carrier delay"),
                        ("une erreur de préparation que nous avons corrigée", "a picking error that we have corrected")])  # fmt: skip
    gesture = rng.random() < 0.5
    incoming = c.t(f"Bonjour,\n\nNous attendions la commande {ref} pour le {old} et n'avons rien reçu. Pouvez-vous nous dire "
                   f"où elle en est ? C'est assez urgent pour nous.\n\n{to.name}\n{client['name']}",
                   f"Hello,\n\nWe were expecting order {ref} on {old} and have received nothing. Can you tell us where it "
                   f"stands? It is fairly urgent for us.\n\n{to.name}\n{client['name']}")  # fmt: skip
    ask = c.t(f"Réponds à ce client : livraison décalée au {new}, cause : {cause[0]}." + (" On offre les frais de port." if gesture else ""),
              f"Reply to this client: delivery moved to {new}, cause: {cause[1]}." + (" We'll waive the shipping costs." if gesture else ""))  # fmt: skip
    paras = [c.t(f"Je vous prie de nous excuser pour le retard de votre commande {ref}, initialement prévue le {old}.",
                 f"Please accept our apologies for the delay to your order {ref}, originally due on {old}."),
             c.t(f"Il est dû à {cause[0]}. Votre commande vous sera livrée le {new}.",
                 f"It is due to {cause[1]}. Your order will be delivered on {new}.")]  # fmt: skip
    if gesture:
        paras.append(c.t("Pour compenser ce désagrément, les frais de port de cette commande vous sont offerts.",
                         "To make up for the inconvenience, shipping costs for this order are on us."))
    paras.append(c.t("Je vous tiens informé dès l'expédition.", "I will keep you posted as soon as it ships."))
    if c.fr and c.me.female:
        paras[-1] = "Je vous tiens informée dès l'expédition."
    return {"kind": "reponse", "ask": ask, "pasted": incoming, "to": to, "org": client, "formal": True,
            "subject": c.t(f"RE : Commande {ref}", f"RE: Order {ref}"), "paras": paras, "short": paras[:2],
            "tone": "formal", "close": "",
            "think": c.t("Réponse à un client mécontent : excuses, cause en une phrase, nouvelle date, geste s'il est "
                         "accordé, suivi.",
                         "Reply to an unhappy client: apology, cause in one sentence, new date, the gesture if granted, "
                         "follow-up.")}  # fmt: skip


def sc_reply_invoice_error(c: Ctx) -> dict:
    rng = c.rng
    client, to = c.org2(), c.person()
    ref = f"FA-2026-{rng.randint(100, 2999):04d}"
    right = rng.randrange(800, 30000, 10)
    wrong = right + rng.choice([120, 250, 400, 600, 1000, 1500])
    w, r, d = eur(wrong, c.lang), eur(right, c.lang), eur(wrong - right, c.lang)
    c.derive(d)
    incoming = c.t(f"Bonjour,\n\nVotre facture {ref} indique {w}, alors que le devis accepté était de {r}. Merci de "
                   f"corriger.\n\n{to.name}",
                   f"Hello,\n\nYour invoice {ref} shows {w}, whereas the accepted quote was {r}. Please correct it.\n\n"
                   f"{to.name}")  # fmt: skip
    ask = c.t("Le client a raison. Réponds-lui : on émet un avoir pour la différence et on renvoie une facture corrigée.",
              "The client is right. Reply: we'll issue a credit note for the difference and send a corrected invoice.")
    paras = [c.t(f"Merci de nous avoir signalé cette erreur : vous avez raison, la facture {ref} aurait dû s'élever à {r}, "
                 "conformément au devis accepté.",
                 f"Thank you for pointing out this error: you are right, invoice {ref} should have been {r}, as per the "
                 "accepted quote."),
             c.t(f"Nous émettons un avoir de {d} correspondant à la différence, et vous adressons une facture corrigée de {r}.",
                 f"We are issuing a credit note for {d}, the difference, and sending you a corrected invoice for {r}."),
             c.t("Veuillez nous excuser pour ce désagrément.", "We apologise for the inconvenience.")]  # fmt: skip
    return {"kind": "reponse", "ask": ask, "pasted": incoming, "to": to, "org": client, "formal": True,
            "subject": c.t(f"RE : Facture {ref}", f"RE: Invoice {ref}"), "paras": paras, "short": paras[:2],
            "tone": "formal",
            "think": c.t(f"Écart : {w} − {r} = {d}. Reconnaître l'erreur, annoncer l'avoir et la facture corrigée.",
                         f"Gap: {w} − {r} = {d}. Admit the error, announce the credit note and the corrected invoice.")}  # fmt: skip


def sc_announce(c: Ctx) -> dict:
    """An internal announcement: a newcomer, an office closure, a new procedure (to a team, first-name terms)."""
    rng = c.rng
    lead = c.person()
    kind = rng.choice(["arrival", "closure", "procedure"])
    d_day = c.someday(0, 300)
    day, back = c.day(d_day, weekday=True), c.day(c.after(d_day, 1, 6), weekday=True)
    if kind == "arrival":
        new = c.person()
        jobs = rng.choice([("responsable comptable", "responsable comptable", "accounting manager"),
                           ("chargé de recrutement", "chargée de recrutement", "recruiter"),
                           ("technicien support", "technicienne support", "support technician"),
                           ("commercial grands comptes", "commerciale grands comptes", "key account manager"),
                           ("acheteur", "acheteuse", "buyer")])  # fmt: skip
        job = jobs[1 if new.female else 0] if c.fr else jobs[2]
        ask = c.t(f"Mail à l'équipe pour annoncer l'arrivée {de(new.name)}, {job}, le {day}. Elle sera rattachée à "
                  f"{lead.name}. Ton chaleureux." if new.female else
                  f"Mail à l'équipe pour annoncer l'arrivée {de(new.name)}, {job}, le {day}. Il sera rattaché à "
                  f"{lead.name}. Ton chaleureux.",
                  f"Email to the team announcing that {new.name} joins us as {job} on {day}, reporting to {lead.name}. "
                  "Warm tone.")  # fmt: skip
        paras = [c.t(f"J'ai le plaisir de vous annoncer l'arrivée {de(new.name)} au poste {de(job)}, à partir du {day}.",
                     f"I am pleased to announce that {new.name} joins us as {job} from {day}."),
                 c.t(f"{new.first} sera rattachée à {lead.name}." if new.female else
                     f"{new.first} sera rattaché à {lead.name}.",
                     f"{new.first} will report to {lead.name}."),
                 c.t("Merci de lui réserver le meilleur accueil !", "Please give them a warm welcome!")]  # fmt: skip
        if not c.fr:
            paras[2] = f"Please give {new.first} a warm welcome!"
        subj = c.t(f"Bienvenue à {new.name}", f"Welcome {new.name}")
        think = c.t("Annonce d'arrivée : qui, quel poste, quand, à qui rattaché, une phrase d'accueil.",
                    "Arrival announcement: who, which role, when, reporting line, a welcoming line.")
    elif kind == "closure":
        ask = c.t(f"Préviens l'équipe que les bureaux seront fermés le {day} et que tout rouvre le {back}. Les urgences "
                  f"passent par {lead.name}.",
                  f"Tell the team the offices will be closed on {day} and everything reopens on {back}. Emergencies go "
                  f"through {lead.name}.")  # fmt: skip
        paras = [c.t(f"Pour information, nos bureaux seront fermés le {day}. Ils rouvriront le {back}.",
                     f"Please note that our offices will be closed on {day} and will reopen on {back}."),
                 c.t(f"Pendant la fermeture, les urgences sont à adresser à {lead.name}.",
                     f"During the closure, please send any emergencies to {lead.name}."),
                 c.t("Pensez à prévenir vos interlocuteurs extérieurs si besoin.",
                     "Remember to let your external contacts know if needed.")]  # fmt: skip
        subj = c.t(f"Fermeture des bureaux le {day}", f"Office closure on {day}")
        think = c.t("Information pratique : la date, la réouverture, le contact d'urgence, une action à faire.",
                    "Practical notice: the date, reopening, the emergency contact, one action to take.")
    else:
        what = rng.choice([("les notes de frais passent par le nouvel outil en ligne", "expense claims go through the new "
                            "online tool"),
                           ("les demandes de congés se font désormais dans le logiciel RH", "leave requests are now "
                            "made in the HR software"),
                           ("les bons de commande au-delà de 1 500 € doivent être validés par la direction",
                            "purchase orders over €1,500 must be approved by management")])  # fmt: skip
        w = what[0 if c.fr else 1]
        ask = c.t(f"Annonce à l'équipe : à partir du {day}, {w}. Les questions vont à {lead.name}.",
                  f"Announcement to the team: from {day}, {w}. Questions go to {lead.name}.")
        paras = [c.t(f"À partir du {day}, {w}.", f"From {day}, {w}."),
                 c.t(f"Pour toute question sur ce changement, {lead.name} est votre interlocuteur."
                     if not lead.female else
                     f"Pour toute question sur ce changement, {lead.name} est votre interlocutrice.",
                     f"For any question about this change, please contact {lead.name}."),
                 c.t("Merci à tous pour votre attention.", "Thank you all.")]  # fmt: skip
        subj = c.t("Nouvelle procédure", "New procedure")
        think = c.t("Annonce de procédure : la date, la règle, le contact.",
                    "Procedure announcement: the date, the rule, the contact.")
    team = Person(c.t("à tous", "all"), "", False)
    return {"kind": "annonce", "ask": ask, "to": team, "org": c.org, "formal": False, "team": True, "subject": subj,
            "paras": paras, "short": paras[:2], "tone": "friendly", "close": "", "think": think}  # fmt: skip


SCENARIOS = ((sc_invoice, 3), (sc_quote_chase, 2), (sc_missing_doc, 2), (sc_refuse_discount, 2), (sc_refuse_candidate, 1),
             (sc_refuse_request, 1), (sc_nego_supplier, 2), (sc_nego_terms, 1), (sc_raise, 1), (sc_reply_delay, 2),
             (sc_reply_invoice_error, 1), (sc_announce, 2))  # fmt: skip


# selling (quotes, discounts, payment terms, invoices): a company's business, not a council's or a charity's
SALES = {"sc_invoice", "sc_quote_chase", "sc_refuse_discount", "sc_nego_terms", "sc_reply_delay", "sc_reply_invoice_error"}


def scenario(c: Ctx) -> dict:
    pool = [(f, w) for f, w in SCENARIOS if c.org["kind"] in ("pme", "eti") or f.__name__ not in SALES]
    fns, ws = zip(*pool, strict=True)
    return c.rng.choices(fns, weights=ws)[0](c)


def email_text(c: Ctx, sc: dict, paras: list[str], named: bool, short: bool = False) -> str:
    if sc.get("team"):
        hello = c.t("Bonjour à tous,", "Hi all,")
        sign = f"{c.rng.choice(SIGN_OFF['friendly'][0 if c.fr else 1])}\n{signature(c, named)}"
        return "\n\n".join([hello, *paras, sign])
    return body(c, sc, paras, named, short)


TONE = {"formal": "formal", "firm": "firm", "friendly": "friendly", "neutral": "neutral"}
INTRO = {"fr": ["Voici une proposition :", "Voici le mail :", "Proposition de mail :", ""],
         "en": ["Here is a draft:", "Here's the email:", "Suggested email:", ""]}
SHORTER = {"fr": ["Plus court ?", "Tu peux le raccourcir ?", "Version plus courte stp", "Pouvez-vous le raccourcir ?"],
           "en": ["Shorter?", "Can you make it shorter?", "Make it more concise please"]}  # fmt: skip
SHORT_INTRO = {"fr": ["Version plus courte :", "Voici une version resserrée :"],
               "en": ["Shorter version:", "Here's a tighter version:"]}  # fmt: skip


# A change to the draft shown said without the word « mail » (owner's report 04/12/2026: « fais-lui une blague » got the
# stock « Le brouillon est prêt à relire » and no draft, twice): the next version through draft_email, the whole text
# with the change, and one sentence saying what changed. Live, the harness adds the note below when its router reads
# a change to the draft (birds/harness/agent.py DRAFT_EDIT_NOTE): half the examples carry it, half do not.
JOKES = {
    "fr": ["Et pour finir sur une note légère : pourquoi les plongeurs plongent-ils en arrière ? Parce que sinon, ils "
           "tombent dans le bateau !",
           "Petite blague pour la route : quel est le comble pour un électricien ? De ne pas être au courant !",
           "Et une blague, pour la bonne humeur : que dit une imprimante dans l'eau ? « J'ai papier ! »"],
    "en": ["And to end on a light note: why don't skeletons ever fight each other? They don't have the guts.",
           "A little joke for the road: what do you call a fake noodle? An impasta!",
           "And one for good cheer: why did the scarecrow win an award? He was outstanding in his field."],
}  # fmt: skip
ADDS = {
    "fr": [("il faudra apporter des pains au chocolat", "Il faudra apporter des pains au chocolat."),
           ("la réunion aura lieu en salle B", "La réunion aura lieu en salle B."),
           ("le café sera offert", "Le café sera offert."),
           ("il faudra venir avec son ordinateur", "Il faudra venir avec son ordinateur.")],
    "en": [("they should bring croissants", "Please bring croissants."),
           ("the meeting will be in room B", "The meeting will be in room B."),
           ("coffee is on us", "Coffee is on us."),
           ("they should bring their laptop", "Please bring your laptop.")],
}  # fmt: skip
EDIT_ASKS = {
    "joke": {"fr": ["Fais-lui une blague", "fais lui une blague", "Ajoute une petite blague", "ajoute une blague à la fin"],
             "en": ["Add a joke", "add a little joke for them", "Put a joke in it"]},
    "add": {"fr": ["Dis-lui aussi que {x}", "dis lui aussi qu'{x}", "Ajoute que {x}", "Précise que {x}"],
            "en": ["Tell them {x}", "Also say that {x}", "Add that {x}"]},
}  # fmt: skip
EDIT_DONE = {
    "joke": ("J'ai ajouté une petite blague avant la signature.", "I've added a short joke before the sign-off."),
    "joke2": ("J'ai ajouté une deuxième blague avant la signature.", "I've added a second joke before the sign-off."),
    "add": ("J'ai ajouté la phrase « {s} » avant la signature.", "I've added « {s} » before the sign-off."),
}
EDIT_THINK = {
    "joke": ("La demande modifie le brouillon affiché : je le réécris en entier avec une blague courte et bienveillante "
             "avant la formule de politesse.",
             "The request changes the draft shown: I rewrite it whole with a short, kind joke before the sign-off."),
    "add": ("La demande modifie le brouillon affiché : je reprends tout le texte et j'ajoute cette phrase avant la "
            "formule de politesse.",
            "The request changes the draft shown: I take the whole text and add that sentence before the sign-off."),
}
OWN_JOKE = {"fr": ["Raconte-moi une blague", "raconte moi une blague", "Tu connais une blague ?"],
            "en": ["Tell me a joke", "Do you know a joke?"]}  # fmt: skip


def with_paragraph(text: str, para: str) -> str:
    """The email with one more paragraph before its sign-off (the last paragraph: closing words and signature)."""
    parts = text.split("\n\n")
    return "\n\n".join([*parts[:-1], para, parts[-1]]) if len(parts) > 1 else text + "\n\n" + para


def edit_turns(c: Ctx, sc: dict, args: dict, addr: str, think: bool) -> list[dict]:
    """One or two later turns that change the draft shown, words said to its recipient, never the word « mail »:
    each is the draft's next version (version 2, 3) with the whole text; or, one time in five, a joke asked for the
    user (« Raconte-moi une blague »), answered inline with no call."""
    from birds.harness.agent import DRAFT_EDIT_NOTE

    rng, lg = c.rng, c.lang
    if rng.random() < 0.2:  # not for the mail: answered as itself, the draft untouched
        joke = rng.choice(JOKES[lg]).split(":", 1)[1].strip()
        joke = joke[:1].upper() + joke[1:]
        a = {"role": "assistant", "content": joke}
        if think:
            a["reasoning_content"] = c.t("Une blague pour la personne elle-même, pas pour le brouillon : je réponds "
                                         "directement, sans toucher au mail.", "A joke for the user, not for the draft: "
                                         "I answer directly and leave the email as it is.")  # fmt: skip
        return [{"role": "user", "content": rng.choice(OWN_JOKE[lg])}, a]
    kind = rng.choice(["joke", "add"])
    body, out = args["body"], []
    jokes = rng.sample(JOKES[lg], 2)
    turns = [kind] + (["joke2"] if kind == "joke" and rng.random() < 0.35 else [])
    for version, k in enumerate(turns, 2):
        if k == "add":
            x, s = rng.choice(ADDS[lg])
            tpl = rng.choice(EDIT_ASKS["add"][lg])
            if "qu'{x}" in tpl and not x.startswith(("il ", "elle ", "on ")):
                tpl = tpl.replace("qu'{x}", "que {x}")
            ask = tpl.format(x=x)
            body = with_paragraph(body, s)
            done = EDIT_DONE["add"][0 if c.fr else 1].format(s=s)
        else:  # the same ask again (« fais-lui une blague » twice, « Encore une ! »): one more joke, version 3
            ask = rng.choice(EDIT_ASKS["joke"][lg]) if k == "joke" else rng.choice(
                [EDIT_ASKS["joke"][lg][0], c.t("Encore une !", "Another one!")])
            body = with_paragraph(body, jokes[0 if k == "joke" else 1])
            done = EDIT_DONE[k][0 if c.fr else 1]
        note = DRAFT_EDIT_NOTE[lg].format(subject=sc["subject"]) if rng.random() < 0.5 else ""
        new = {**args, "body": body}
        call_msg = {"role": "assistant", "content": "", "tool_calls": [call("draft_email", new)]}
        if think:
            call_msg["reasoning_content"] = c.t(*EDIT_THINK["joke" if k.startswith("joke") else "add"])
        out += [{"role": "user", "content": ask + note}, call_msg,
                {"role": "tool", "content": draft_result(lg, has_to=bool(addr), version=version)},
                {"role": "assistant", "content": done}]
    return out


def inline(c: Ctx, sc: dict, paras: list[str], named: bool, intro: list[str], short: bool = False) -> str:
    head = c.rng.choice(intro)
    text = email_text(c, sc, paras, named, short)
    mail = f"Objet : {sc['subject']}\n\n{text}" if c.fr else f"Subject: {sc['subject']}\n\n{text}"
    return f"{head}\n\n{mail}" if head else mail


def build(c: Ctx, think: bool) -> Ex:
    """One mail conversation: the email inline (subject first), or a ``draft_email`` call and the harness's result."""
    rng = c.rng
    sc = scenario(c)
    named = rng.random() < 0.4
    ask = sc["ask"]
    if named:
        ask += c.t(f" Signe {c.me.name}, {c.role}.", f" Sign it {c.me.name}, {c.role}.")
    has_tools = rng.random() < 0.75
    draft = has_tools and rng.random() < 0.5
    addr = ""
    if draft and not sc.get("team") and rng.random() < 0.7:
        addr = sc["to"].email(sc["org"]["domain"])
        ask += c.t(f" Son adresse : {addr}", f" Their address: {addr}")
    elif draft:
        ask += c.t(" Prépare-moi le brouillon.", " Prepare the draft for me.")
    user = style_prompt(c, ask, sc.get("pasted", ""))
    msgs = [*system_msg(c), {"role": "user", "content": user}]
    used = {"draft_email"} if draft else set()
    reason = sc["think"] if think else None
    first = ""
    if draft and not named and rng.random() < 0.3:
        # the first name of « Votre ton » (the live prompt's « Prénom : X » line): the draft is signed with it
        from birds.harness import personal

        first = c.me.name.split()[0]
        block = personal.block({"voice": {"name": first}}, c.lang)
        if msgs[0]["role"] == "system":
            msgs[0] = {**msgs[0], "content": msgs[0]["content"] + "\n\n" + block}
        else:
            msgs.insert(0, {"role": "system", "content": block})
    if draft:
        text = email_text(c, sc, sc["paras"], named)
        if first:
            text = text.replace(signature(c, False), first)
        args = {"to": [addr] if addr else [], "subject": sc["subject"], "body": text,
                "tone": TONE[sc["tone"]]}  # fmt: skip
        a = {"role": "assistant", "content": "", "tool_calls": [call("draft_email", args)]}
        if reason:
            a["reasoning_content"] = reason
        done = c.r(c.t(rng.choice(["Le brouillon est prêt, <<tu peux le relire|vous pouvez le relire>> sur la carte.",
                                   "Voilà, le brouillon est prêt à relire.",
                                   "Le brouillon est prêt : <<relis-le|relisez-le>> avant de l'envoyer."]),
                       rng.choice(["The draft is ready for you to review.", "Done, the draft is ready to review.",
                                   "Your draft is ready: give it a read before sending."])))  # fmt: skip
        if not addr:
            done = c.r(c.t("Le brouillon est prêt à relire ; <<ajoute|ajoutez>> l'adresse du destinataire sur la carte.",
                           "The draft is ready to review; add the recipient's address on the card."))
        msgs += [a, {"role": "tool", "content": draft_result(c.lang, has_to=bool(addr))},
                 {"role": "assistant", "content": done}]  # fmt: skip
    else:
        a = {"role": "assistant", "content": inline(c, sc, sc["paras"], named, INTRO[c.lang])}
        if reason:
            a["reasoning_content"] = reason
        msgs.append(a)
    if draft and rng.random() < 0.22:
        msgs += edit_turns(c, sc, args, addr, think)
    elif rng.random() < 0.18 and sc["short"] != sc["paras"]:
        msgs.append({"role": "user", "content": rng.choice(SHORTER[c.lang])})
        if draft:
            short_text = email_text(c, sc, sc["short"], named, short=True)
            if first:
                short_text = short_text.replace(signature(c, False), first)
            args = {"to": [addr] if addr else [], "subject": sc["subject"], "body": short_text,
                    "tone": TONE[sc["tone"]]}  # fmt: skip
            # the same subject: live, the draft's version 2 (tools/actions.py), and a sentence on what changed
            msgs += [{"role": "assistant", "content": "", "tool_calls": [call("draft_email", args)]},
                     {"role": "tool", "content": draft_result(c.lang, has_to=bool(addr), version=2)},
                     {"role": "assistant", "content": c.t("J'ai raccourci le brouillon : il va à l'essentiel.",
                                                          "I've shortened the draft to the essentials.")}]  # fmt: skip
        else:
            msgs.append({"role": "assistant", "content": inline(c, sc, sc["short"], named, SHORT_INTRO[c.lang], short=True)})
        if think:
            last_user = max(i for i, m in enumerate(msgs) if m["role"] == "user")
            nxt = msgs[last_user + 1]
            nxt["reasoning_content"] = c.t("Même mail, resserré sur l'essentiel : je garde les faits et la demande.",
                                           "Same email, cut to the essentials: keep the facts and the ask.")
    tools = tools_for(c, used, always=True) if has_tools else None
    return Ex("mail", msgs, tools, think, {"kind": sc["kind"], "draft": draft, "addr": bool(addr)})
