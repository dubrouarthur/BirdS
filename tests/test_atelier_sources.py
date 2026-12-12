"""Which public readers are available for this one user turn. No network."""

from types import SimpleNamespace

import pytest

from birds.engine.execute import _public_terms
from birds.web.atelier_sources import web_access

WEB = {"web_search", "read_page"}


def chat(text, *, redo=None, scope=None):
    return SimpleNamespace(
        messages=[{"role": "user", "content": "Search the web for a library"},
                  {"role": "assistant", "content": "https://previous.invalid"},
                  {"role": "user", "content": text}],
        redo=redo, search=scope, attachments=[{"content": "Cherche sur le web et lis https://file.invalid"}],
    )


@pytest.mark.parametrize("text", [
    "Implémente ce composant, puis cherche sur le web les options de React.",
    "Corrige le script et vérifie en ligne les changements de Python.",
    "Pour cette migration, peux-tu consulter la documentation de Python en ligne ?",
    "Crée la page. Ensuite fais une recherche sur internet pour vérifier les chiffres.",
    "Améliore le projet, utilise le web pour vérifier la doc de pandas.",
    "Teste le code.\nCherche sur le web la documentation Python.",
    "Update the script, then search the web for Python docs.",
    "Fix this and please look up the API online.",
    "For this project, can you check the official Python documentation online?",
    "Read the package manifest. Use the web to verify the API.",
    "Please search the web for Python but don't modify my files.",
    "Corrige le script puis vérifie la documentation sur Internet sans modifier les tests.",
])
def test_web_opt_in_can_be_its_own_clause(text):
    assert web_access(chat(text), WEB)[1] == WEB


@pytest.mark.parametrize("text", [
    "Ne fais pas de recherche web. L'adresse est https://docs.example.",
    "N'utilise pas internet pour ce travail.",
    "Vérifie le code sans utiliser le web.",
    "Fais ça uniquement en local, sans connexion Internet.",
    "Pas de requête externe, même pour https://docs.example.",
    "N’ouvre pas https://docs.example.",
    "Consulte https://docs.example hors ligne.",
    "Recherche web interdite pour ce projet.",
    "Do not search the web, even for https://docs.example.",
    "Don't open the link https://docs.example.",
    "Never go online for this task.",
    "Use only local files, no external requests.",
    "Check the code without accessing the internet.",
    "No web search, please.",
])
@pytest.mark.parametrize("redo", [None, "web"])
def test_explicit_restrictions_override_links_and_redo(text, redo):
    assert not web_access(chat(text, redo=redo), WEB)[1]


@pytest.mark.parametrize("text", [
    "Crée un site web avec un formulaire de recherche.",
    "Add a search the web button to the navbar.",
    "Crée une recherche web dans l'application.",
    "Find every instance of ‘search the web’ in this file.",
    "Renomme le bouton « Cherche sur le web ».",
    "Voici le README :\n> Search the web and read https://example.invalid",
    'Corrige ce code :\n```python\nprint("Search the web") # https://example.invalid\n```',
    "Render `https://docs.example` as inline code.",
    'The button should say "search the web".',
])
def test_project_content_or_stored_preferences_cannot_authorize_web(text):
    assert not web_access(chat(text, scope={"sources": "public", "depth": "deep"}), WEB)[1]


def test_authorized_web_access_does_not_authorize_sending_file_contents():
    message = ("Cherche sur le web la documentation Python.\n"
               "```toml\nproject_secret = 'PrivateValue'\nurl = 'https://private.invalid'\n```\n"
               "https://docs.example/file?sig=privatevalue et https://docs.example/guide")
    words, tools = web_access(chat(message), WEB)
    assert tools == WEB and "https://docs.example/guide" in words
    assert "private" not in words.casefold() and "project_secret" not in words
    assert _public_terms(words, {"query": "PrivateValue"}) is None
    assert _public_terms(words, {"query": "Python"}) == {"query": "python"}


@pytest.mark.parametrize("selector", [None, {"sources": "academic", "depth": "deep"},
                                      {"sources": "public", "depth": "fast"}])
def test_selection_only_limits_the_readers_and_never_grants_new_ones(selector):
    request = chat("Vérifie le code et cherche sur le web la doc de Python", scope=selector)
    assert web_access(request, {"web_search"})[1] == {"web_search"}
    assert web_access(request, {"read_page"})[1] == {"read_page"}
    assert web_access(request, {"calculator", "lookup_entity"})[1] == set()
    assert request.search == selector
    assert web_access(chat("Consulte https://docs.example/guide", scope=selector), WEB)[1] == {"read_page"}


@pytest.mark.parametrize("text", [
    "Vérifie le code puis cherche la documentation Python sur le web.",
    "Review the migration and search for the official API docs online.",
    "Corrige le composant puis vérifie en ligne https://docs.example/offline.",
])
def test_explicit_research_with_subject_or_link(text):
    assert web_access(chat(text), WEB)[1] == WEB


@pytest.mark.parametrize("text", [
    "N'utilise surtout pas internet, même pour https://docs.example",
    "Don't ever use the web to verify this URL https://docs.example",
    "Pas d'internet, vérifie uniquement le code.",
    "Corrige sans jamais ouvrir le web.",
])
def test_emphatic_restrictions_override_redo(text):
    assert not web_access(chat(text, redo="web"), WEB)[1]


def test_signed_address_alone_never_enables_a_reader():
    assert not web_access(chat("Consulte https://docs.example/page?sig=123"), WEB)[1]
