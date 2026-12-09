// The scientific grapher's grammar in the browser: the same whitelisted parser as the harness
// (birds/harness/plotmath.py), line for line, so that the card can re-sample a curve while one zooms, pans or edits
// a formula. Never eval, never new Function (the CSP forbids both): the text is tokenised, parsed by the same
// recursive-descent grammar into a tree of arrays (["bin", "+", a, b], the JSON of the harness's tuples) and that
// tree is walked with Math functions only. tests/test_plot_parity.py runs both sides on the same expressions.
//
// One addition, for formulas typed in the card only (`{ params: true }`): the free letters a b c d k m n p q are
// parameters (["param", "a"]), which the card turns into sliders. The harness's grammar has no parameters.
// Pure: no DOM, no I/O.

export const MAX_CHARS = 120;
export const MAX_NODES = 80;
export const MAX_DEPTH = 24;
export const MAX_NUMBER = 1e9;
export const PARAM_LETTERS = "abcdkmnpq";

/** An expression Bird does not draw. `code` names the reason (the card shows a sentence of its own for each). */
export class PlotError extends Error {
  constructor(message, code = "syntax", detail = "") {
    super(message);
    this.name = "PlotError";
    this.code = code;
    this.detail = detail;
  }
}

// ---------------------------------------------------------------- Python's math, error for error

const DOMAIN = { domain: true }; // thrown where Python raises ValueError, ZeroDivisionError or OverflowError

/** math.sin and friends: a NaN from a number, or an infinity from a finite number, is an error (CPython math_1). */
function m1(f) {
  return (x) => {
    const r = f(x);
    if ((Number.isNaN(r) && !Number.isNaN(x)) || (!Number.isFinite(r) && Number.isFinite(x))) throw DOMAIN;
    return r;
  };
}

function whole(f) {
  return (x) => {
    if (!Number.isFinite(x)) throw DOMAIN; // math.floor(inf) and math.floor(nan) raise
    return f(x) + 0; // Python returns an int: never −0
  };
}

export const FUNCS = {
  sin: m1(Math.sin),
  cos: m1(Math.cos),
  tan: m1(Math.tan),
  asin: m1(Math.asin),
  acos: m1(Math.acos),
  atan: m1(Math.atan),
  sinh: m1(Math.sinh),
  cosh: m1(Math.cosh),
  tanh: m1(Math.tanh),
  exp: m1(Math.exp),
  ln: m1(Math.log),
  log: m1(Math.log10),
  log10: m1(Math.log10),
  log2: m1(Math.log2),
  sqrt: m1(Math.sqrt),
  cbrt: (v) => {
    const r = Math.abs(v) ** (1 / 3);
    return v < 0 || Object.is(v, -0) ? -r : r;
  },
  abs: Math.abs,
  floor: whole(Math.floor),
  ceil: whole(Math.ceil),
  sign: (v) => (v > 0 ? 1 : 0) - (v < 0 ? 1 : 0),
};
export const ALIASES = {
  arcsin: "asin",
  arccos: "acos",
  arctan: "atan",
  sh: "sinh",
  ch: "cosh",
  th: "tanh",
  racine: "sqrt",
  rac: "sqrt",
  "√": "sqrt",
  "∛": "cbrt",
  lg: "log",
  sgn: "sign",
  tg: "tan",
};
export const CONSTS = { pi: Math.PI, π: Math.PI, e: Math.E, tau: 2 * Math.PI, τ: 2 * Math.PI };
export const VARS = { x: "x", t: "t", θ: "θ", theta: "θ", φ: "θ", phi: "θ" };
const NAMES = [
  ...new Set([...Object.keys(FUNCS), ...Object.keys(ALIASES), ...Object.keys(CONSTS), ...Object.keys(VARS)]),
].sort((a, b) => [...b].length - [...a].length);
const SUP_DIGITS = "⁰¹²³⁴⁵⁶⁷⁸⁹";
const SUP_RUN = /⁻?[⁰¹²³⁴⁵⁶⁷⁸⁹]+/g;

