# Recipe page fixtures

Pages written for the tests of `birds/harness/recipes.py`: each one reproduces a **shape** of schema.org/Recipe data
that recipe sites publish (the markup, not their text). No publisher's recipe is copied here; the dishes, quantities
and steps are Bird's own test content, and the hosts are `example.org` names.

| File                  | Shape                                                                                                  |
| --------------------- | ------------------------------------------------------------------------------------------------------ |
| `jsonld-simple.html`  | one JSON-LD `Recipe`, instructions as a list of strings, image as a string                             |
| `jsonld-graph.html`   | `@graph` with `WebSite`, `Organization` and `Person` referenced by `@id`, `HowToSection` + `HowToStep` |
| `jsonld-array.html`   | a top-level array, `@type` as a list, instructions as one string, `ImageObject`, yield as a list       |
| `microdata.html`      | `itemscope itemtype="https://schema.org/Recipe"` with `itemprop` attributes, no JSON-LD                |
| `missing-fields.html` | a Recipe with only a name, ingredients and steps                                                       |
| `no-recipe.html`      | an article about a dish: `Article` JSON-LD and prose, no Recipe object                                 |
| `incomplete.html`     | a `Recipe` with a name and a picture but no ingredient list                                            |
| `malicious.html`      | markup, scripts, `javascript:` links and an instruction to the model inside the fields                 |
