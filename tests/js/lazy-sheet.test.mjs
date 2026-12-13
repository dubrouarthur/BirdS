import assert from "node:assert/strict";
import { test } from "node:test";

import { sheet } from "../../birds/web/static/lazy.js";

test("panels share a pending stylesheet and a failed request does not poison reopening", async t => {
  const links = [];
  globalThis.document = {
    createElement: () => ({ remove() { links.splice(links.indexOf(this), 1); } }),
    head: { append: link => links.push(link) },
    querySelector: key => links.find(link => key.includes(link.href)),
  };
  t.after(() => { delete globalThis.document; });
  const first = sheet("beta-pause.css", 1500);
  assert.equal(first, sheet("beta-pause.css", 1500));
  assert.equal(links.length, 1);
  links[0].onerror();
  await first;
  assert.equal(links.length, 0);
  const retry = sheet("beta-pause.css", 1500);
  assert.equal(links.length, 1);
  links[0].onload();
  await retry;
  await sheet("beta-pause.css");
  assert.equal(links.length, 1);
  // A slow stylesheet must not keep the fallback dialog closed.
  await sheet("waking.css", 1);
  assert.equal(links.length, 2);
  links[1].onerror();
  assert.equal(links.length, 1);
});
