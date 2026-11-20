# Version 2.07 — unpublished draft

The HER2 upload has one named antibody at row 4, with a VL sequence in V4 and no VH sequence in O4. Version 2.06 skips that record during EC parsing and reports only “No antibody rows with a sequence found.”

This draft rejects the incomplete row explicitly, names the missing source cell, and explains that the VL cannot replace the VH. The Colab result displays the actual failure and still provides the report ZIP. A mixed input with a valid row plus an incomplete row fails as a whole; no partial workbook is exported. A separate valid file in the same upload batch still converts.

The draft does not introduce a light-chain-only conversion or invent a missing heavy-chain sequence. The user has been asked whether the blank VH is intentional.

The OX40 pair was checked separately: both contain 93 records, including row 4, with matching names and primary sequences. Its reported Excel display problem remains unconfirmed; the LibreOffice preview shows the first record. No fix for that separate issue is claimed.

Run local checks:

```sh
python -m unittest discover -s unified_converter/incomplete_tests -v
python -m unittest discover -s unified_converter/first_row_tests -v
python -m unittest discover -s unified_converter/signal_tests -v
python -m unittest discover -s unified_converter/launcher_tests -v
```

`nbformat` is needed for the launcher checks. The engine loader tests the local checksum-verified 2.07 bundle. The draft launcher refers to a future `unified-v2.07` GitHub tag and cannot fetch that runtime until publication. No tag or push has been made; published 2.06 is unchanged. Raw fixtures and report archives remain outside the repository. Only available real cases were checked; the older missing private fixtures were not rerun.
