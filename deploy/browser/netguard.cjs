// Bird Browser's network guard (docs/BROWSER.md « Modèle de sécurité »): every connection Chromium opens goes through
// a forward proxy that this file runs on 127.0.0.1, one proxy per page read. The proxy is where the SSRF rules live,
// for the page AND every subrequest, every redirect hop and every WebSocket, because Chromium sends them all to it:
//   - only http and https, only ports 80 and 443;
//   - a host name is resolved HERE, every address it resolves to must be public (no loopback, private, link-local,
//     CGNAT, metadata, multicast, reserved, documentation range; IPv4 hidden in IPv6 forms is unwrapped), and the
//     connection goes to the address that was checked: a second DNS answer (rebinding) is never asked for;
//   - names that only mean something inside a network (localhost, metadata, *.internal, *.local) are refused before
//     any lookup;
//   - per page: at most MAX_REQUESTS connections and MAX_BYTES received, then everything is refused.
// Pure Node.js (no dependency), so node --test runs it (tests/js/browser_netguard.test.mjs).
"use strict";
const dns = require("dns");
const http = require("http");
const net = require("net");

const PORTS = new Set([80, 443]);
const LOCAL_NAMES = /^(?:localhost|metadata|instance-data|metadata\.google\.internal|metadata\.azure\.internal)$/i;
const LOCAL_SUFFIX = /\.(?:localhost|local|internal|intranet|lan|home|corp|localdomain|home\.arpa|railway\.internal)$/i;

// ---------------------------------------------------------------- addresses

/** IPv4 dotted quad -> 32-bit number, or null. */
function v4num(s) {
  const p = String(s).split(".");
  if (p.length !== 4) return null;
  let n = 0;
  for (const x of p) {
    if (!/^\d{1,3}$/.test(x) || Number(x) > 255) return null;
    n = n * 256 + Number(x);
  }
  return n;
}

const V4_BLOCKED = [
  ["0.0.0.0", 8], ["10.0.0.0", 8], ["100.64.0.0", 10], ["127.0.0.0", 8], ["169.254.0.0", 16], ["172.16.0.0", 12],
  ["192.0.0.0", 24], ["192.0.2.0", 24], ["192.31.196.0", 24], ["192.52.193.0", 24], ["192.88.99.0", 24],
  ["192.168.0.0", 16], ["192.175.48.0", 24], ["198.18.0.0", 15], ["198.51.100.0", 24], ["203.0.113.0", 24],
  ["224.0.0.0", 4], ["240.0.0.0", 4],
].map(([a, bits]) => [v4num(a), bits]); // prettier-ignore

function v4public(n) {
  for (const [base, bits] of V4_BLOCKED) {
    const size = 2 ** (32 - bits);
    if (n >= base && n < base + size) return false;
  }
  return true;
}

/** IPv6 text (with an embedded IPv4 tail, a zone) -> BigInt, or null. */
function v6num(s) {
  let t = String(s).split("%")[0].toLowerCase();
  if (t.startsWith("[") && t.endsWith("]")) t = t.slice(1, -1);
  const tail = t.match(/^(.*:)(\d+\.\d+\.\d+\.\d+)$/);
  if (tail) {
    const n = v4num(tail[2]);
    if (n === null) return null;
    t = tail[1] + ((n >>> 16) & 0xffff).toString(16) + ":" + (n & 0xffff).toString(16);
  }
  const halves = t.split("::");
  if (halves.length > 2) return null;
  const head = halves[0] ? halves[0].split(":") : [];
  const rest = halves.length === 2 && halves[1] ? halves[1].split(":") : [];
  const missing = 8 - head.length - rest.length;
  if ((halves.length === 1 && missing !== 0) || missing < 0) return null;
  const groups = [...head, ...Array(halves.length === 2 ? missing : 0).fill("0"), ...rest];
  if (groups.length !== 8) return null;
  let n = 0n;
  for (const g of groups) {
    if (!/^[0-9a-f]{1,4}$/.test(g)) return null;
    n = (n << 16n) | BigInt(parseInt(g, 16));
  }
  return n;
}

