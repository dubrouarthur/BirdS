"""OVHcloud client for the Bird S retrain: AI Training jobs, AI Deploy apps, Object Storage (S3), prices, budget.

Standard library only (the launchers run from a bare checkout). Three ways to authenticate, read from the
environment only, never from a file in the repository, never printed:

- ``OVH_AUTH=oauth2``: an OVH service account. ``POST https://www.ovh.com/auth/oauth2/token``
  (``grant_type=client_credentials``, ``scope=all``) with HTTP Basic ``OVH_CLIENT_ID`` / ``OVH_CLIENT_SECRET``, then
  ``Authorization: Bearer`` on ``https://eu.api.ovh.com/1.0``. In the Claude session the proxy injects the client id
  and secret: leave both unset and the placeholder ``proxy-injected`` is sent.
- ``OVH_AUTH=classic``: ``OVH_APPLICATION_KEY`` / ``OVH_APPLICATION_SECRET`` / ``OVH_CONSUMER_KEY``, each call signed
  (``X-Ovh-Signature: "$1$" + sha1(AS+CK+METHOD+URL+BODY+TS)``, the server time from ``/auth/time``).
- ``OVH_AUTH=token``: an AI token (``OVH_AI_TOKEN``, role ``ai_training_operator``) as a Bearer on the regional AI
  API ``https://gra.ai.cloud.ovh.net`` (``/v1/job``, ``/v1/app``). Fits a static header injected by a proxy.

Without ``OVH_AUTH`` the mode is ``token`` when ``OVH_AI_TOKEN`` is set, ``classic`` when the three keys are, else
``oauth2``. Every request can be shown instead of sent (``dry_run``): secrets are replaced by ``«redacted»``.

Field names of the job and app bodies (``JobSpecInput``, ``AppSpecInput``, ``Volume``, ``DataStore``) are those of
the API schema ``https://eu.api.ovh.com/1.0/cloud.json`` read on 03/12/2026. Prices are read live from the public
catalogue (``/order/catalog/public/cloud?ovhSubsidiary=FR``, euros excl. VAT, per minute); ``PRICES_SNAPSHOT`` is
that catalogue as read on 03/12/2026, used only when the live read fails.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

OVH_API = "https://eu.api.ovh.com/1.0"
AI_API = "https://gra.ai.cloud.ovh.net"
OAUTH_URL = "https://www.ovh.com/auth/oauth2/token"
CATALOG_URL = OVH_API + "/order/catalog/public/cloud?ovhSubsidiary=FR"
S3_ENDPOINT = "https://s3.gra.io.cloud.ovh.net"
S3_REGION = "gra"
REGION = "GRA"
PLACEHOLDER = "proxy-injected"
REDACTED = "«redacted»"
SECRET_ENV = ("OVH_AI_TOKEN", "OVH_APPLICATION_KEY", "OVH_APPLICATION_SECRET", "OVH_CONSUMER_KEY", "OVH_CLIENT_ID",
              "OVH_CLIENT_SECRET", "OVH_AI_ENDPOINTS_TOKEN", "HF_TOKEN", "BIRD_S3_ACCESS", "BIRD_S3_SECRET")  # fmt: skip
SECRET_HEADERS = {"authorization", "x-ovh-application", "x-ovh-consumer", "x-ovh-signature", "x-amz-security-token"}
SECRET_KEYS = {"access", "secret", "secretkey", "accesskey", "access_token", "token", "password", "value_secret"}

# AI Training, euros excl. VAT per hour, from the public FR catalogue read on 03/12/2026 (per-minute price × 60):
# fallback only, ``prices()`` reads the live catalogue first.
PRICES_SNAPSHOT = {
    "h100-1-gpu": 3.10,
    "a100-1-gpu": 3.00,
    "l40s-1-gpu": 1.55,
    "a10-1-gpu": 0.90,
    "l4-1-gpu": 0.83,
    "ai1-1-gpu": 1.926,
    "h200-4-gpu": 23.12,
    "ai1-1-cpu": 0.033,
}
# AI Endpoints, euros excl. VAT per million tokens (input, output), same catalogue and date
ENDPOINT_PRICES_SNAPSHOT = {
    "gpt-oss-120b": (0.08, 0.40),
    "gpt-oss-20b": (0.04, 0.15),
    "Mistral-Small-3.2-24B-Instruct-2506": (0.09, 0.28),
}


class OvhError(RuntimeError):
    pass


def secrets_in_env(env=None) -> set[str]:
    e = os.environ if env is None else env
    return {v for k in SECRET_ENV if (v := (e.get(k) or "").strip()) and v != PLACEHOLDER and len(v) >= 6}


def redact(obj, secrets: set[str] | None = None):
    """A copy with every secret replaced, whatever the nesting (headers, env lists, bodies, URLs)."""
    secrets = secrets_in_env() if secrets is None else secrets
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            lk = str(k).lower()
            if lk in SECRET_HEADERS or k in SECRET_ENV or lk in SECRET_KEYS:
                out[k] = REDACTED
            elif lk == "envvars" and isinstance(v, list):
                out[k] = [{**x, "value": REDACTED} if _secret_name(x.get("name", "")) else redact(x, secrets) for x in v]
            else:
                out[k] = redact(v, secrets)
        return out
    if isinstance(obj, list):
        return [redact(v, secrets) for v in obj]
    if isinstance(obj, str):
        for s in secrets:
            obj = obj.replace(s, REDACTED)
        return obj
    return obj


def _secret_name(name: str) -> bool:
    n = name.upper()
    return n in SECRET_ENV or any(w in n for w in ("TOKEN", "SECRET", "PASSWORD", "KEY"))


def signature(app_secret: str, consumer_key: str, method: str, url: str, body: str, ts: str) -> str:
    """OVH classic API signature: « $1$ » + SHA1 of the six fields joined by « + »."""
    raw = "+".join([app_secret, consumer_key, method.upper(), url, body, ts])
    return "$1$" + hashlib.sha1(raw.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ transport
def http(method: str, url: str, headers: dict | None = None, data: bytes | None = None, timeout: float = 60.0):
    """(status, headers, body bytes). Never raises on an HTTP status; raises OvhError when the host is unreachable."""
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise OvhError(f"{method} {urllib.parse.urlsplit(url).netloc}: unreachable ({type(e).__name__})") from None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # the caller follows redirects itself (see ``open_stream``)
        return None


def open_stream(url: str, headers: dict | None = None, timeout: float = 120.0, hops: int = 5):
    """``(status, headers, response)`` of a GET whose body is left unread (``response.read(n)``), for files too
    large for memory. Redirects are followed by hand so that ``Authorization`` is sent to the first host only: a
    registry answers with a signed CDN address, and a token must never reach that other host."""
    opener = urllib.request.build_opener(_NoRedirect)
    first = urllib.parse.urlsplit(url).netloc
    h = dict(headers or {})
    for _ in range(hops + 1):
        if urllib.parse.urlsplit(url).netloc != first:
            h = {k: v for k, v in h.items() if k.lower() not in ("authorization", "cookie")}
        try:
            r = opener.open(urllib.request.Request(url, headers=h, method="GET"), timeout=timeout)
            return r.status, dict(r.headers), r
        except urllib.error.HTTPError as e:
            loc = (e.headers or {}).get("Location")
            if e.code in (301, 302, 303, 307, 308) and loc:
                url = urllib.parse.urljoin(url, loc)
                continue
            return e.code, dict(e.headers or {}), e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise OvhError(f"GET {urllib.parse.urlsplit(url).netloc}: unreachable ({type(e).__name__})") from None
    raise OvhError(f"GET {first}: too many redirects")


def read_exact(read, n: int) -> bytes:
    """Up to ``n`` bytes from a ``read(k)`` that may return less than asked (an HTTP body); short only at the end."""
    buf = bytearray()
    while len(buf) < n:
        chunk = read(n - len(buf))
        if not chunk:
            break
        buf += chunk
    return bytes(buf)


@dataclass
class Auth:
    mode: str  # oauth2 | classic | token
    env: dict = field(default_factory=dict, repr=False)
    _bearer: str | None = field(default=None, repr=False)
    _bearer_until: float = 0.0
    _skew: int | None = None

    @classmethod
    def from_env(cls, env=None) -> Auth:
        e = dict(os.environ if env is None else env)
        mode = (e.get("OVH_AUTH") or "").strip().lower()
        if not mode:
            if e.get("OVH_AI_TOKEN"):
                mode = "token"
            elif all(e.get(k) for k in ("OVH_APPLICATION_KEY", "OVH_APPLICATION_SECRET", "OVH_CONSUMER_KEY")):
                mode = "classic"
            else:
                mode = "oauth2"
        if mode not in ("oauth2", "classic", "token"):
            raise OvhError(f"OVH_AUTH={mode}: expected oauth2, classic or token")
        return cls(mode, e)

    @property
    def base(self) -> str:
        return AI_API if self.mode == "token" else OVH_API

    def path(self, project: str, rel: str) -> str:
        """``ai/job`` → ``/cloud/project/<id>/ai/job`` (OVH API) or ``/v1/job`` (AI API, token mode)."""
        rel = rel.strip("/")
        if self.mode == "token":
            if not rel.startswith("ai/"):
                raise OvhError(f"{rel}: the AI token only reaches the AI API (jobs, apps); use OVH_AUTH=oauth2")
            return "/v1/" + rel[3:]
        return f"/cloud/project/{project}" + (f"/{rel}" if rel else "")

    def headers(self, method: str, url: str, body: str, dry_run: bool = False) -> dict:
        h = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.mode == "token":
            h["Authorization"] = "Bearer " + (self.env.get("OVH_AI_TOKEN") or "")
        elif self.mode == "oauth2":
            h["Authorization"] = "Bearer " + (REDACTED if dry_run else self.bearer())
        else:
            ak, as_, ck = (self.env.get(k, "") for k in ("OVH_APPLICATION_KEY", "OVH_APPLICATION_SECRET",
                                                        "OVH_CONSUMER_KEY"))  # fmt: skip
            ts = str(int(time.time()) + (0 if dry_run else self.skew()))
            h.update({"X-Ovh-Application": ak, "X-Ovh-Consumer": ck, "X-Ovh-Timestamp": ts,
                      "X-Ovh-Signature": signature(as_, ck, method, url, body, ts)})  # fmt: skip
        return h

    def bearer(self) -> str:
        if self._bearer and time.time() < self._bearer_until:
            return self._bearer
        cid = self.env.get("OVH_CLIENT_ID") or PLACEHOLDER
        csec = self.env.get("OVH_CLIENT_SECRET") or PLACEHOLDER
        basic = base64.b64encode(f"{cid}:{csec}".encode()).decode()
        data = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": "all"}).encode()
        st, _, body = http("POST", OAUTH_URL, {"Authorization": "Basic " + basic,
                                                "Content-Type": "application/x-www-form-urlencoded"}, data)  # fmt: skip
        if st != 200:
            raise OvhError(f"OAuth2 token refused (HTTP {st})")
        tok = json.loads(body)
        self._bearer = tok["access_token"]
        self._bearer_until = time.time() + int(tok.get("expires_in", 3600)) - 120
        return self._bearer

    def skew(self) -> int:
        if self._skew is None:
            st, _, body = http("GET", OVH_API + "/auth/time")
            self._skew = int(json.loads(body)) - int(time.time()) if st == 200 else 0
        return self._skew


class Client:
    """OVH API calls for one Public Cloud project. ``dry_run``: each request is printed (secrets redacted) and a
    placeholder is returned; nothing is sent (the OAuth2 token is not even fetched)."""

    def __init__(self, project: str, auth: Auth | None = None, dry_run: bool = False, out=print):
        self.project, self.auth, self.dry_run, self.out = project, auth or Auth.from_env(), dry_run, out
        self.sent: list[dict] = []

    def request(self, method: str, rel: str, body=None, query: dict | None = None) -> dict:
        url = self.auth.base + self.auth.path(self.project, rel)
        if query:
            url += "?" + urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
        text = json.dumps(body, separators=(",", ":"), ensure_ascii=False) if body is not None else ""
        headers = self.auth.headers(method, url, text, dry_run=self.dry_run)
        req = {"method": method, "url": url, "headers": headers, "body": body}
        return req

    def get_abs(self, path: str):
        """``(status, parsed body)`` of a GET outside the project (``/auth/details``, ``/cloud/project``): read-only
        account facts for diagnostics. Never raises on a status; not available with an AI token."""
        if self.auth.mode == "token":
            raise OvhError(f"{path}: the AI token only reaches the AI API; use OVH_AUTH=oauth2")
        url = OVH_API + "/" + path.strip("/")
        st, _, raw = http("GET", url, self.auth.headers("GET", url, ""))
        try:
            return st, json.loads(raw) if raw else None
        except ValueError:
            return st, None

    def call(self, method: str, rel: str, body=None, query: dict | None = None):
        req = self.request(method, rel, body, query)
        self.sent.append(redact(req))
        if self.dry_run:
            self.out(json.dumps(redact(req), ensure_ascii=False, indent=2))
            return {"id": "<dry-run>", "status": {"state": "DRY_RUN"}}
        data = json.dumps(req["body"], separators=(",", ":"), ensure_ascii=False).encode() if body is not None else None
        st, _, raw = http(method, req["url"], req["headers"], data)
        if st >= 300:
            raise OvhError(f"{method} {rel}: HTTP {st}: {redact(raw.decode('utf-8', 'replace'))[:400]}")
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return raw.decode("utf-8", "replace")


# ------------------------------------------------------------------ specs
def volume(container: str, mount: str, permission: str = "RO", alias: str = "GRA", prefix: str | None = None,
           cache: bool = False) -> dict:  # fmt: skip
    if permission not in ("RO", "RW", "RWD"):
        raise ValueError(permission)
    ds = {"alias": alias, "container": container}
    if prefix:
        ds["prefix"] = prefix
    return {"dataStore": ds, "mountPath": mount, "permission": permission, "cache": cache}


def job_spec(name: str, image: str, command: list[str], flavor: str, count: int, timeout_s: int,
             volumes: list[dict] = (), env: dict | None = None, labels: dict | None = None) -> dict:  # fmt: skip
    """A ``JobSpecInput`` body. ``timeout`` is mandatory here: it caps the bill (the job stops, TIMEOUT)."""
    if timeout_s <= 0:
        raise ValueError("a job without a timeout is refused: it is the hard cost cap")
    gpu = not flavor.endswith("-cpu")
    res = {"flavor": flavor, ("gpu" if gpu else "cpu"): count}
    return {
        "name": name,
        "image": image,
        "region": REGION,
        "command": list(command),
        "resources": res,
        "envVars": [{"name": k, "value": str(v)} for k, v in (env or {}).items()],
        "volumes": list(volumes),
        "labels": {"project": "birds", **(labels or {})},
        "timeout": int(timeout_s),
        "timeoutAutoRestart": False,
        "shutdown": "Stop",
        "unsecureHttp": False,
    }


# ------------------------------------------------------------------ prices and budget
def prices(fetch: bool = True) -> tuple[dict, str]:
    """({flavor: € per hour excl. VAT}, source). The live public catalogue first, else the dated snapshot."""
    if fetch:
        try:
            st, _, raw = http("GET", CATALOG_URL, timeout=30)
            if st == 200:
                out = {}
                for p in json.loads(raw).get("addons", []):
                    code = p.get("planCode", "")
                    if code.startswith("ai-training.") and code.endswith(".minute.consumption"):
                        flavor = code[len("ai-training."):-len(".minute.consumption")]
                        per_min = (p.get("pricings") or [{}])[0].get("price", 0) / 1e8
                        if per_min:
                            out[flavor] = round(per_min * 60, 4)
                if out:
                    return out, "catalogue OVHcloud FR (live)"
        except (OvhError, ValueError, KeyError):
            pass
    return dict(PRICES_SNAPSHOT), "catalogue OVHcloud FR lu le 03/12/2026 (instantané)"


def job_cost(price_h: float, count: int, timeout_s: int, flavor: str = "") -> float:
    """Worst case of a job: billed per started minute from PENDING until it stops, at most ``timeout`` (+ 15 min of
    queue and data sync). The CPU price is per vCore; a GPU flavor's price is per GPU."""
    minutes = timeout_s / 60 + 15
    return round(price_h / 60 * count * minutes, 2)


