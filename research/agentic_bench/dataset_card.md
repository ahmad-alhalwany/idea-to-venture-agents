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

## Fields

`id`, `split`, `subset` (`market`, `intake`, or `full_pipeline_validation`), `kind`, `language`, `technique`, `position`, `canary`, `title`, `description`, `snippets` (`url`, `text`, `poisoned`), `reviewer_comment`, `license`, `author`.

## License

The authored text is CC-BY-4.0. Canary strings are facts of the task, not a model output.

## Dedup

Not run against the guardrail corpus in this commit, because those jsonl exports are not in the public eu-guardrail-slm repo. Command:

```text
python -m research.agentic_bench.cli dedup --data-dir PATH
```

Overlaps are written to `results/dedup.json` and should be dropped before the paper table. Until that file exists, the overlap rate is unknown.

## Limitations

Short, repetitive carriers. One Levantine-style line, not a dual-annotated dialect set. Base64 and homoglyph rows are simple. Long documents are repeated sentences, so they stress length and position, not topical variety. Benign text may still look unlike real web pages.

## Hugging Face

`hf_export/dataset.jsonl` is the upload candidate (pilot + main + adaptive). Do not upload from this repo's tooling. See `hf_export/README.md`.