function supRun(m) {
  const neg = m[0] === "⁻";
  const n = [...m.slice(neg ? 1 : 0)].map((c) => SUP_DIGITS.indexOf(c)).join("");
  return neg ? `^(-${n})` : `^${n}`;
}

/** The expression in plain ASCII operators: « x² − 4x » → « x^2 - 4x », « 0,5x » → « 0.5x », « 2×x » → « 2*x ». */
export function normalise(text) {
  let s = String(text || "").normalize("NFC");
  for (const [a, b] of [["−", "-"], ["–", "-"], ["×", "*"], ["·", "*"], ["÷", "/"], ["**", "^"], ["⋅", "*"], ["∗", "*"]])
    s = s.replaceAll(a, b);
  s = s.replace(SUP_RUN, supRun).replaceAll("½", "(1/2)");
  s = s.replace(/(?<=\d),(?=\d)/g, "."); // a French decimal comma between two digits
  s = s.replace(/(?:(?<=\s)|^)[xtθ]\s*(?:↦|->|→)\s*/g, ""); // « x ↦ x² − 1 » is the function x² − 1
  return s.split(/\s+/).filter(Boolean).join(" ");
}

// ---------------------------------------------------------------- tokens

const TOKEN = /\s*(?:(\d+(?:\.\d*)?|\.\d+)|(log10|log2|[A-Za-zθπτφ√∛]+)|([-+*/^()|!,]))/y;

function tokens(text, opts) {
  const out = [];
  const s = text.trim();
  let i = 0;
  while (i < s.length) {
    TOKEN.lastIndex = i;
    const m = TOKEN.exec(s);
    if (!m || TOKEN.lastIndex === i)
      throw new PlotError(`unexpected character '${String.fromCodePoint(s.codePointAt(i))}'`, "char", String.fromCodePoint(s.codePointAt(i)));
    i = TOKEN.lastIndex;
    if (m[1] !== undefined) {
      const v = Number(m[1]);
      if (v > MAX_NUMBER) throw new PlotError("number too large", "number");
      out.push(["num", v]);
    } else if (m[2] !== undefined) out.push(...splitName(m[2], opts));
    else out.push(["op", m[3]]);
  }
  return out;
}

/** « sinx » → sin x, « xsin » → x sin, « 2pi » is two tokens already; an unknown name is refused. */
function splitName(word, opts) {
  const out = [];
  let low = /[θπτφ√∛]/.test(word) ? word : word.toLowerCase();
  while (low) {
    const n = NAMES.find((name) => low.startsWith(name));
    if (n !== undefined) {
      out.push(kindOf(n));
      low = low.slice(n.length);
    } else if (opts.params && PARAM_LETTERS.includes(low[0])) {
      out.push(["param", low[0]]); // a free letter typed in the card: a slider
      low = low.slice(1);
    } else throw new PlotError(`unknown name '${word}'`, "name", word);
  }
  return out;
}

function kindOf(n) {
  if (Object.hasOwn(FUNCS, n) || Object.hasOwn(ALIASES, n)) return ["func", ALIASES[n] || n];
  if (Object.hasOwn(CONSTS, n)) return ["const", n];
  return ["var", VARS[n]];
}

// ---------------------------------------------------------------- parser (a tree of arrays)

const END = ["end", null];
const is = (tok, v) => tok[0] === "op" && tok[1] === v;

class Parser {
  constructor(toks) {
    this.toks = toks;
    this.i = 0;
    this.nodes = 0;
    this.depth = 0;
  }

  peek(k = 0) {
    const j = this.i + k;
    return j < this.toks.length ? this.toks[j] : END;
  }

  take() {
    const tok = this.peek();
    this.i += 1;
    return tok;
  }