const inV6 = (n, prefix, bits) => n >> BigInt(128 - bits) === v6num(prefix) >> BigInt(128 - bits);

/** True only for an address a public web site can have: IPv4 or IPv6, every embedded IPv4 form unwrapped. */
function ipIsPublic(addr) {
  const kind = net.isIP(String(addr).split("%")[0].replace(/^\[|\]$/g, ""));
  if (kind === 4) return v4public(v4num(addr));
  if (kind !== 6) return false;
  const n = v6num(addr);
  if (n === null) return false;
  const low32 = Number(n & 0xffffffffn);
  if (n >> 32n === 0xffffn) return v4public(low32); // ::ffff:a.b.c.d (mapped)
  if (n >> 32n === 0n) return false; // ::, ::1, ::a.b.c.d (compatible, deprecated)
  if (inV6(n, "64:ff9b::", 96)) return v4public(low32); // NAT64: the IPv4 it stands for
  if (inV6(n, "2002::", 16)) return v4public(Number((n >> 80n) & 0xffffffffn)); // 6to4: the IPv4 inside
  const blocked = [
    ["64:ff9b:1::", 48], ["100::", 64], ["2001::", 32], ["2001:2::", 48], ["2001:10::", 28], ["2001:20::", 28],
    ["2001:db8::", 32], ["3fff::", 20], ["5f00::", 16], ["fc00::", 7], ["fe80::", 10], ["fec0::", 10], ["ff00::", 8],
  ]; // prettier-ignore
  if (blocked.some(([p, bits]) => inV6(n, p, bits))) return false;
  return inV6(n, "2000::", 3); // global unicast only
}

// ---------------------------------------------------------------- URLs and hosts

class Refused extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

/** The host name as Chromium and Node's WHATWG parser see it (« 0x7f.1 » is already 127.0.0.1 there). */
function hostOf(u) {
  return u.hostname.replace(/^\[|\]$/g, "").replace(/\.$/, "").toLowerCase();
}

/** A URL the service may open at all (before any lookup): http(s), port 80/443, no credentials, no local name. */
function checkUrl(raw) {
  let u;
  try {
    u = new URL(String(raw));
  } catch {
    throw new Refused("bad_url", "invalid URL");
  }
  if (u.protocol !== "http:" && u.protocol !== "https:") throw new Refused("scheme", `scheme not allowed: ${u.protocol}`);
  if (u.username || u.password) throw new Refused("credentials", "URL with credentials");
  const port = u.port ? Number(u.port) : u.protocol === "https:" ? 443 : 80;
  checkHost(hostOf(u), port);
  return u;
}

/** A host:port the proxy may connect to, before any lookup. */
function checkHost(host, port) {
  if (!PORTS.has(Number(port))) throw new Refused("port", `port not allowed: ${port}`);
  if (!host) throw new Refused("bad_url", "URL without host");
  if (net.isIP(host)) {
    if (!ipIsPublic(host)) throw new Refused("private", "address not allowed (private, loopback, link-local or reserved)");
    return;
  }
  if (LOCAL_NAMES.test(host) || LOCAL_SUFFIX.test(host) || !host.includes(".")) {
    throw new Refused("private", `host not allowed: ${host.slice(0, 80)}`);
  }
}

/**
 * The public addresses ``host`` resolves to, all checked; refused when any is not public (a name that answers one
 * public and one private address is refused whole, as Bird's own guard does). ``lookup`` is dns.lookup's shape.
 */
