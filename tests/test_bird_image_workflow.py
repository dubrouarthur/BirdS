"""Bird Image across instances, edits and document generation. Synthetic pixels only."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from test_imagegen import Provider, ctx, fal_answer, jpeg

from birds.harness import imagegen as ig
from birds.harness import office_media
from birds.harness.tools import files, image
from birds.web import images_web, quota
from birds.web.accounts import Member
from birds.web.settings import Settings


@pytest.fixture
def app(monkeypatch):
    s = Settings.from_env({"BIRD_ADMIN_EMAILS": "Owner@example.org", "BIRD_USER_DAILY_IMAGES": "15",
                           "BIRD_PRO_DAILY_IMAGES": "100", "BIRD_ANON_DAILY_IMAGES": "5"})
    app = SimpleNamespace(state=SimpleNamespace(quota_clock=lambda: 1_798_000_000.0))
    monkeypatch.setattr(ig, "QUOTA", None)
    monkeypatch.setenv("HF_TOKEN", "test-token")
    monkeypatch.setattr(ig, "_SOURCE", [None])
    monkeypatch.setattr(ig, "sleep", lambda _: None)
    from birds.harness import guard

    monkeypatch.setattr(guard, "resolve", lambda _: ["93.184.216.34"])
    images_web.mount(app, s, store=quota.MemoryStore(), quota_key=b"k" * 32,
                     quota_zone="Europe/Paris", client_ip=lambda _: "192.0.2.1")
    return app.state


def test_free_cannot_generate_and_paid_admin_keeps_only_the_global_cap(app):
    caller = app.image_caller
    assert ig.QUOTA.take(caller(None)) == (False, "closed", 0)
    member = Member("one", "alice@example.org")
    assert ig.QUOTA.take(caller(None, member)) == (False, "closed", 0)
    assert ig.QUOTA.take(caller(None, replace(member, tier="pro"))) == (True, "", 0)
    pro = caller(None, Member("two", "bob@example.org", "pro"))
    assert [ig.QUOTA.take(pro)[0] for _ in range(2)] == [True, False]
    assert ig.QUOTA.take(caller(None, Member("three", "OWNER@example.org"))) == (False, "closed", 0)
    admin = caller(None, Member("three", "OWNER@example.org", "pro"))
    ig.QUOTA.total = 4
    assert ig.QUOTA.take(admin) == ig.QUOTA.take(admin) == (True, "", -1)
    assert ig.QUOTA.take(admin) == (False, "deployment", 0)
    app.quota_clock = lambda: pro.resets + 1
    assert ig.QUOTA.take(caller(None, member)) == (False, "closed", 0)
    assert ig.QUOTA.take(caller(None, replace(member, tier="pro"))) == (True, "", 0)


def test_one_image_across_concurrent_servers_and_failed_provider_refund(app):
    who = app.image_caller(None, Member("one", "alice@example.org", "pro"))
    workers = [ig.Quota(total=100, store=ig.QUOTA.store) for _ in range(4)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda i: workers[i % 4].take(who), range(32)))
    assert results.count((True, "", 0)) == 1
    assert results.count((False, "person", 0)) == 31
    assert [w.used(who) for w in workers] == [1] * 4
    workers[1].give_back(who)
    assert workers[3].take(who) == (True, "", 0)
    assert all(v[0] == 1 for v in ig.QUOTA.store.data.values())


def test_offline_counter_cannot_reopen_paid_generation(app):
    who = app.image_caller(None, Member("one", "alice@example.org", "pro"))
    workers = [ig.Quota(store=object()), ig.Quota(store=SimpleNamespace(pipeline=lambda commands: []))]
    for worker in workers:
        with pytest.raises(ig.ImageError, match="allowance"):
            worker.take(who)


def test_generated_picture_survives_an_earlier_media_lookup_without_billing_again(app, tmp_path):
    who = app.image_caller(None, Member("one", "alice@example.org", "pro"))
    token = ig.begin(who)
    try:
        p = Provider(fal_answer())
        c = ctx(tmp_path, p)
        c.request = "Crée une illustration pour la couverture du document Word."
        c._deck_media = []
        with pytest.raises(ig.ImageError):
            image.generate_image({"prompt": "an evening sky"}, ctx(tmp_path, Provider(httpx.ReadTimeout("slow"))))
        assert ig.QUOTA.used(who) == 0
        note = image.generate_image({"prompt": "confidential sunset description", "title": "Ciel du soir"}, c)
        name = c.step_info["widget"]["file"]
        assert name in note and "generated" in note and c._deck_media is None
        assert c.generated_pictures == [name] and c.step_info["widget"]["left"] == 0
        for _ in range(2):
            picture, = files.file_media(c, "", web=False)
            assert picture.kind == "generated" and picture.alias == name
            assert picture.credit == picture.alt == "Illustration générée par IA · BirdImage v1"  # AI, public name
            assert picture.data.startswith(b"\xff\xd8") and b"confidential" not in picture.data
        assert ig.QUOTA.used(who) == 1 and len(p.seen) == 1
        note = image.generate_image({"prompt": "a second picture"}, c)
        assert c.step_info["widget"]["cap"] == "person" and "demain" in note and len(p.seen) == 1
        assert c.generated_pictures == [name]
    finally:
        ig.end(token)


def test_media_never_follows_a_link_from_generated_or_uploaded_pictures(tmp_path):
    original = tmp_path / "photo.jpg"
    original.write_bytes(jpeg())
    name = "bird-image-a1b2c3d4-v1.jpg"
    folder = tmp_path / files.OUT_DIR
    folder.mkdir()
    (folder / name).symlink_to(original)
    c = SimpleNamespace(workspace=tmp_path, files=[f"{files.OUT_DIR}/{name}"], generated_pictures=[name])
    assert not office_media.generated_images(c)
    uploads = tmp_path / office_media.USER_DIR
    uploads.symlink_to(folder)
    assert not office_media.user_images(tmp_path)
    uploads.unlink()
    uploads.mkdir()
    (uploads / name).symlink_to(original)
    assert not office_media.user_images(tmp_path)

@pytest.mark.parametrize("edit_first", [True, False])
def test_one_quota_for_image_edits_and_generation(tmp_path, app, edit_first):
    from test_image_edit_tool import photo

    who = app.image_caller(None, Member("one", "alice@example.org", "pro"))
    provider = Provider(fal_answer())
    c = ctx(tmp_path, provider)
    for i, editing in enumerate((edit_first, not edit_first)):
        token = ig.begin(replace(who, references=(photo(),), edit_requested=True) if editing else who)
        try:
            image.generate_image({"prompt": "A forest in spring"}, c)
            assert c.step_info["widget"]["state"] == ("ok" if not i else "quota")
            assert c.step_info["widget"]["resets"] == who.resets
            assert images_web.card(c.step_info["widget"])["resets"] == who.resets
        finally:
            ig.end(token)
    assert len(provider.seen) == 1
    assert ("image_urls" in provider.body()) == edit_first

@pytest.mark.parametrize("prompt,expected", [
    ("Crée un Word. Génère avec Bird Image une illustration en couverture.", "new"),
    ("Crée un Word. Génère avec birdimage une illustration en couverture.", "new"),
    ("Make slides. Create with birdimage a new picture.", "new"),
    ("Make slides. Do not create with birdimage a new picture.", "reuse"),
    ("Create a picture of a sailboat and put it on the cover of my presentation.", "new"),
    ("Crée une présentation avec l’image déjà créée, sans générer de nouvelle image.", "reuse"),
    ("Reuse the previous image in my Word document.", "reuse"),
    ("Présente les images de mon rapport Word.", ""),
    ("Génère une image.", ""),
])
def test_mixed_picture_and_document_requests(prompt, expected):
    from birds.harness import agentfirst
    assert agentfirst.illustration_route(prompt) == expected


def test_a_successful_picture_unlocks_an_identical_failed_script(tmp_path, app, monkeypatch):
    from birds.harness import doccode, guard
    from birds.harness.agent import TOOLS
    from tests.test_agent_first import agent_for, call

    script = call("make_word", code="d.cover(image='generated')")
    ask = call("generate_image", prompt="A balcony garden")
    runs = []

    def make(agent, args, run, ctx, kind):
        runs.append(args["code"])
        if not ctx.generated_pictures:
            raise guard.ToolError("Picture missing")
        return "File created."

    def picture(args, ctx):
        ctx.generated_pictures.append("bird-image-11223344-v1.jpg")
        ctx.step_info = {"widget": {"type": "image", "state": "ok"}}
        return "Picture ready."

    monkeypatch.setitem(TOOLS, "generate_image", picture)
    monkeypatch.setattr(doccode, "run", make)
    agent, llm = agent_for([script, ask, script, "Votre fiche est prête."], tmp_path,
                           runner_url="https://runner.invalid", runner_token="test")
    run = agent.run("Crée un document Word. Génère une illustration en couverture.", lang="fr")
    assert "generate_image" in llm.prompts[0]["tools"]
    assert [s.tool for s in run.steps] == ["make_word", "generate_image", "make_word"]
    assert len(runs) == 2 and runs[0] == runs[1]
    assert run.steps[0].error and not run.steps[2].error