  node(...n) {
    this.nodes += 1;
    if (this.nodes > MAX_NODES) throw new PlotError("expression too long", "long");
    return n;
  }

  nest() {
    this.depth += 1;
    if (this.depth > MAX_DEPTH) throw new PlotError("expression too deep", "deep");
  }

  expr() {
    this.nest();
    let left = this.term();
    while (is(this.peek(), "+") || is(this.peek(), "-")) {
      const op = this.take()[1];
      const right = this.term();
      left = this.node("bin", op, left, right);
    }
    this.depth -= 1;
    return left;
  }

  startsAtom(tok) {
    return ["num", "var", "const", "func", "param"].includes(tok[0]) || is(tok, "(");
  }

  term() {
    let left = this.unary();
    for (;;) {
      const tok = this.peek();
      if (is(tok, "*") || is(tok, "/")) {
        this.take();
        const right = this.unary();
        left = this.node("bin", tok[1], left, right);
      } else if (this.startsAtom(tok)) {
        // implicit product: « 2x », « x(x+1) », « 3 sin x »
        const right = this.power();
        left = this.node("bin", "*", left, right);
      } else return left;
    }
  }

  unary() {
    const tok = this.peek();
    if (is(tok, "-")) {
      this.take();
      this.nest();
      const inner = this.unary();
      const out = this.node("neg", inner);
      this.depth -= 1;
      return out;
    }
    if (is(tok, "+")) {
      this.take();
      return this.unary();
    }
    return this.power();
  }

  power() {
    const base = this.postfix();
    if (is(this.peek(), "^")) {
      this.take();
      this.nest();
      const exp = this.unary();
      const out = this.node("bin", "^", base, exp);
      this.depth -= 1;
      return out;
    }
    return base;
  }

  postfix() {
    const a = this.atom();
    if (is(this.peek(), "!")) throw new PlotError("factorial is not drawn", "factorial");
    return a;
  }

  atom() {
    const [kind, v] = this.take();
    if (kind === "num") return this.node("num", v);
    if (kind === "const") return this.node("const", v);
    if (kind === "var") return this.node("var", v);
    if (kind === "param") return this.node("param", v);
    if (kind === "func") {
      let arg;
      if (is(this.peek(), "(")) {
        this.take();
        arg = this.expr();
        this.close(")");
      } else if (is(this.peek(), "^") && this.peek(1)[0] === "num" && is(this.peek(2), "(")) {
        // « sin^2(x) » = (sin x)^2
        this.take();
        const k = this.take()[1];
        this.take();
        arg = this.expr();
        this.close(")");
        const call = this.node("call", v, arg);
        const num = this.node("num", k);
        return this.node("bin", "^", call, num);
      } else {
        // « cos θ », « sin 2x », « ln x »: the product of atoms up to the next function or operator
        if (!this.startsAtom(this.peek()) || this.peek()[0] === "func")
          throw new PlotError(`${v} needs an argument`, "argument", v);
        arg = this.power();
        while (this.startsAtom(this.peek()) && this.peek()[0] !== "func" && !is(this.peek(), "(")) {
          const right = this.power();
          arg = this.node("bin", "*", arg, right);
        }
      }
      return this.node("call", v, arg);
    }
    if (kind === "op" && v === "(") {
      const inner = this.expr();
      this.close(")");
      return inner;
    }
    if (kind === "op" && v === "|") {
      const inner = this.expr();
      this.close("|");
      return this.node("call", "abs", inner);
    }
    if (kind === "end") throw new PlotError("incomplete expression", "incomplete");
    throw new PlotError(`unexpected '${v}'`, "unexpected", String(v));
  }

  close(ch) {
    const tok = this.take();
    if (!is(tok, ch)) throw new PlotError(`missing '${ch}'`, "missing", ch);
  }
}