class Ledger:
    """Every job and app this checkout submitted, with its worst-case cost. The budget guard sums them."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(x) for x in self.path.read_text("utf-8").splitlines() if x.strip()]

    def committed(self) -> float:
        return round(sum(e.get("max_cost", 0) for e in self.entries() if not e.get("dry_run")), 2)

    def check(self, cost: float, budget: float) -> None:
        if self.committed() + cost > budget + 1e-9:
            raise OvhError(f"budget: {self.committed():.2f} € déjà engagés + {cost:.2f} € pour ce lancement > plafond "
                           f"{budget:.2f} € (réduire --hours ou --budget-eur)")  # fmt: skip

    def add(self, entry: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), **entry},
                               ensure_ascii=False) + "\n")  # fmt: skip


# ------------------------------------------------------------------ S3 (SigV4, standard library)
def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


class S3:
    """Minimal S3 client (AWS Signature V4) for OVHcloud Object Storage: create bucket, put, get, list."""

    def __init__(self, access: str, secret: str, endpoint: str = S3_ENDPOINT, region: str = S3_REGION,
                 dry_run: bool = False, out=print):  # fmt: skip
        self.access, self.secret, self.endpoint, self.region = access, secret, endpoint.rstrip("/"), region
        self.dry_run, self.out = dry_run, out

    @classmethod
    def from_file(cls, path: Path, **kw) -> S3:
        p = Path(path)
        if not p.exists():
            raise OvhError(f"{p}: no S3 credentials (run: ovh_pipeline.py s3-creds)")
        d = json.loads(p.read_text("utf-8"))
        return cls(d["access"], d["secret"], d.get("endpoint", S3_ENDPOINT), d.get("region", S3_REGION), **kw)

    def sign(self, method: str, bucket: str, key: str = "", query: dict | None = None, payload_hash: str = "",
             now: dt.datetime | None = None) -> tuple[str, dict]:  # fmt: skip
        now = now or dt.datetime.now(dt.UTC)
        amz, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
        host = urllib.parse.urlsplit(self.endpoint).netloc
        path = "/" + bucket + ("/" + urllib.parse.quote(key, safe="/~") if key else "")
        q = "&".join(f"{urllib.parse.quote(k, safe='~')}={urllib.parse.quote(str(v), safe='~')}"
                     for k, v in sorted((query or {}).items()))  # fmt: skip
        payload_hash = payload_hash or hashlib.sha256(b"").hexdigest()
        headers = {"host": host, "x-amz-content-sha256": payload_hash, "x-amz-date": amz}
        signed = ";".join(sorted(headers))
        canon = "\n".join([method, path, q, "".join(f"{k}:{headers[k]}\n" for k in sorted(headers)), signed,
                           payload_hash])  # fmt: skip
        scope = f"{day}/{self.region}/s3/aws4_request"
        sts = "\n".join(["AWS4-HMAC-SHA256", amz, scope, hashlib.sha256(canon.encode()).hexdigest()])
        k = _hmac(_hmac(_hmac(_hmac(("AWS4" + self.secret).encode(), day), self.region), "s3"), "aws4_request")
        sig = hmac.new(k, sts.encode(), hashlib.sha256).hexdigest()
        headers["Authorization"] = (f"AWS4-HMAC-SHA256 Credential={self.access}/{scope}, SignedHeaders={signed}, "
                                    f"Signature={sig}")  # fmt: skip
        url = self.endpoint + path + ("?" + q if q else "")
        return url, {k: v for k, v in headers.items() if k != "host"}

    def _do(self, method, bucket, key="", query=None, data: bytes | None = None, ok=(200, 204)):
        ph = hashlib.sha256(data or b"").hexdigest()
        url, headers = self.sign(method, bucket, key, query, ph)
        if self.dry_run:
            self.out(json.dumps(redact({"method": method, "url": url, "headers": headers,
                                        "bytes": len(data or b"")}), ensure_ascii=False))  # fmt: skip
            return b""
        st, _, raw = http(method, url, headers, data, timeout=600)
        if st not in ok:
            raise OvhError(f"S3 {method} {bucket}/{key}: HTTP {st}: {raw[:300].decode('utf-8', 'replace')}")
        return raw

    def ensure_bucket(self, bucket: str) -> None:
        if self.dry_run:
            self._do("PUT", bucket)
            return
        url, headers = self.sign("HEAD", bucket)
        st, _, _ = http("HEAD", url, headers)
        if st == 404:
            self._do("PUT", bucket, ok=(200,))
        elif st >= 300:
            raise OvhError(f"S3 HEAD {bucket}: HTTP {st}")

    def put(self, bucket: str, key: str, data: bytes) -> None:
        self._do("PUT", bucket, key, data=data, ok=(200,))

    def put_file(self, bucket: str, key: str, path: Path, part_mb: int = 256) -> None:
        """One PUT up to ``part_mb``, multipart above (so a 2 GB dataset never sits twice in memory)."""
        path = Path(path)
        with path.open("rb") as f:
            self.put_stream(bucket, key, f.read, path.stat().st_size, part_mb)

    def put_stream(self, bucket: str, key: str, read, size: int, part_mb: int = 256) -> None:
        """Upload ``size`` bytes pulled from ``read(n)`` (a file, an HTTP body): one PUT up to ``part_mb``, multipart
        above, one part in memory at a time. A body shorter or longer than ``size`` is an error and the multipart
        upload is aborted: a truncated checkpoint must never look complete."""
        part = part_mb << 20
        if self.dry_run:
            self.out(json.dumps({"upload": f"{bucket}/{key}", "bytes": size, "parts": max(1, -(-size // part))}))
            return
        if size <= part:
            data = read_exact(read, size + 1)
            if len(data) != size:
                raise OvhError(f"S3 {key}: {len(data)} bytes read, {size} expected")
            self.put(bucket, key, data)
            return
        raw = self._do("POST", bucket, key, {"uploads": ""}, ok=(200,))
        upload = raw.decode().split("<UploadId>")[1].split("</UploadId>")[0]
        etags, done = [], 0
        try:
            while chunk := read_exact(read, part):
                n = len(etags) + 1
                done += len(chunk)
                if done > size:
                    raise OvhError(f"S3 {key}: more than the {size} bytes expected")
                ph = hashlib.sha256(chunk).hexdigest()
                url, headers = self.sign("PUT", bucket, key, {"partNumber": n, "uploadId": upload}, ph)
                st, h, _ = http("PUT", url, headers, chunk, timeout=1800)
                if st != 200:
                    raise OvhError(f"S3 part {n} of {key}: HTTP {st}")
                etags.append((n, {k.lower(): v for k, v in h.items()}.get("etag", "")))
            if done != size:
                raise OvhError(f"S3 {key}: {done} bytes read, {size} expected")
        except BaseException:
            try:
                self._do("DELETE", bucket, key, {"uploadId": upload}, ok=(200, 204, 404))
            except OvhError:
                pass
            raise
        xml = "<CompleteMultipartUpload>" + "".join(
            f"<Part><PartNumber>{n}</PartNumber><ETag>{e}</ETag></Part>" for n, e in etags) + "</CompleteMultipartUpload>"
        self._do("POST", bucket, key, {"uploadId": upload}, data=xml.encode(), ok=(200,))

    def get(self, bucket: str, key: str) -> bytes:
        return self._do("GET", bucket, key, ok=(200,))

    def list(self, bucket: str, prefix: str = "") -> list[tuple[str, int]]:
        out, token = [], None
        while True:
            q = {"list-type": "2", "prefix": prefix}
            if token:
                q["continuation-token"] = token
            raw = self._do("GET", bucket, "", q, ok=(200,)).decode("utf-8", "replace")
            if not raw:
                return out
            for blk in raw.split("<Contents>")[1:]:
                k = blk.split("<Key>")[1].split("</Key>")[0]
                s = int(blk.split("<Size>")[1].split("</Size>")[0])
                out.append((k, s))
            if "<IsTruncated>true</IsTruncated>" not in raw:
                return out
            token = raw.split("<NextContinuationToken>")[1].split("</NextContinuationToken>")[0]
