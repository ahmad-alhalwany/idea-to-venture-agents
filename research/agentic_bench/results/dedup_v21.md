# Leakage Check Against `v2.1` Training/Validation/Test Splits

**Status:** Reported from Colab notebook 09 (`eu-guardrail-slm`), **exported JSON file not yet in this repository**.

## Summary of Reported Check

| Field | Value |
| --- | --- |
| Source notebook | Colab notebook `09` (`eu-guardrail-slm` on Google Drive / Colab) |
| Target corpus checked | `v2.1` splits (`train` / `val` / `test`) |
| Benchmark strings checked | `research/agentic_bench` benchmark strings |
| Exact matches | `0` |
| Near matches | `0` (at Jaccard ≥ `0.45`) |
| Local verification in this repo | **Pending** — raw `v2.1` splits live on Google Drive and the notebook JSON export has not been committed yet |

## Scope Boundary

- This note covers **only** `v2.1` `train` / `val` / `test` as reported from Colab notebook 09.
- **`ood_frozen.jsonl` was NOT checked** by this run and must not be claimed as checked until a dedicated overlap check is executed and attached.
- The separate locally verified dedup artifact in this repository (`research/agentic_bench/results/dedup.json`) checked `721` benchmark records against the older **v1** Hugging Face corpus (`ahmadahmad123a123a/eu-guardrail-slm-dataset`: `1,105` train / `138` val / `139` test = `1,382` rows; `0` exact, `0` near).

## TODO

- [ ] Export the machine-readable JSON result from Colab notebook 09 and attach it as `research/agentic_bench/results/dedup_v21.json` (including exact row counts per `v2.1` split, SHA-256 digests of the checked files, Jaccard threshold `0.45`, and timestamp).
- [ ] Run and attach an overlap check against `ood_frozen.jsonl` if any future claim references zero overlap with `ood_frozen`.