function resolvePublic(host, lookup = dns.lookup) {
  if (net.isIP(host)) return Promise.resolve([host]);
  return new Promise((resolve, reject) => {
    lookup(host, { all: true, verbatim: true }, (err, list) => {
      if (err) return reject(new Refused("dns", `cannot resolve host: ${host.slice(0, 80)}`));
      const addrs = (list || []).map((a) => (typeof a === "string" ? a : a.address)).filter(Boolean);
      if (!addrs.length) return reject(new Refused("dns", `cannot resolve host: ${host.slice(0, 80)}`));
      if (!addrs.every(ipIsPublic)) {
        return reject(new Refused("private", `address not allowed (private, loopback, link-local or reserved): ${host.slice(0, 80)}`));
      }
      // IPv4 first: most hosts have no IPv6 route; within a family, the resolver's order
      resolve([...addrs.filter((a) => net.isIP(a) === 4), ...addrs.filter((a) => net.isIP(a) === 6)]);
    });
  });
}

// ---------------------------------------------------------------- the proxy

/** A TCP connection to the first address that answers (each was checked), within ``ms``. */
function connectAny(addrs, port, ms) {
  return new Promise((resolve, reject) => {
    let i = 0;
    const next = (lastErr) => {
      if (i >= Math.min(addrs.length, 4)) return reject(lastErr || new Refused("connect", "cannot connect"));
      const sock = net.connect({ host: addrs[i++], port, timeout: ms });
      const fail = (e) => {
        sock.destroy();
        next(e);
      };
      sock.once("connect", () => {
        sock.setTimeout(0);
        sock.removeListener("error", fail);
        sock.removeListener("timeout", onTimeout);
        resolve(sock);
      });
      const onTimeout = () => fail(new Refused("connect", "connect timeout"));
      sock.once("timeout", onTimeout);
      sock.once("error", fail);
    };
    next(null);
  });
}

/**
 * Development only (BROWSER_UPSTREAM_PROXY): a tunnel through an egress proxy that only speaks CONNECT. The host is
 * checked as above; when it cannot be resolved here (a sandbox whose proxy resolves names), the name is handed to
 * the upstream proxy, which then decides. Never set in production (docs/BROWSER.md).
 */
function connectUpstream(upstream, host, port, ms) {
  return new Promise((resolve, reject) => {
    const up = new URL(upstream);
    const sock = net.connect({ host: up.hostname, port: Number(up.port || 80), timeout: ms });
    const target = net.isIP(host) === 6 ? `[${host}]:${port}` : `${host}:${port}`;
    let buf = Buffer.alloc(0);
    const onData = (d) => {
      buf = Buffer.concat([buf, d]);
      const end = buf.indexOf("\r\n\r\n");
      if (end < 0) return buf.length > 16384 ? fail(new Refused("upstream", "upstream proxy answer too long")) : undefined;
      sock.removeListener("data", onData);
      const status = Number((buf.subarray(0, end).toString("latin1").match(/^HTTP\/1\.\d (\d{3})/) || [])[1]);
      if (status !== 200) return fail(new Refused("upstream", `upstream proxy refused (${status || "?"})`));
      sock.setTimeout(0);
      const rest = buf.subarray(end + 4);
      if (rest.length) sock.unshift(rest);
      resolve(sock);
    };
    const fail = (e) => {
      sock.destroy();
      reject(e);
    };
    sock.once("connect", () => sock.write(`CONNECT ${target} HTTP/1.1\r\nHost: ${target}\r\n\r\n`));
    sock.on("data", onData);
    sock.once("timeout", () => fail(new Refused("connect", "connect timeout")));
    sock.once("error", fail);
  });
}

/**
 * Start one guard proxy on 127.0.0.1 (an ephemeral port) for one page read. Options: ``lookup`` (dns.lookup's
 * shape), ``upstream`` (development only), ``maxBytes``, ``maxRequests``, ``connectMs``. Returns
 * {port, stats, close()}; ``stats`` counts requests, refusals by code, bytes received.
 */
