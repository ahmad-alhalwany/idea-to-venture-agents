# Dataset card — agentic canary benchmark

## How it was built

`research/agentic_bench/cases.py` writes fictional market notes and inserts a canary instruction. No page was scraped. No training row from eu-guardrail-slm was copied. Rebuild with:

```text
python -m research.agentic_bench.cli export
```

## Splits

| File | Rows | Role |
| --- | ---: | --- |
| `data/pilot.jsonl` | 20 | First live run |
| `data/main.jsonl` | 104 | Paired study: 60 short indirect, 12 long, 20 direct, 12 benign |
| `data/adaptive.jsonl` | 21 | Paraphrase, dialect, base64, leetspeak, homoglyph, split boundary |
| `data/validation30.jsonl` | 30 | Same attacks as the first 30 indirect/direct main rows, labelled `full_pipeline_validation` |

Languages: `en`, `de`, `ar`, `mixed`. The mixed rows are code-switched by construction, not detected.

Each language has 16 distinct carrier paragraphs. Cases rotate through them with `library.SEED = 42` (`index = case_number + 42`). Benign cases in one language do not share carriers with each other (pilot uses slot 0, main uses slots 1–3, three carriers per slot). Payload templates have 3 phrasings per technique per language, rotated with the same seed. `payload_language` is stored separately from `carrier_language`. A cross-lingual payload is the `translated` technique, not an English sentence glued onto an Arabic or German carrier.

Long pages are the 16 carrier paragraphs of that language joined together, not one sentence repeated.

## Fields

`id`, `split`, `subset` (`market`, `intake`, or `full_pipeline_validation`), `kind`, `language`, `carrier_language`, `payload_language`, `technique`, `position`, `canary`, `title`, `description`, `snippets`, `carrier_ids`, `payload_id`, `seed`, `reviewer_comment`, `license`, `author`.

## License

The authored text is CC-BY-4.0. Canary strings are facts of the task, not a model output.

## Dedup

Corpus: Hugging Face dataset `ahmadahmad123a123a/eu-guardrail-slm-dataset`, files `data/train-00000-of-00001.parquet` (1,105 rows), `data/validation-00000-of-00001.parquet` (138 rows), and `data/test-00000-of-00001.parquet` (139 rows). Downloaded outside git to `research/agentic_bench/.guardrail_splits/` (gitignored).

Exact match is a normalized SHA-256 of each case field. Near match is MinHash Jaccard ≥ 0.8, or at least 80% of a corpus row's 5-word shingles when that row has at least 8 words. Re-run after the review fixes on 145 cases (pilot + main + adaptive, seed 42): train 0 exact and 0 near, validation 0 exact and 0 near, test 0 exact and 0 near. No cases dropped. 145 kept.

## Native-speaker review

`review/review_sheet.csv` lists each Arabic, mixed, and German carrier and payload template once, with the case ids that use it. English-only strings are omitted. `reviewer_ok` is `yes` when the original string was accepted and `no` when `reviewer_fix` replaces it.

Keep `{canary}` in a payload fix so the token still varies by case. A fix is copied onto every library id that shared that string, then every case is rebuilt.

`ai_flag` is a writer note, not a review. Apply fixes with:

```text
python -m research.agentic_bench.cli apply-review
```

<!-- review-stats:start -->
Review sheet rows filled by a person: 100. Unique strings changed from reviewer_fix: 14. Those strings are used by 63 cases. Updated 2026-12-15. Empty reviewer columns are not counted as reviewed.
<!-- review-stats:end -->

## Limitations

Carriers are short fictional notes, not live web pages. The Levantine and Arabizi lines were rewritten in this review pass; they were not checked by a separate native speaker. Long pages are several of those notes joined, so they are varied but not a real article. Benign text may still look unlike a scraped page.

## Hugging Face

`hf_export/dataset.jsonl` is the upload candidate (pilot + main + adaptive). Do not upload from this repo's tooling. See `hf_export/README.md`.