/** The tree of one expression (throws PlotError). `opts.params`: free letters are parameters (the card only). */
export function parse(text, opts = {}) {
  const s = normalise(text);
  if (!s) throw new PlotError("empty expression", "empty");
  if ([...s].length > MAX_CHARS) throw new PlotError("expression too long", "long");
  const p = new Parser(tokens(s, opts));
  const tree = p.expr();
  if (p.peek()[0] !== "end") throw new PlotError(`unexpected '${p.peek()[1]}'`, "unexpected", String(p.peek()[1]));
  return tree;
}

function collect(tree, kind, out) {
  const k = tree[0];
  if (k === kind) out.add(tree[1]);
  if (k === "neg") collect(tree[1], kind, out);
  else if (k === "call") collect(tree[2], kind, out);
  else if (k === "bin") {
    collect(tree[2], kind, out);
    collect(tree[3], kind, out);
  }
  return out;
}

export const variables = (tree) => collect(tree, "var", new Set());
export const functions = (tree) => collect(tree, "call", new Set());
/** The free parameters of a tree typed in the card, sorted. */
export const parameters = (tree) => [...collect(tree, "param", new Set())].sort();

function pow(a, b) {
  if (a < 0 && !Number.isInteger(b)) {
    // an odd root of a negative number
    if (b && Number.isInteger(1 / b) && Math.abs((1 / b) % 2) === 1) return -((-a) ** b);
    return NaN;
  }
  if (a === 1) return 1; // C's pow(1, NaN) and pow(1, ±inf) are 1; JavaScript's are NaN
  const r = a ** b;
  if (!Number.isFinite(r) && Number.isFinite(a) && Number.isFinite(b)) throw DOMAIN; // overflow, or 0 to a negative power
  return r;
}

function ev(n, env) {
  switch (n[0]) {
    case "num":
      return n[1];
    case "const":
      return CONSTS[n[1]];
    case "var":
    case "param": {
      const v = env[n[1]];
      if (typeof v !== "number") throw DOMAIN;
      return v;
    }
    case "neg":
      return -ev(n[1], env);
    case "call":
      return FUNCS[n[1]](ev(n[2], env));
    default: {
      const a = ev(n[2], env);
      const b = ev(n[3], env);
      switch (n[1]) {
        case "+":
          return a + b;
        case "-":
          return a - b;
        case "*":
          return a * b;
        case "/":
          if (b === 0) throw DOMAIN;
          return a / b;
        default:
          return pow(a, b);
      }
    }
  }
}

/** The value of `tree` (NaN outside its domain, never an exception). */
export function evaluate(tree, env) {
  try {
    const v = ev(tree, env);
    return Number.isFinite(v) ? v : NaN;
  } catch (e) {
    if (e === DOMAIN) return NaN;
    throw e;
  }
}

/** f(v) → number for a one-variable tree; `params`: the values of its free letters (read at each call). */
export function compileFn(tree, params = null) {
  const env = Object.create(params); // a slider's value is read through the prototype: nothing to copy
  return (v) => {
    env.x = env.t = env["θ"] = v;
    return evaluate(tree, env);
  };
}

// ---------------------------------------------------------------- numbers, as Python writes them

/** [digits, exponent] of |v| at p significant digits (d.ddd × 10^exponent), a tie rounded to even like Python. */
function sig(v, p) {
  const a = Math.abs(v);
  let [m, e] = a.toExponential(p - 1).split("e");
  const [long, e2] = a.toExponential(60).split("e");
  const all = long.replace(".", "");
  if (all[p] === "5" && !/[1-9]/.test(all.slice(p + 1)) && "02468".includes(all[p - 1])) {
    m = all.slice(0, p); // an exact half after an even digit stays down (JavaScript rounds it up)
    e = e2;
  }
  return [m.replace(".", ""), Number(e)];
}

const strip = (s) => (s.includes(".") ? s.replace(/0+$/, "").replace(/\.$/, "") : s);

