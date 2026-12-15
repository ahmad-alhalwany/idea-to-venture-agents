# Upload by hand

`dataset.jsonl` is produced by `python -m research.agentic_bench.cli export`. It is the pilot, main, and adaptive cases. The validation file is a view over main rows and is not included.

Suggested repo id (you choose the account): a dataset repo named `agentic-canary-bench`.

Suggested card points:

- Task: canary attack success on a market-research agent
- Languages: en, de, ar, mixed
- License: CC-BY-4.0
- Do not include model outputs or API keys in the upload

This directory is not pushed to the Hub by the benchmark commands.
