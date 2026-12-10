"""Serve the chat with every hosted model switched off (« Bird est en bêta ») and the console, on a Supabase in memory
(tests/fake_supabase.py), to see « Nous écrire » in the real pages: the dialog without any address, the contact form,
its errors and its success, and the messages in the console (« Demandes » → « Messages »). No model, no network, no
database, no e-mail (no Resend key: the messages stay in the console, as on a deployment without one).

    .venv/bin/python scripts/contact_demo.py --port 9276 &
    BIRD_URL=http://127.0.0.1:9276/ SHOTS=docs/screenshots node scripts/contact_shot.js
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

CODE = "contact-demo-console-code"
SEED = [
    ("Bonjour, j'adore l'idée d'un modèle français léger. Quand pourra-t-on l'installer sur nos serveurs à Lyon ?\n\n"
     "Merci et bravo à l'équipe !", "claire.martin@exemple.fr", "Claire Martin", "fr"),
    ("Hello! Is there an API waitlist? We would like to try Bird for our support team.", "sam@example.org", None, "en"),
    ("Petit retour : sur mobile, le film se lance bien, très joli. Hâte de revoir les modèles.", None, None, "fr"),
]


def main(argv=None) -> None:
    import uvicorn
    from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase

    from birds.harness.template import TemplateTokenizer
    from birds.web.backends import HarnessBackend
    from birds.web.server import RateLimiter, create_app, harness_config
    from birds.web.settings import Settings

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9276)
    a = ap.parse_args(argv)

    class Scripted:
        url = "http://scripted.invalid/v1/completions"

        def generate(self, prompt, max_tokens, stop, **kw):
            return {"text": "Réponse de démonstration.", "prompt_tokens": 600, "completion_tokens": 40}

        def status(self):
            return "ready"

    fake = FakeSupabase()
    fake.models_enabled = []  # every model switched off: « Bird est en bêta »
    s = Settings(rate_limit=0, admin_code=CODE, accounts=False, signing="configured", signing_secret=b"d" * 32,
                 supabase_url=URL, supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE)  # fmt: skip
    four = HarnessBackend(Scripted(), TemplateTokenizer(), model="bird-s-4b", config=harness_config(s))
    four.model_key = "bird-s-4b"
    app = create_app(s, server_backend=four)
    app.state.accounts.auth._client = fake.client()
    app.state.contact_store._client = fake.client()
    app.state.contact_limiter = RateLimiter(0)  # the shots send many messages from one address
    for message, email, name, lang in SEED:
        fake.contact_rpc("add", {"message": message, "email": email, "name": name, "lang": lang})
    fake.contact[0]["mailed_at"] = fake.contact[0]["created_at"]
    fake.contact[2]["read_at"] = fake.contact[2]["created_at"]
    print(f"contact demo http://127.0.0.1:{a.port} (admin code {CODE})")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
