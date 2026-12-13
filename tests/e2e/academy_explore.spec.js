// All courses in a disposable local demo. Exercise the opener, then follow the real link to the next lesson.
const {chromium} = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9420").origin;
assert.equal(new URL(base).hostname, "127.0.0.1");
const dir = path.join(__dirname, "../../birds/web/static/academy");
const read = file => JSON.parse(fs.readFileSync(path.join(dir, file + ".json"), "utf8"));
const targets = {
  "decouvrir/neurones": 5 - 2,
  "langage/taille": 0.5 * 8,
  "langage/raisonner": 15 - 5,
  "consomme/entrainer-utiliser": 100 / 1,
  "consomme/une-reponse": 60 / 10,
  "consomme/carbone": 400 / 2,
  "consomme/geants-oiseau": 160 / (2 * 4),
  "limites/calibration": 10 * 0.8,
  "ethique/emploi": 12 / 4,
  "travail/tableaux": (112 - 64) / 12,
  "travail/bilan": 30 - 6,
  "societe/inclusion": 20 / 2,
};

async function run(browser, lang, width) {
  const mobile = width < 600;
  const page = await browser.newPage({ viewport:{width,height:mobile?760:768}, hasTouch:mobile, locale:lang,
    colorScheme:lang==="fr"?"light":"dark", reducedMotion:mobile?"no-preference":"reduce" });
  const errors = [];
  page.on("pageerror", e=>errors.push(e.message));
  page.on("console", m=>{if (m.type()==="error" && m.text().includes("academy")) errors.push(m.text());});
  await page.route("**/*", r=>new URL(r.request().url()).origin===base ? r.continue() : r.abort());
  page.setDefaultTimeout(9000);
  const courses = read("catalog").courses;
  const root = base + (lang==="fr"?"/academie/":"/en/academy/");
  const lab = page.locator(".ax-lab");
  const shot = async id => {
    if (process.env.SHOTS) await lab.screenshot({path:path.join(process.env.SHOTS,id+"-"+lang+width+".png")});
  };
  const activate = async b => mobile ? b.tap() : b.press("Space");
  let count = 0, widgets = 0;
  for (const {id} of courses) {
    const lessons = read("courses/"+id).lessons;
    for (const [i, l] of lessons.entries()) {
      const name = id+"/"+l.id;
      if (!i) await page.goto(root+name, {waitUntil:"domcontentloaded"});
      else {
        const link = page.locator(".ac-pager-next");
        await link.evaluate(a=>a.click());
      }
      await page.waitForURL(root+name);
      await page.getByRole("heading",{level:1, name:l.title[lang],exact:true}).waitFor();
      await lab.waitFor();
      assert.match(await lab.getByRole("heading",{level:2}).innerText(),/\?$/,name);
      await page.evaluate(()=>document.fonts.ready);
      if (count===0) {
        if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,"start-"+lang+".png")});
        const field = lab.locator("input");
        assert.ok(await field.evaluate(e=>e.getBoundingClientRect().bottom <= innerHeight));
        if (mobile) {
          await field.tap({position:{x:200,y:22}});
          assert.ok(Number(await field.inputValue())>90);
          await page.locator(".ac-outline-toggle").click();
          assert.equal(await page.locator(".ac-compact-goal").innerText(),l.goal[lang]);
          await page.locator(".ac-outline-toggle").click();
        }
      }
      const expected = l.sections.flatMap(s=>s.blocks).filter(b=>b.kind==="widget").length;
      await page.waitForFunction(n=>[...document.querySelectorAll(".ac-widget-body")].filter(b=>
        b.childElementCount && !b.querySelector(":scope > .ac-muted:only-child")).length===n,expected);
      widgets+=expected;
      const range = lab.getByRole("slider"), out = lab.locator(".ax-result"), options = lab.getByRole("button");
      const solved = () => out.evaluate(el=>el.classList.contains("ax-solved"));
      const confirmation = lang==="fr" ? /Exact\./ : /Correct\./;
      const result = () => id==="travail" && !i ? lab.locator(".ax-pages").textContent() : out.textContent();
      if (await range.count()) {
        assert.equal(await solved(),false,name);
        await range.press("Home");
        const start = await result();
        await range.press("End");
        assert.notEqual(await result(),start,name);
        if (id==="travail" && !i) assert.match(await result(),/100\s?%/);
        await range.press("Home");
        await range.press("ArrowRight");
        if (name in targets) {
          await range.fill(String(targets[name]));
          assert.equal(await solved(),true,name);
          assert.match(await result(),confirmation,name);
          await range.press("End");
          assert.equal(await solved(),false,name);
        }
        if (name==="societe/education") {
          await range.press("End");
          assert.match(await result(),/12 (bleus|blue), 8 (blancs|white)/);
          assert.equal(await lab.locator(".ax-on span").count(),20);
        }
        if (id==="decouvrir" && !i) {
          for (let j=0;j<11;j++) await range.press("ArrowRight");
          assert.match(await result(),/5 \/ 5/);
          await page.locator('.ac-shortcut[href$="#ac-activity"]').click();
          await page.waitForURL(root+name+"#ac-activity");
          await page.goBack();
          await page.waitForURL(root+name);
          await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
          assert.equal(await range.inputValue(),"70","Back to the same lesson must retain the experiment");
          await page.goForward();
          await page.waitForURL(root+name+"#ac-activity");
          assert.equal(await range.inputValue(),"70");
        }
      } else {
        await activate(options.first());
        const a = await result();
        const firstCorrect = await solved();
        assert.ok(a && await options.first().getAttribute("aria-pressed")==="true", name);
        await activate(options.last());
        const b = await result();
        if (i || id!=="usage") assert.notEqual(a,b,name);
        else {
          assert.equal(await solved(),false,name);
          await activate(options.nth(1));
          await activate(options.nth(2));
          assert.match(await result(), /4 \/ 4/);
          assert.match(await result(), confirmation);
          const prompt = lab.locator(".ax-stage");
          assert.match(await prompt.innerText(),/à l’école|at school/);
          await activate(options.last());
          assert.doesNotMatch(await prompt.innerText(),/à l’école|at school/);
          assert.equal(await solved(),false,name);
          assert.match(await result(),/3 \/ 4/);
        }
        if (i) {
          assert.notEqual(await solved(),firstCorrect,name);
          assert.match(firstCorrect ? a : b,confirmation,name);
          assert.match(firstCorrect ? b : a,/Réessayez|Try again/,name);
          await activate(options.first());
          assert.equal(await result(),a);
        }
      }
      if (i<=1 || await lab.locator(".ax-dots").count()) await shot(id+"-"+i);
      const bad = await page.evaluate(()=>[document.documentElement,...document.querySelectorAll(".ax-lab,.ac-widget,.ac-widget-body,.ax-controls,.ax-stage,.ax-result,.ax-range")]
        .filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>[el.className,el.clientWidth,el.scrollWidth]));
      if (bad.length) errors.push([name,bad]);
      assert.equal(await page.locator(".ac-check-box input:checked").count(),0);
      count++;
    }
  }
  console.log({lang,width,count,widgets,errors:JSON.stringify(errors)});
  assert.deepEqual(errors,[]);
  await page.close();
}

(async()=>{
  const browser=await chromium.launch();
  try {
    await run(browser,"fr",320);
    await run(browser,"en",1280);
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
