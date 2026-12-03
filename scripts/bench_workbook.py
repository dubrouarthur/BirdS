"""Trigger bench family « workbook » (birds/harness/workbook): the user's own Excel attached (classeur_ventes.xlsx),
the harness's rules plan only (no model). YES must become the workbook module's turn with the expected intent (an
edit, an audit, a formula explained); NO must never be its turn: the false friends without a file, a turn about
something else with the file attached, and plain computations that stay the data card's."""

from __future__ import annotations

from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "data"
FILE = "classeur_ventes.xlsx"

WORKBOOK_YES = [
    ("corrige les formules", "edit"), ("corrige toutes les erreurs du classeur", "edit"), ("tout corriger", "edit"),
    ("fix all the formulas", "edit"), ("répare les formules de mon fichier", "edit"),
    ("mets la colonne CA en euros", "edit"), ("mets la colonne E en format monétaire", "edit"),
    ("format CA as currency", "edit"), ("fige la première ligne", "edit"), ("freeze the header row", "edit"),
    ("supprime les doublons", "edit"), ("remove duplicates", "edit"),
    ("remplace les RECHERCHEV par des RECHERCHEX", "edit"), ("replace the VLOOKUPs with XLOOKUP", "edit"),
    ("convertis la plage en tableau Excel", "edit"), ("format the data as a table", "edit"),
    ("fais un tableau croisé CA par région et produit dans une nouvelle feuille", "edit"),
    ("ajoute un total de CA par région", "edit"), ("make a summary of CA by Région", "edit"),
    ("trie par CA décroissant", "edit"), ("sort by Qté", "edit"), ("mets l'en-tête en gras", "edit"),
    ("ajuste la largeur des colonnes", "edit"), ("ajoute une colonne Net = CA - Remise", "edit"),
    ("explique la formule de E9", "explain"), ("explain the formula in G5", "explain"),
    ("que fait la cellule F16 ?", "explain"), ("vérifie mon fichier Excel", "audit"),
    ("Analyse ou améliore mon fichier Excel", "audit"), ("check my workbook for errors", "audit"),
]  # fmt: skip
WORKBOOK_NO = [
    # the false friends, no file in the turn
    ("Je cherche une formule Excel pour compter les cellules non vides", False),
    ("comment faire un TCD ?", False), ("c'est quoi RECHERCHEV ?", False), ("corrige les fautes de ce texte", False),
    ("mets en gras le titre de mon mail", False),
    # the file attached, the turn about something else (or a plain computation: the data card's)
    ("écris un mail à Paul pour la réunion de lundi", True), ("résume ce document Word", True),
    ("Quelle est la population de Canberra ?", True), ("bonjour", True), ("quel est le CA par région ?", True),
    ("compte les mots de ce paragraphe", True), ("traduis « tableau croisé » en anglais", True),
    ("quelle heure est-il à Tokyo ?", True), ("combien font 17 x 23 ?", True),
    # false friends found in review (the file attached): a chemistry formula, a physics one, a currency conversion,
    # a list typed in the message, a poem, a text; and the « tableau » / « table » that are not a workbook
    ("corrige la formule chimique de l'eau", True), ("explique la formule E=mc2", True),
    ("convertis 3 euros en dollars", True), ("supprime les doublons de cette liste : pomme, poire, pomme", True),
    ("fige ce moment dans un poème", True), ("corrige les erreurs de mon texte", True),
    ("fix the errors in my email", True), ("donne-moi la table de multiplication de 7", True),
    ("parle-moi du tableau de Monet Impression soleil levant", True), ("explique la formule de Bayes", True),
    ("fais-moi un tableau de bord de ma semaine", False), ("donne-moi la table de multiplication de 7", False),
    ("parle-moi du tableau de Monet Impression soleil levant", False),
]  # fmt: skip


def _prepare(q: str, with_file: bool = True, fresh=None):
    from birds.harness.analysis import hooks

    return hooks.prepare(DATA, [FILE] if with_file else [], q, fresh=fresh)


def started(item) -> bool:
    q, intent = item
    prep = _prepare(q)
    return getattr(prep, "workbook", False) and prep.card.get("intent") == intent


def touched(item) -> bool:
    q, with_file = item if isinstance(item, tuple) else (item, True)
    return getattr(_prepare(q, with_file, fresh=[] if with_file else None), "workbook", False) or bool(
        with_file and getattr(_prepare(q, True), "workbook", False))  # fmt: skip


__all__ = ["WORKBOOK_NO", "WORKBOOK_YES", "started", "touched"]
