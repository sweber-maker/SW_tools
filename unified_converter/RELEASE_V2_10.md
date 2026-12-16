# Version 2.10 — vector names and Kozak / leader values kept as entered

Release 2.10 changes three value-mapping behaviours that were rewriting customer input. Nothing
else in the conversion changes: routing, wells, add-on mapping, the genes template and the
codon-optimization input are identical to 2.09.

## 1. "Empty Vector - " is removed

The v4.2 vector menu lists the empty backbone as `Empty Vector - pTwist CMV BG WPRE Neo-NotI_XbaI`.
That `Empty Vector - ` label is a menu heading, not part of the vector name, so it is now stripped
on every output route:

| Route | Before | After |
|---|---|---|
| v3.1 | `Empty Vector - <name>` kept when the name was not a v3.1 option | `<name>` |
| EC_upload | `Empty Vector - <name>` kept | `<name>` (canonical EC spelling when it is a catalog vector) |
| v4.2 (from EC / Sequence Download) | `Empty Vector - <name>` kept | `<name>` |
| genes | already stripped in 2.09 | unchanged |

A cell whose entire content is the label (`Empty Vector - ` with no name) is left as it is rather
than being blanked.

## 2. Custom vector names are never snapped to a dropdown option

Vector names previously went through the same fuzzy matcher as the other dropdown fields, so a
close-but-different backbone (for example a vector differing only in its insertion site) could be
rewritten to the nearest catalog entry. From 2.10 a template option replaces the customer's value
only when the two are the same string ignoring punctuation and case — the substitution that merely
corrects spacing, e.g. `pTwist CMV hIgK-Kappa_TAG` to the EC template's
`pTwist CMV hIgK - Kappa_TAG`. Anything else is written exactly as entered and recorded in the
report as `custom vector retained verbatim; review`.

## 3. Kozak and Leader values are never snapped to a dropdown option

Kozak and Leader **sequences** were already carried through literally (2.05). 2.10 extends the same
rule to the Kozak **Setting** and Leader **Setting** fields on the v3.1 route, and to the Kozak /
leader sequence columns on the v4.2 route, which still used the fuzzy matcher. A setting that is
not one of the template options is retained verbatim and reported as
`custom Kozak/Leader setting retained verbatim; review`. Nothing is reverse translated and no DNA
is corrected to another sequence.

## Checks

```sh
python -m unittest discover -s unified_converter/vector_tests -v
python -m unittest discover -s unified_converter/genes_tests -v
python -m unittest discover -s unified_converter/format_tests -v
python -m unittest discover -s unified_converter/first_row_tests -v
python -m unittest discover -s unified_converter/signal_tests -v
python -m unittest discover -s unified_converter/incomplete_tests -v
python -m unittest discover -s unified_converter/intake_tests -v
python -m unittest discover -s unified_converter/launcher_tests -v
python -m unittest discover -s unified_converter/reference_tests -v
```

108 checks pass, including 13 new synthetic vector / Kozak / leader checks covering both the v3.1
and EC_upload routes and the EC → v4.2 return path. The 2.09 genes suite and the 2.08 well /
add-on suite were also rerun against the packaged 2.10 engine and pass unchanged. No private
customer workbooks were available in this session, so no customer regression case was rerun; those
fixtures are not counted as passing. See [validation](releases/unified_v2.10_validation.json).
