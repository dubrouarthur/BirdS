# Soumission PyCon DE & PyData 2027 (date limite : 20 décembre 2026, 23:59 CET)

Formulaire : https://pretalx.com/pyconde-2027/cfp (créer un compte pretalx, puis coller les champs ci-dessous).
Relire la page officielle avant d'envoyer : durées et pistes proposées à vérifier.

À compléter avant l'envoi : les chiffres avant / après de l'entraînement par préférences, s'ils sont mesurés d'ici là
(sinon, garder la phrase sur le protocole, qui ne promet aucun chiffre).

---

**Title**
Aligning a Small Model with Its Harness Using DPO

**Track** (à choisir dans la liste) : PyData: Machine Learning & Deep Learning & Statistics, ou PyData: LLMs

**Session type** : Talk (30 min)

**Abstract** (court)
A reliable assistant is not a model alone: it is a model and its harness. We show how Direct Preference Optimization
aligns Bird S, a 4-billion-parameter model designed in France, with the harness that runs its tools, validates every
output against a schema and builds the interface only from verified results. Preference pairs come from the harness
itself: valid versus malformed tool calls, grounded versus invented answers, justified abstention versus false
triggers.

**Description**
Small models fail in predictable ways when they use tools: a list written as text instead of JSON, a number in quotes,
a tool called for a phrase that only looks like a request ("the weather of the markets"), a figure that appears in no
tool result. At Bird AI we treat these failures as training signal.

1. Model and harness, co-designed (5 min): the model decides which tool, with which arguments and how much to think;
   the harness repairs arguments, validates outputs against JSON schemas, and refuses to show anything that does not
   come from a tool result or from the user's own data.
2. Preferences from the harness (10 min): how we turn harness verdicts into chosen / rejected pairs (2,719 training
   pairs and 763 held-out pairs in our current set), how we filter them, and how we avoid teaching the model the
   templates instead of the behaviour.
3. The recipe (7 min): sigmoid DPO with an NLL term on the chosen side, LoRA, learning-rate and beta choices, and why
   the NLL term matters (both sides' likelihoods dropping together).
4. Measuring before claiming (6 min): a fixed, model-free trigger benchmark (6,872 cases in French and English, kept at
   100 % on every change), live evaluations of the model on fixed requests, and a release gate that compares
   the new adapter with the previous one on the same benchmark before it ships.
5. Takeaways (2 min): fewer parameters, more verification; what transfers to your own tool-using assistant.

Code-level examples are in Python (the harness, the pair builder and the evaluation scripts).

**Prerequisites** : basic familiarity with LLM fine-tuning and JSON schemas.

**Speaker bio**
Arthur Dubrou is the cofounder of Bird AI, a Paris start-up building small language models designed in France and the
assistant that runs on them. Bird's motto: bringing needs closer to available energy.

**Links** : https://www.askbird.io · https://www.askbird.io/a-propos/recherche
