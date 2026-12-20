# Public benchmark samples

Small, fixed samples of two well-known public benchmarks, so Atlas's brains can be compared on the same
questions every time (idea A147). The files are unchanged in content; only a field selection and a fixed
pick (every 53rd GSM8K test question, every 16th BFCL question, 25 each) were made.

| File | Benchmark | Source (pinned commit) | Licence |
|---|---|---|---|
| `gsm8k_sample.jsonl` | GSM8K, grade-school maths word problems (Cobbe et al., 2021) | github.com/openai/grade-school-math @ 3101c7d5072418e28b9008a6636bde82a006892c, `grade_school_math/data/test.jsonl` | MIT, Copyright (c) 2021 OpenAI |
| `bfcl_simple_sample.jsonl` | Berkeley Function-Calling Leaderboard, "simple python" category | github.com/ShishirPatil/gorilla @ 6ea57973c7a6097fd7c5915698c54c17c5b1b6c8, `berkeley-function-call-leaderboard/bfcl_eval/data/BFCL_v4_simple_python.json` and its `possible_answer` file | Apache License 2.0 |

Run them with `python tests/benchmark_check.py [model]` (Ollama) or `--brain <provider>`; the CI job
"real-ai" runs them with the local model and writes the scores to the job summary.

These samples are far smaller than the full benchmarks: use them to compare brains with each other inside
Atlas, not to quote as official benchmark scores.