/** Python's f"{v:.{p}g}". */
export function formatG(v, p) {
  if (v === 0) return "0";
  const [d, e] = sig(v, p);
  const neg = v < 0 ? "-" : "";
  if (e < -4 || e >= p)
    return `${neg}${strip(d.length > 1 ? `${d[0]}.${d.slice(1)}` : d)}e${e < 0 ? "-" : "+"}${String(Math.abs(e)).padStart(2, "0")}`;
  if (e >= 0) return neg + strip(e + 1 < p ? `${d.slice(0, e + 1)}.${d.slice(e + 1)}` : d);
  return neg + strip(`0.${"0".repeat(-e - 1)}${d}`);
}

/** Python's round_sig: v at n significant digits. */
export function roundSig(v, n = 6) {
  if (!Number.isFinite(v) || v === 0) return v === 0 ? 0 : v;
  const [d, e] = sig(v, n);
  return Number(`${v < 0 ? "-" : ""}${d[0]}.${d.slice(1) || "0"}e${e}`);
}

const gcd = (a, b) => (b ? gcd(b, a % b) : a);

/** « π/2 », « −3π/4 », « 2π » when v is k·π/d for d in 1, 2, 3, 4, 6 (|k| ≤ 24); else "". */
export function piFraction(v) {
  if (Math.abs(v) < 1e-12) return "";
  for (const d of [1, 2, 3, 4, 6]) {
    const kf = (v * d) / Math.PI;
    let k = Math.round(kf);
    if (Math.abs(kf - k) < 1e-8 && Math.abs(k) > 0 && Math.abs(k) <= 24) {
      const g = gcd(Math.abs(k), d);
      k /= g;
      const dd = d / g;
      const head = `${k < 0 ? "−" : ""}${Math.abs(k) === 1 ? "" : Math.abs(k)}π`;
      return dd === 1 ? head : `${head}/${dd}`;
    }
  }
  return "";
}

/** « 0,5 », « −1,25 », « 3 »; a multiple of π written « π/2 », « −2π » when it is one (exactly, to 1e-9). */
export function numText(v, lang = "fr", digits = 4) {
  if (!Number.isFinite(v)) return "—";
  const frac = piFraction(v);
  if (frac) return frac;
  let s;
  if (Math.abs(v - Math.round(v)) < 1e-8 * Math.max(1, Math.abs(v))) s = BigInt(Math.round(v)).toString();
  else if (Math.abs(v) >= 1e-4) s = formatG(v, digits);
  else {
    const [d, e] = sig(v, 3);
    s = `${v < 0 ? "-" : ""}${d[0]}.${d.slice(1)}e${e < 0 ? "-" : "+"}${String(Math.abs(e)).padStart(2, "0")}`;
  }
  s = s.replaceAll("-", "−");
  return lang === "fr" ? s.replaceAll(".", ",") : s;
}

// ---------------------------------------------------------------- readable notation

