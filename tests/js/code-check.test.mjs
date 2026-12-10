// scripts/code_check.cjs (the code eval's checker): an error message a page shows is never counted as its feature
// working (code review 10/12/2026: the converter's « Erreur : Aperçu sans réseau » passed the « changes » probe).
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { test } from "node:test";

const require = createRequire(import.meta.url);
const { errorShown, invalidHandled } = require("../../scripts/code_check.cjs");

test("the preview's network refusal and a caught error are read as an error shown", () => {
  assert.ok(errorShown("erreur : aperçu sans réseau : api.frankfurter.app"));
  assert.ok(errorShown("Error: Failed to fetch"));
  assert.ok(errorShown("Convertir 100 EUR — Erreur: taux indisponible"));
});

test("a page's ordinary text is not an error", () => {
  assert.ok(!errorShown("100 EUR = 110,00 USD"));
  assert.ok(!errorShown("Aucune erreur dans le formulaire"));
  assert.ok(!errorShown(""));
});

test("an error message is a pass for the « invalid » probe, never for « changes »", () => {
  assert.ok(invalidHandled(false, true, false)); // « Erreur : champ requis » under an empty form
  assert.ok(invalidHandled(false, false, true)); // a field marked :invalid / aria-invalid
  assert.ok(invalidHandled(true, false, false));
  assert.ok(!invalidHandled(false, false, false)); // the empty form went through silently
});
