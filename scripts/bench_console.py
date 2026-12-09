"""Fixed cases of the console hint (birds/harness/turnchecks.console_wanted): the words that offer ``run_command``,
the console of Bird's remote computer, and the false friends that never do. Used by scripts/trigger_bench.py and
tests/test_console.py."""

CONSOLE_YES = [
    "dézippe cette archive et dis-moi ce qu'elle contient",
    "lance `wc -l` sur ce fichier",
    "ouvre ta console et liste les fichiers",
    "exécute la commande ls -la",
    "run `pdfinfo rapport.pdf`",
    "dans le terminal, compte les lignes du CSV",
    "liste les fichiers du dossier de travail",
    "use the shell to grep ERROR in the log",
    "unzip this and show me the files",
    "explique et exécute `grep -c foo data.txt`",
    "travaille dans ta console : vérifie le fichier puis convertis-le",
    "en ligne de commande, fusionne ces deux CSV",
    "décompresse le fichier joint",
    "montre-moi les fichiers de l'archive",
    "exécute `sqlite3 base.db .tables`",
    "avec bash, renomme tous les fichiers en minuscules",
    "what is in this zip?",
    "lance ffprobe sur la vidéo",
]
CONSOLE_NO = [
    "comment utiliser grep ?",
    "c'est quoi un shell ?",
    "écris une commande bash pour renommer des fichiers",
    "météo à Lyon",
    "explique la commande tar",
    "what is the difference between sh and bash",
    "résume ce PDF",
    "liste les fichiers nécessaires pour un dossier de prêt",
    "donne-moi la commande pour dézipper",
    "quelle console acheter, PS5 ou Xbox ?",
    "le terminal 2 de Roissy est-il ouvert ?",
    "je suis dans le terminal 2 de Roissy",
    "Shell a publié ses résultats",
    "lance une recherche sur les consoles de jeu",
    "convertis ce PDF en JPG",
    "bonjour",
    "fais-moi un graphique des ventes",
    "how do I unzip a file on Windows?",
    "trie cette liste par ordre alphabétique",
    "trouve un restaurant près de la gare",
]


def wanted(q) -> bool:
    from birds.harness import turnchecks

    return turnchecks.console_wanted(q)
