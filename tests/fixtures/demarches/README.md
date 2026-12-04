# « Vos droits et démarches » test fixture

`vosdroits-part-sample.zip` holds 31 **real, unmodified** XML fiches from the DILA's
Service-Public.gouv.fr dataset « vosdroits » (Particuliers, COPERIA schema 3.4). The DILA publishes it under the
**Licence Ouverte 2.0** (Etalab): https://www.etalab.gouv.fr/licence-ouverte-open-licence/

- Source used here: a public copy of `vosdroits-latest` from February 2024
  (github.com/Ushuaiia/princia, commit b70d3fb04551834b9bfe2f6c1f9b8c7252a50484, folder `vosdroits-latest/`). The
  DILA hosts (lecomarquage.service-public.fr, data.gouv.fr) could not be reached from the development sandbox.
- The production dataset is `https://lecomarquage.service-public.fr/vdd/3.4/part/zip/vosdroits-latest.zip`
  (and `/pro/` for Entreprendre), imported weekly by `scripts/demarches_import.py`.
- Files: F2265 F3156 F1420 F12006 F1341 F21089 F961 F2883 F19030 F14860 F3053 F19778 F2882 F1367 F10007 F1427
  F1604 F1726 F1050 F178 F171 F31881 F930 F14128 F358 F359 F2258 F2280 F1758 F2441, and F35272 (a « Recherche
  guidée », kept to test that it is skipped).

**Tests and screenshots only.** The content dates from 2023-2024 and may be out of date: the card always shows each
fiche's own « Mis à jour le » date, and production never reads this file. The module is offered only once the real
import has run (`birds/harness/demarches_index.py`, `default_path()`).
