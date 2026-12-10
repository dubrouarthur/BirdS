// Bird Browser's SSRF guard (deploy/browser/netguard.cjs, docs/BROWSER.md « Modèle de sécurité »): which addresses,
// ports, schemes and names it lets through, the DNS rebinding pattern (a name that answers one public and one
// private address), and the guard proxy itself, live on 127.0.0.1 with a fake resolver: a CONNECT or a plain http://
// request to anything private is refused before any connection, a public one is tunnelled to the address checked.
// Also the page's own extraction (extract.cjs) and the step card's data (activity-data.js browserRead).
// Run: node --test tests/js/*.mjs
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import net from "node:net";
import http from "node:http";
import { test } from "node:test";

import { STRINGS } from "../../birds/web/static/i18n.js";
import { browserRead } from "../../birds/web/static/activity-data.js";

const require = createRequire(import.meta.url);
const G = require("../../deploy/browser/netguard.cjs");

test("public and private IPv4", () => {
  for (const a of ["93.184.215.14", "1.1.1.1", "8.8.8.8", "151.101.1.69"]) assert.ok(G.ipIsPublic(a), a);
  const priv = ["127.0.0.1", "127.255.255.254", "10.1.2.3", "172.16.0.1", "172.31.255.255", "192.168.1.1",
    "169.254.169.254", "100.64.0.1", "100.127.255.255", "0.0.0.0", "224.0.0.1", "255.255.255.255", "198.18.0.1",
    "192.0.2.10", "198.51.100.7", "203.0.113.9", "240.0.0.1", "192.0.0.170"]; // prettier-ignore
  for (const a of priv) assert.equal(G.ipIsPublic(a), false, a);
  assert.ok(G.ipIsPublic("172.32.0.1")); // just outside 172.16/12
  assert.ok(G.ipIsPublic("100.128.0.1")); // just outside CGNAT
});

test("IPv6: loopback, private, link-local, and IPv4 hidden in IPv6 forms", () => {
  for (const a of ["2606:4700:4700::1111", "2a00:1450:4007:80c::200e", "[2001:4860:4860::8888]"]) {
    assert.ok(G.ipIsPublic(a), a);
  }
  const priv = ["::1", "::", "fe80::1", "fe80::1%eth0", "fc00::1", "fd12:3456::1", "fec0::1", "ff02::1",
    "::ffff:127.0.0.1", "::ffff:7f00:1", "::ffff:169.254.169.254", "::ffff:10.0.0.1", "64:ff9b::a9fe:a9fe",
    "64:ff9b::10.0.0.1", "2002:7f00:0001::", "2002:c0a8:0101::1", "2001:db8::1", "2001::1", "100::1",
    "::127.0.0.1", "fd00:ec2::254"]; // prettier-ignore
  for (const a of priv) assert.equal(G.ipIsPublic(a), false, a);
  assert.ok(G.ipIsPublic("::ffff:93.184.215.14")); // a mapped PUBLIC address stays public
  assert.ok(G.ipIsPublic("64:ff9b::808:808")); // NAT64 of 8.8.8.8
  assert.equal(G.ipIsPublic("not-an-ip"), false);
  assert.equal(G.ipIsPublic("1.2.3"), false);
});

test("URLs: schemes, ports, credentials, local names, IP spellings", () => {
  assert.equal(G.checkUrl("https://example.org/a?b=c").hostname, "example.org");
  assert.ok(G.checkUrl("http://example.org:80/"));
  assert.ok(G.checkUrl("https://example.org:443/"));
  const refused = {
    "file:///etc/passwd": "scheme", "data:text/html,<h1>x</h1>": "scheme", "javascript:alert(1)": "scheme",
    "ftp://example.org/": "scheme", "chrome://settings": "scheme", "https://example.org:8443/": "port",
    "http://example.org:22/": "port", "https://user:pw@example.org/": "credentials",
    "http://localhost/": "private", "http://127.0.0.1/": "private", "http://[::1]/": "private",
    "http://0x7f.1/": "private", "http://2130706433/": "private", "http://017700000001/": "private",
    "http://169.254.169.254/latest/meta-data/": "private", "http://metadata.google.internal/": "private",
    "http://db.railway.internal/": "private", "http://printer.local/": "private", "http://intranet/": "private",
    "http://[::ffff:127.0.0.1]/": "private", "http://[fd12::1]/": "private", "not a url": "bad_url",
  }; // prettier-ignore
  for (const [url, code] of Object.entries(refused)) {
    assert.throws(() => G.checkUrl(url), (e) => e.code === code, url);
  }
});

