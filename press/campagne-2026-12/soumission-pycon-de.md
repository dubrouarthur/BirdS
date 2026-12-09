# Soumission PyCon DE & PyData 2027 (date limite : 20 décembre 2026, 23:59 CET)

Formulaire : https://pretalx.com/pyconde-2027/cfp (créer un compte pretalx, puis coller les champs ci-dessous).
Relire la page officielle avant d'envoyer : durées et pistes proposées à vérifier.

Version accessible : le talk part de la question « pourquoi un petit modèle ? », explique en quoi un petit modèle
se comporte différemment d'un grand, puis pourquoi la DPO est le bon outil pour l'aligner sur son harnais. Aucun
prérequis en apprentissage automatique ; la partie technique arrive dans la seconde moitié.

À compléter avant l'envoi : les chiffres avant / après de l'entraînement par préférences, s'ils sont mesurés d'ici là
(sinon, garder la phrase sur le protocole, qui ne promet aucun chiffre).

---

**Title**
Small Model, Good Habits: Teaching a 4B Model to Work with Its Tools Using DPO

**Track** (à choisir dans la liste) : PyData: LLMs, ou PyData: Machine Learning & Deep Learning & Statistics

**Session type** : Talk (30 min)

**Audience level** : Beginner to intermediate

**Abstract** (court)
Why build a small language model when giant ones exist? Because a model a hundred times smaller can run where the
energy is: close to a solar farm, a dam or a wind park, or on your own computer. But small models are different: they
know less by heart and slip more easily on formats, so they need tools and a careful "harness" around them. This talk
tells the story of Bird S, a 4-billion-parameter model designed in France, and shows, step by step and in plain
language, how Direct Preference Optimization (DPO) teaches it good habits with its tools: call the right tool, trust
its results, and stay quiet when nothing is needed.

**Description**
You do not need to know how fine-tuning works to follow this talk. We start from the why, then open the toolbox.

1. Why small? (5 min)
   AI is becoming a new kind of energy demand. Our answer is to bring needs closer to available energy: a model light
   enough to be installed next to renewable production, on site, or on a laptop, and that shows the footprint of each
   answer. Smaller also means cheaper to serve, faster, and easier to keep private.

2. How a small model is different (6 min)
   A big model memorises a lot of the world; a small one does not, and it should not pretend to. So the small model's
   job changes: instead of answering everything from memory, it decides which tool to use (a calendar, a route
   planner, public statistics, a spreadsheet…) and with which arguments. Its typical mistakes are easy to recognise: a
   list written as text instead of JSON, a number in quotes, a tool called for a phrase that only looks like a request
   ("the weather of the markets"), a figure that appears in no tool result.

3. The harness: the model's safety net (5 min)
   Around the model sits a harness, written in Python. It runs the tools, repairs small argument errors, validates
   every output against a JSON schema, and only shows the user what comes from a real tool result or from the user's
   own data. Model and harness are designed together: the model decides, the harness checks.

4. Why DPO? (6 min)
   Classic fine-tuning shows the model good examples, but never tells it what to avoid. DPO does: it learns from pairs
   "this answer is better than that one". No separate reward model and no reinforcement-learning loop, so it is stable
   and affordable for a small team. And the best part: our pairs come from the harness itself. Every verdict it gives
   (valid versus malformed call, grounded versus invented answer, justified silence versus false trigger) becomes a
   lesson. Our current set holds 2,719 training pairs and 763 held-out pairs.

5. Under the hood, and measuring before claiming (6 min)
   For those who want details: sigmoid DPO with an extra likelihood (NLL) term on the preferred answer, so that both
   answers do not simply become less likely together, trained with LoRA adapters. Then the rule we never break: every
   change is measured before and after on a fixed benchmark of more than 20,000 cases in French and English (20,480 today, growing with every collected bug), plus live
   evaluations on fixed requests, and a new version only ships if it beats the previous one.

6. Takeaways (2 min)
   Fewer parameters, more verification. What you can reuse in your own assistant tomorrow: let your harness write your
   training data.

Examples are shown in Python: the harness checks, the pair builder and the evaluation scripts.

**Prerequisites** : none beyond curiosity and basic Python. The technical details (part 5) are optional for beginners.

**Speaker bio**
Arthur Dubrou is the cofounder of Bird AI, a Paris start-up building small language models designed in France and the
assistant that runs on them. Bird's motto: bringing needs closer to available energy.

**Links** : https://www.askbird.io · https://www.askbird.io/a-propos/recherche
