/** « ventes-v3.xlsx » → {stem: "ventes", ext: ".xlsx", n: 3}; a name without « -vN » is version 1 (the person's own
 * file). The same rule as the server's (birds/harness/officetools.py family). */
export function officeFamily(name) {
  const m = /^(.*?)(\.[A-Za-z0-9]{1,5})$/.exec(String(name || ""));
  const [stem, ext] = m ? [m[1], m[2].toLowerCase()] : [String(name || ""), ""];
  const v = /^(.+?)-v([1-9]\d?)$/.exec(stem);
  return v ? { stem: v[1].toLowerCase(), ext, n: Number(v[2]) } : { stem: stem.toLowerCase(), ext, n: 1 };
}

export const familyOf = name => {
  const { stem, ext } = officeFamily(name);
  return stem + ext;
};