const fakeLookup = (table) => (host, _opts, cb) => {
  const list = table[host];
  if (!list) return cb(Object.assign(new Error("ENOTFOUND"), { code: "ENOTFOUND" }));
  cb(null, list.map((address) => ({ address, family: net.isIP(address) })));
};

test("DNS: every address must be public (the rebinding pattern is refused whole)", async () => {
  const lookup = fakeLookup({
    "public.example": ["93.184.215.14", "2606:4700::1"],
    "rebind.example": ["93.184.215.14", "127.0.0.1"],
    "inside.example": ["10.0.0.5"],
    "v6inside.example": ["fd00::5"],
  });
  assert.deepEqual(await G.resolvePublic("public.example", lookup), ["93.184.215.14", "2606:4700::1"]);
  for (const h of ["rebind.example", "inside.example", "v6inside.example"]) {
    await assert.rejects(G.resolvePublic(h, lookup), (e) => e.code === "private", h);
  }
  await assert.rejects(G.resolvePublic("nowhere.example", lookup), (e) => e.code === "dns");
});

/** One raw request through the proxy: the status line it answers. */
function viaProxy(port, raw) {
  return new Promise((resolve) => {
    const s = net.connect(port, "127.0.0.1", () => s.write(raw));
    let buf = "";
    s.on("data", (d) => {
      buf += d.toString("latin1");
      if (buf.includes("\r\n")) {
        s.destroy();
        resolve(buf.split("\r\n")[0]);
      }
    });
    s.on("error", () => resolve(buf.split("\r\n")[0] || "error"));
    s.on("close", () => resolve(buf.split("\r\n")[0] || "closed"));
  });
}

test("the guard proxy refuses private targets, odd ports and the rebinding pattern before connecting", async () => {
  const lookup = fakeLookup({ "rebind.example": ["93.184.215.14", "192.168.0.1"], "inside.example": ["10.0.0.5"] });
  const p = await G.startProxy({ lookup });
  try {
    const cases = [
      "CONNECT 127.0.0.1:443 HTTP/1.1\r\nHost: 127.0.0.1:443\r\n\r\n",
      "CONNECT [::1]:443 HTTP/1.1\r\n\r\n",
      "CONNECT 169.254.169.254:80 HTTP/1.1\r\n\r\n",
      "CONNECT localhost:443 HTTP/1.1\r\n\r\n",
      "CONNECT inside.example:443 HTTP/1.1\r\n\r\n",
      "CONNECT rebind.example:443 HTTP/1.1\r\n\r\n",
      "CONNECT example.org:22 HTTP/1.1\r\n\r\n",
      "GET http://127.0.0.1:" + p.port + "/ HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",
      "GET http://inside.example/ HTTP/1.1\r\nHost: inside.example\r\n\r\n",
      "GET ftp://example.org/ HTTP/1.1\r\n\r\n",
    ];
    for (const raw of cases) assert.match(await viaProxy(p.port, raw), /^HTTP\/1\.1 (403|400)/, raw.split("\r\n")[0]);
    assert.ok(p.stats.refused.private >= 6, JSON.stringify(p.stats.refused));
    assert.ok(p.stats.refused.port >= 1);
  } finally {
    p.close();
  }
});

test("the guard proxy caps the requests of one page", async () => {
  const p = await G.startProxy({ lookup: fakeLookup({}), maxRequests: 2 });
  try {
    for (let i = 0; i < 3; i++) await viaProxy(p.port, "CONNECT nowhere.example:443 HTTP/1.1\r\n\r\n");
    assert.equal(p.stats.refused.limit, 1);
  } finally {
    p.close();
  }
});

