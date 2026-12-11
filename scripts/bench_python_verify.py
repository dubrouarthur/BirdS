"""Fixed cases of the « check the program » hint (birds/harness/turnchecks.verify_wanted): a Python program pasted
with a request to fix, debug, test it or to know what it does, so Bird runs it, fixes it and runs it again
(run → observe → fix, docs/RUNNER.md). The false friends never get the note: no program in the message, a program
in another language, a request to write or explain code only. Used by scripts/trigger_bench.py and
tests/test_python_verify.py. Training examples (scripts/python_fix_data.py) never use these sentences."""

VERIFY_YES = [
    "mon script plante, tu peux corriger ?\n```python\nimport pandas as pd\ndf = pd.read_csv('data.csv')\nprint(df['Prix'].sum())\n```",
    "pourquoi ça ne marche pas ?\n```\ndef moyenne(xs):\n    return sum(xs) / len(xs)\nprint(moyenne([]))\n```",
    "corrige ce code :\n```py\nfor i in range(10)\n    print(i)\n```",
    "j'ai une KeyError avec ça :\n```python\nd = {'a': 1}\nprint(d['b'])\n```",
    "qu'est-ce qu'il affiche ce programme ?\n```python\nx = [1, 2, 3]\nprint(x[::-1])\n```",
    "what does this print?\n```python\nprint(sum(i*i for i in range(5)))\n```",
    "fix this please\n```python\nimport numpy as np\na = np.array([1,2,3], dtype=np.float)\n```",
    "why doesn't this work\n```\nnums = input().split()\nprint(sum(nums))\n```",
    "teste ma fonction\n```python\ndef est_premier(n):\n    for d in range(2, n):\n        if n % d == 0:\n            return False\n    return True\n```",
    "vérifie que ce script donne le bon résultat :\n```python\ntotal = 0\nfor x in [10, 20, 30]:\n    total =+ x\nprint(total)\n```",
    "debug:\n```python\nclass Compte:\n    def __init__(self):\n        solde = 0\n    def depot(self, x):\n        self.solde += x\nCompte().depot(5)\n```",
    "il y a une erreur TypeError ligne 2\n```python\nage = 30\nprint('Age : ' + age)\n```",
    "exécute ce code et dis-moi le résultat\n```python\nimport math\nprint(math.comb(10, 3))\n```",
    "le résultat est faux, pourquoi ?\n```python\nprint(0.1 + 0.2 == 0.3)\n```",
    "can you check my code?\n```python\nwords = ['b', 'a']\nwords = words.sort()\nprint(words[0])\n```",
    "corrige :\nimport pandas as pd\ndf = pd.DataFrame({'a': [1]})\ndf = df.append({'a': 2}, ignore_index=True)\nprint(df)",
    "this crashes with a NameError\n```python\nprint(total)\ntotal = 5\n```",
    "répare la fonction\n```python\ndef fact(n):\n    return n * fact(n - 1)\n```",
    "est-ce que ce code est correct ? lance-le\n```python\nprint(sorted({3: 'c', 1: 'a'}))\n```",
    "my loop never ends, help me fix it\n```python\ni = 0\nwhile i < 5:\n    print(i)\n```",
]
VERIFY_NO = [
    "écris un script Python qui renomme des fichiers",
    "comment corriger une KeyError en Python ?",
    "explique-moi ce que fait une list comprehension",
    "corrige ce code :\n```javascript\nconst x = [1, 2, 3];\nconsole.log(x.lenght);\n```",
    "pourquoi ça ne marche pas ?\n```html\n<div class=\"a\">\n<p>bonjour\n</div>\n```",
    "fix this SQL\n```sql\nSELECT * FORM clients;\n```",
    "corrige ce mail : Bonjour, je vous écris pour la réunion de demain.",
    "mon PC plante au démarrage, que faire ?",
    "il y a une erreur dans ma facture",
    "teste tes connaissances : quelle est la capitale du Pérou ?",
    "what does the print function do in Python?",
    "fais un graphique des ventes : janvier 120, février 135",
    "explique ce code\n```python\nprint([x * 2 for x in range(3)])\n```",
    "commente ce programme ligne par ligne\n```python\nfor i in range(3):\n    print(i)\n```",
    "traduis en anglais : le script plante",
    "corrige l'orthographe : je suis aller au marché",
    "bonjour",
    "lance une recherche sur les erreurs Python fréquentes",
    "corrige ce code\n```bash\nfor f in *.txt do echo $f; done\n```",
    "rédige un mail pour signaler un bug à l'équipe",
]


def wanted(q) -> bool:
    from birds.harness import turnchecks

    return turnchecks.verify_wanted(q)
