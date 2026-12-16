# Changelog - multibase / SSVL validator

## 1.01 - 2026-12-16

First release.

* Reads a multibase form (header row matched on text, instruction row skipped) and a
  Twist SSVL Library Submission Form v3.0, recognising each by its tabs.
* Multibase rules M1-M8: flank lengths, WT and variant lengths, the
  upstream+WT+downstream context in the final sequence to be delivered, the WT
  sequence in the wildtype ORF, the 121-row limit per start or end coordinate, one end
  coordinate per start coordinate, and a 35 bp clearance between the WT sequence and
  every barcode.
* SSVL rules S1-S2: ticked "Include site?" boxes against the unique start/end
  coordinate pairs and against the A-DELETION variant rows, and - when barcodes are
  requested - the barcode row count and the 5'/3' barcode flanking sequences against
  the final sequence to be delivered.
* Output `<multibase stem>_validated_v1.01.xlsx` with a Summary tab (PASS/FAIL, counts
  and locations, with neighbouring rows collapsed into row ranges) and a Multibase tab
  holding every input row with the offending cells highlighted.
* Colab notebook with one drag-and-drop / multi-file control, chunked uploads, and
  automatic download once both forms are in.
