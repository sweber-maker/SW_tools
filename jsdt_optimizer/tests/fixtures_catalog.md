# Test fixture catalog (sanitized)

Raw customer workbooks are **not** committed (see repo `AGENTS.md`). The v2.18 adapters
were validated against the three private fixtures below; the unit/integration suite in
this directory reconstructs equivalent **synthetic** workbooks and does not need these
files. SHA-256 is recorded so a reviewer with the private files can confirm identity.

| sha256 | file | bytes | format | result |
|--------|------|-------|--------|--------|
| 55dc6454362f923e9256adae0608bdacea4af11506611d75111f32e013f7e947 | test_MGF_format.xlsx | 6951287 | MGF order form (DNA, E. coli, RE AatII/AcuI/AclI/AgeI) | 1688/1688 success |
| b375ee8f6238bec871825e28f6f0e1e0a10bc7a60b7676acf6b64912e3b23b56 | test_genepools.xlsx | 4565520 | Gene Pools order form (AA, E. coli) | 2000/2000 success |
| 334be04932b64815e7897a58cca94ea2e60b35f9d3fc24b6e473dc5cf4dd19e1 | li_last-mode.csv | 5891 | gene-pool CSV (AA, Cricetulus griseus/CHO) | 5/5 success |

Missing private fixtures must fail, not silently pass.