test("a public target is tunnelled to the address that was checked (never asked again)", async () => {
  // an « origin » on loopback stands for a public site: the resolver says public, the proxy connects to the address
  // the resolver gave, which the test then redirects to loopback (connectAny is the only place that dials)
  const origin = http.createServer((req, res) => res.end("hello " + req.headers.host));
  await new Promise((r) => origin.listen(0, "127.0.0.1", r));
  const calls = [];
  const lookup = (host, opts, cb) => {
    calls.push(host);
    cb(null, [{ address: "93.184.215.14", family: 4 }]);
  };
  const realConnect = net.connect;
  const dialled = [];
  net.connect = (o, ...rest) => {
    if (o && o.host === "93.184.215.14") {
      dialled.push(o.host + ":" + o.port);
      return realConnect({ ...o, host: "127.0.0.1", port: origin.address().port }, ...rest);
    }
    return realConnect(o, ...rest);
  };
  const p = await G.startProxy({ lookup });
  try {
    const body = await new Promise((resolve, reject) => {
      const req = http.request(
        { host: "127.0.0.1", port: p.port, method: "GET", path: "http://site.example/x", headers: { Host: "site.example" } },
        (res) => {
          let b = "";
          res.on("data", (d) => (b += d));
          res.on("end", () => resolve(b));
        },
      );
      req.on("error", reject);
      req.end();
    });
    assert.equal(body, "hello site.example");
    assert.deepEqual(calls, ["site.example"]); // resolved once, here
    assert.deepEqual(dialled, ["93.184.215.14:80"]); // and that address dialled
  } finally {
    net.connect = realConnect;
    p.close();
    origin.close();
  }
});

test("the step card's data: a page read in the browser, its thumbnail checked", () => {
  const jpeg = "data:image/jpeg;base64," + "A".repeat(40);
  const step = { tool: "read_page", info: { browser: { url: "https://odre.opendatasoft.com/explore/", site: "opendatasoft.com",
    title: "Explore", thumb: jpeg, consent: "refused" } } }; // prettier-ignore
  const b = browserRead(step);
  assert.equal(b.site, "opendatasoft.com");
  assert.equal(b.thumb, "A".repeat(40));
  assert.equal(b.consent, true);
  assert.equal(browserRead({ tool: "web_search", info: { browser: {} } }), null);
  assert.equal(browserRead({ tool: "read_page", info: {} }), null);
  // never an address to load, never a script: only a JPEG in base64, only an http(s) link
  const bad = browserRead({ tool: "read_page", info: { browser: { url: "javascript:alert(1)", thumb: "https://x.example/a.jpg" } } });
  assert.equal(bad.thumb, "");
  assert.equal(bad.url, "");
  assert.equal(browserRead({ tool: "read_page", info: { browser: { thumb: "data:image/svg+xml;base64,AAAAAAAAAAAAAAAAAAAA" } } }).thumb, "");
});

test("the card's words exist in both languages", () => {
  for (const lang of ["fr", "en"]) {
    for (const k of ["steps.browser", "steps.browser.short", "steps.browser.source", "steps.browser.alt", "steps.browser.consent"]) {
      assert.ok(STRINGS[lang][k], `${lang} ${k}`);
    }
  }
  assert.equal(STRINGS.fr["steps.browser"], "Page lue dans un navigateur");
});

test("the page's extraction refuses consent by REFUSING, never by accepting", () => {
  const E = require("../../deploy/browser/extract.cjs");
  const banner = (labels) => {
    const clicked = [];
    const nodes = labels.map((label) => ({
      innerText: label,
      getAttribute: () => null,
      getBoundingClientRect: () => ({ width: 80, height: 30 }),
      click: () => clicked.push(label),
    }));
    globalThis.document = { querySelectorAll: () => nodes };
    try {
      return { said: E.refuseConsent(), clicked };
    } finally {
      delete globalThis.document;
    }
  };
  let got = banner(["Tout accepter", "Paramétrer", "Tout refuser"]);
  assert.deepEqual(got.clicked, ["Tout refuser"]);
  got = banner(["Accept all", "Manage options", "Reject all"]);
  assert.deepEqual(got.clicked, ["Reject all"]);
  got = banner(["Accept all", "J'accepte", "Continuer"]); // no way to refuse: nothing is clicked
  assert.deepEqual(got.clicked, []);
  assert.equal(got.said, "");
});