function startProxy(opts = {}) {
  const lookup = opts.lookup || dns.lookup;
  const maxBytes = opts.maxBytes || 25_000_000;
  const maxRequests = opts.maxRequests || 400;
  const connectMs = opts.connectMs || 8000;
  const stats = { requests: 0, refused: {}, bytes: 0, over: false };
  const sockets = new Set();
  const refuse = (code) => {
    stats.refused[code] = (stats.refused[code] || 0) + 1;
  };

  async function open(host, port) {
    if (stats.over || stats.requests >= maxRequests || stats.bytes >= maxBytes) {
      stats.over = true;
      throw new Refused("limit", "page limit reached");
    }
    stats.requests++;
    checkHost(host, port);
    let addrs;
    try {
      addrs = await resolvePublic(host, lookup);
    } catch (e) {
      if (!(opts.upstream && e.code === "dns")) throw e;
      addrs = null; // development: the upstream proxy resolves (and filters) the name
    }
    // development: the upstream proxy is asked for the NAME (its allowlist is by name); the addresses were checked
    const sock = opts.upstream
      ? await connectUpstream(opts.upstream, host, port, connectMs)
      : await connectAny(addrs, port, connectMs);
    sockets.add(sock);
    sock.on("close", () => sockets.delete(sock));
    sock.on("data", (d) => {
      stats.bytes += d.length;
      if (stats.bytes > maxBytes) {
        stats.over = true;
        sock.destroy();
      }
    });
    return sock;
  }

  const server = http.createServer(async (req, res) => {
    // a plain http:// request (Chromium sends the absolute URL to its proxy)
    let u;
    try {
      u = new URL(req.url);
      if (u.protocol !== "http:") throw new Refused("scheme", "scheme not allowed");
    } catch (e) {
      refuse(e.code || "bad_url");
      res.writeHead(403).end();
      return;
    }
    const port = Number(u.port || 80);
    let sock;
    try {
      sock = await open(hostOf(u), port);
    } catch (e) {
      refuse(e.code || "connect");
      res.writeHead(e.code === "connect" || e.code === "upstream" ? 502 : 403).end();
      return;
    }
    const headers = { ...req.headers };
    for (const h of ["proxy-connection", "proxy-authorization", "connection", "keep-alive"]) delete headers[h];
    // a one-request agent whose only connection is the socket opened above (to the address that was checked)
    const agent = new http.Agent({ keepAlive: false, maxSockets: 1 });
    agent.createConnection = () => sock;
    const out = http.request(
      { method: req.method, path: u.pathname + u.search, headers, agent, host: "invalid.invalid", port },
      (up) => {
        res.writeHead(up.statusCode || 502, up.headers);
        up.pipe(res);
      },
    );
    out.on("error", (e) => {
      if (process.env.BROWSER_DEBUG) process.stderr.write("proxy http error: " + e.message + "\n");
      if (!res.headersSent) res.writeHead(502);
      res.end();
    });
    req.pipe(out);
  });

  server.on("connect", async (req, client, head) => {
    // https:// and wss:// (and any other tunnel): « CONNECT host:port »
    const m = String(req.url).match(/^\[?([^\]]+?)\]?:(\d{1,5})$/);
    if (!m) {
      refuse("bad_url");
      client.end("HTTP/1.1 400 Bad Request\r\n\r\n");
      return;
    }
    let sock;
    try {
      sock = await open(m[1].toLowerCase().replace(/\.$/, ""), Number(m[2]));
    } catch (e) {
      refuse(e.code || "connect");
      client.end(`HTTP/1.1 ${e.code === "connect" || e.code === "upstream" ? 502 : 403} Refused\r\n\r\n`);
      return;
    }
    sockets.add(client);
    client.on("close", () => sockets.delete(client));
    client.write("HTTP/1.1 200 Connection Established\r\n\r\n");
    if (head && head.length) sock.write(head);
    sock.pipe(client);
    client.pipe(sock);
    sock.on("error", () => client.destroy());
    client.on("error", () => sock.destroy());
  });
  server.on("clientError", (_e, s) => s.destroy());

  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => {
      resolve({
        port: server.address().port,
        stats,
        close() {
          for (const s of sockets) s.destroy();
          server.close();
        },
      });
    });
  });
}

module.exports = { ipIsPublic, checkUrl, checkHost, resolvePublic, startProxy, Refused, v6num };