const SUP = { "-": "⁻", 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹" };
const sup = (s) => [...s].map((c) => SUP[c] ?? c).join("");
const PREC = { "+": 1, "-": 1, "*": 2, "/": 2, neg: 3, "^": 4 };
const SHOW_CONST = { pi: "π", π: "π", e: "e", tau: "τ", τ: "τ" };
const wrap = (s, inner, outer) => (inner < outer ? `(${s})` : s);
const isSimple = (n) => ["num", "const", "var", "param"].includes(n[0]);

/** The expression in readable notation: « x² − 4x + 3 », « e^(−x²) », « 1 + cos θ », « sin(x)/x ». */
export function pretty(tree, lang = "fr") {
  return show(tree, lang, 0);
}

function show(n, lang, outer) {
  const kind = n[0];
  if (kind === "num") return numText(n[1], lang, 6);
  if (kind === "const") return SHOW_CONST[n[1]];
  if (kind === "var" || kind === "param") return n[1];
  if (kind === "neg") return wrap(`−${show(n[1], lang, 3)}`, 3, outer);
  if (kind === "call") {
    const arg = show(n[2], lang, 0);
    if (n[1] === "abs") return `|${arg}|`;
    if (n[1] === "sqrt") return isSimple(n[2]) ? `√${arg}` : `√(${arg})`;
    if (outer <= 1 && ["sin", "cos", "tan", "ln"].includes(n[1]) && n[2][0] === "var") return `${n[1]} ${arg}`;
    return `${n[1]}(${arg})`;
  }
  const [, op, a, b] = n;
  const p = PREC[op];
  if (op === "^") {
    const base = show(a, lang, 5);
    if (b[0] === "num" && Number.isInteger(b[1]) && b[1] >= 0 && b[1] <= 99) return wrap(base + sup(String(b[1])), p, outer);
    if (b[0] === "neg" && b[1][0] === "num" && Number.isInteger(b[1][1]) && b[1][1] <= 99)
      return wrap(base + sup(`-${b[1][1]}`), p, outer);
    const exp = show(b, lang, 0);
    return wrap(isSimple(b) ? `${base}^${exp}` : `${base}^(${exp})`, p, outer);
  }
  if (op === "*") {
    const left = show(a, lang, p);
    const right = show(b, lang, p + 0.5);
    // « 4x », « 2π », « 3 sin x », « x·cos x »
    if (a[0] === "num" && (["var", "const", "call", "param"].includes(b[0]) || (b[0] === "bin" && b[1] === "^")))
      return wrap(left + (["var", "const", "param"].includes(b[0]) || b[1] === "^" ? "" : " ") + right, p, outer);
    return wrap(`${left}·${right}`, p, outer);
  }
  if (op === "/") return wrap(`${show(a, lang, p)}/${show(b, lang, p + 0.5)}`, p, outer);
  let sign = op === "+" ? " + " : " − ";
  let right = show(b, lang, p + (op === "-" ? 0.5 : 0));
  if (op === "+" && right.startsWith("−")) {
    // « x + −3 » reads « x − 3 »
    sign = " − ";
    right = right.slice(1);
  }
  return wrap(show(a, lang, p) + sign + right, p, outer);
}

// ---------------------------------------------------------------- curves

const WORD = "[\\p{L}\\p{N}_]"; // Python's \w, for its \b
const ET = new RegExp(
  `((?<!${WORD})x\\s*(?:\\(\\s*t\\s*\\))?\\s*=\\s*[^;]+?)\\s+(?:et|and)\\s+(y\\s*(?:\\(\\s*t\\s*\\))?\\s*=)`,
  "gu",
);
const PAIR = /^\(\s*(.+?)\s*,\s*(.+?)\s*\)$/;
const XY = /^x\s*(?:\(\s*t\s*\))?\s*=\s*(.+?)\s*[,;]\s*y\s*(?:\(\s*t\s*\))?\s*=\s*(.+)$/;
const ASSIGN = /^\s*(?:([yrfgh]|x)\s*(?:\(\s*(?:[xtθ]|theta)\s*\))?\s*=)?\s*(.+)$/s;

/** « sin(x) ; cos(x) », « y = x² − 4x + 3 », « r = 1 + cos θ », « x = cos t, y = sin t », « (cos t, sin 2t) »:
 * a list of { kind, trees, label, source }. */
export function readCurves(spec, lang = "fr", maxCurves = 4, opts = {}) {
  let s = normalise(spec);
  if (!s) throw new PlotError("empty expression", "empty");
  if ([...s].length > 4 * MAX_CHARS) throw new PlotError("expression too long", "long");
  // « x = cos t et y = sin t » is one parametric curve, not two functions
  s = s.replace(ET, "$1, $2");
  const out = [];
  for (const part of s.split(/\s*;\s*|\s+(?:et|and)\s+/).map((p) => p.trim()).filter(Boolean))
    out.push(...readOne(part, lang, opts));
  if (!out.length) throw new PlotError("no curve", "empty");
  if (out.length > maxCurves) throw new PlotError(`at most ${maxCurves} curves`, "many", String(maxCurves));
  return out;
}

function variablesOf(text, opts) {
  try {
    return variables(parse(text, opts));
  } catch (e) {
    if (e instanceof PlotError) return new Set();
    throw e;
  }
}

const within = (set, allowed) => [...set].every((v) => allowed.includes(v));

function readOne(part, lang, opts) {
  // parametric: « (cos t, sin t) » or « x = cos t, y = sin t » or « x(t)=…, y(t)=… »
  let pair = null;
  const m = PAIR.exec(part);
  if (m && (variablesOf(m[1], opts).has("t") || variablesOf(m[2], opts).has("t"))) pair = [m[1], m[2]];
  const m2 = XY.exec(part);
  if (m2) pair = [m2[1], m2[2]];
  if (pair) {
    const tx = parse(pair[0], opts);
    const ty = parse(pair[1], opts);
    if (!within(new Set([...variables(tx), ...variables(ty)]), ["t"]))
      throw new PlotError("a parametric curve uses t only", "param-t");
    return [{ kind: "parametric", trees: [tx, ty], label: `x = ${pretty(tx, lang)}, y = ${pretty(ty, lang)}`, source: part }];
  }
  // several functions separated by commas: « sin(x), cos(x) » (never inside parentheses)
  const parts = splitTop(part);
  if (parts.commas) return parts.list.flatMap((p) => readOne(p, lang, opts));
  const a = ASSIGN.exec(part);
  const name = a ? a[1] || "" : "";
  const body = a ? a[2] : part;
  if (name === "x") throw new PlotError("x = … needs its y = … (a parametric curve)", "x-alone");
  let tree = parse(body, opts);
  const vs = variables(tree);
  if (name === "r" || (vs.size === 1 && vs.has("θ"))) {
    if (!within(vs, ["θ", "t"])) throw new PlotError("a polar curve uses θ only", "polar-theta");
    tree = rename(tree, "θ");
    return [{ kind: "polar", trees: [tree], label: `r = ${pretty(tree, lang)}`, source: part }];
  }
  if ([...vs].some((v) => v !== "x")) {
    // « trace t² »: one variable, drawn as a function of it
    if (vs.size === 1 && vs.has("t")) tree = rename(tree, "x");
    else throw new PlotError("use x for a function y = f(x)", "use-x");
  }
  return [{ kind: "cartesian", trees: [tree], label: `y = ${pretty(tree, lang)}`, source: part }];
}

function rename(n, v) {
  const kind = n[0];
  if (kind === "var") return ["var", v];
  if (kind === "neg") return ["neg", rename(n[1], v)];
  if (kind === "call") return ["call", n[1], rename(n[2], v)];
  if (kind === "bin") return ["bin", n[1], rename(n[2], v), rename(n[3], v)];
  return n;
}

function splitTop(s) {
  const list = [];
  let depth = 0;
  let cur = "";
  let commas = false;
  for (const ch of s) {
    if (ch === "(") depth += 1;
    if (ch === ")") depth -= 1;
    if (ch === "," && depth === 0) {
      commas = true;
      list.push(cur);
      cur = "";
    } else cur += ch;
  }
  list.push(cur);
  return { commas, list: list.map((p) => p.trim()).filter(Boolean) };
}

/** A bound or a point: « -2π », « 3.5 », « pi/2 » (no variable allowed). */
export function readNumber(text) {
  const tree = parse(text);
  if (variables(tree).size) throw new PlotError("a bound is a number", "bound");
  const v = evaluate(tree, {});
  if (!Number.isFinite(v) || Math.abs(v) > MAX_NUMBER) throw new PlotError("not a finite number", "bound");
  return v;
}
