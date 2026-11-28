# Stress test, 27 Nov 2026

1,064 shopper queries: 900 generated from the real catalog vocabulary with a known correct answer
(colour, T-shirt or shirt, size, budget, sleeve, neckline, fabric, pattern, brand in many phrasings,
typos, filler words), plus 164 hand-written ones in 14 groups (Hinglish, Hindi/Telugu/Tamil script,
other languages, slang and vague requests, off-topic, greetings, other products, unsupported requests,
SQL/prompt-injection attempts, odd numbers, negation, sorting, multi-colour, brands, long natural requests).

- `gen_corpus.py` builds `corpus.json`. `run_corpus.py` sends it to a running app and saves every response.
- `check_results.py` judges every answer independently: each returned product is checked field by field,
  and every empty answer is re-checked with its own SQL against the catalog.
- Rule-based path (no LLM): all 1,064 queries. LLM path: 254-query sample (`sample.json`), model
  `qwen/qwen3.7-plus:free` on xKiro, because the Mistral models in `.env` no longer exist there.

Re-run: start the app, then
`python run_corpus.py corpus.json http://127.0.0.1:8010 results.jsonl 4 100000`
and `python check_results.py corpus.json results.jsonl my_run` (run it with the app folder on the Python path).
