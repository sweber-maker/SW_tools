# SW_tools

**Antibodies order format converter.** Version 2.09 converts any v4.2 workbook with more than two constructs into the Twist genes template (`NAME | SEQUENCE | VECTOR`) and adds a codon-optimization input template for amino-acid constructs. See [release details](unified_converter/RELEASE_V2_09.md).

[**Open the converter in Google Colab**](https://colab.research.google.com/github/sweber-maker/SW_tools/blob/main/START_HERE.ipynb)

**Current version: 2.09.** The notebook to use is [START_HERE.ipynb](START_HERE.ipynb), right here at the top of the repository.

1. Open the Colab link and click **▶ Start converter** once.
2. Drag one or multiple Excel/CSV files into the upload area, or click **Choose files**.
3. Download the ZIP for each file.

The small notebook loads its versioned converter package from GitHub after you start it. Downloads retain the original filename and converter version. A v4.2 workbook with more than two constructs downloads the genes template only; amino-acid constructs are written to a codon-optimization input you run through your optimizer before resubmitting.

Developer instructions, conversion rules, test results and older versions are under [unified_converter](unified_converter/README.md). Raw customer workbooks and DNA outputs stay outside GitHub.

## Multibase / SSVL validator

**Version 1.05.** Checks a multibase form against its SSVL submission form: flank and
sequence lengths, the variant context in the final sequence to be delivered, coordinate
limits, barcode clearance, and the SSVL checkbox / barcode tabs. It writes a Summary tab
of broken rules and a Multibase tab with the offending cells highlighted.

[**Open the validator in Google Colab**](https://colab.research.google.com/github/sweber-maker/SW_tools/blob/main/multibase_validator/Multibase_Validator.ipynb). Click ▶ once, then drop both forms — or paste a Google Drive folder address to validate a whole tranche into one ZIP, with every set consolidated into one workbook. Details: [multibase_validator](multibase_validator/README.md).

## Oligo flank parser

**Version 1.04.** Trims the shared 5′/3′ flanks from an MGF submission form or a plain sequence list (.csv/.xlsx/FASTA/.txt). It outputs the parsed MGF form and a Name / 5′ Flank / Sequence / 3′ Flank CSV.

[**Open the flank parser in Google Colab**](https://colab.research.google.com/github/sweber-maker/SW_tools/blob/main/oligo_flank_parser/Oligo_Flank_Parser.ipynb). Click ▶ once, then drop files. Details: [oligo_flank_parser](oligo_flank_parser/README.md).

## Oligo flank table parser

**Version 1.01.** For any table (.csv/.tsv/.txt/.xlsx), it finds the column holding only A/C/G/T sequences and trims the shared 5′/3′ flanks in place. It then adds `5' Flank` and `3' Flank` columns with the flank repeated on every row. Every other column stays where it was.

[**Open the table parser in Google Colab**](https://colab.research.google.com/github/sweber-maker/SW_tools/blob/main/oligo_flank_table_parser/Oligo_Flank_Table_Parser.ipynb). Click ▶ once, then drop files. Details: [oligo_flank_table_parser](oligo_flank_table_parser/README.md).
