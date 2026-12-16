# Evaluation (Step 10)

Run: `python evaluation/evaluate.py`

The harness reports **retrieval evaluation** and **answer evaluation**
separately. The sample corpus/dataset contains Arabic and English questions,
direct questions, follow-ups (with a short `history`) and unanswerable
questions. Replace the sample dataset with reference answers from domain
specialists for a formal evaluation.

## Retrieval evaluation

| Metric | Meaning |
| --- | --- |
| `retrieval.hit@k` | The expected document/page appears in the retrieved sources |
| `retrieval.mrr` | Mean reciprocal rank of the first expected document/page |
| `retrieval.questions` | Number of answerable questions used for retrieval scoring |

## Answer evaluation

| Metric | Meaning |
| --- | --- |
| `answer.faithfulness_to_source` | Answer content tokens supported by retrieved context |
| `answer.citation_correctness` | Cited sources are real retrieved document/page pairs |
| `answer.answer_reference_f1` | Token F1 against the dataset `reference_answer` |
| `answer.admits_unknown_rate` | Unanswerable questions answered with the insufficient-evidence message without calling the LLM |

Access-control violations, follow-up question count and unknown question count
are reported separately.

## Dataset format

```json
{"question": "...", "role": "student", "answerable": true,
 "expected_document_title": "...", "expected_page": 3,
 "reference_answer": "...", "follow_up": false, "history": ""}
```

For a follow-up, set `"follow_up": true` and put the recent conversation in
`history` (`user:` / `assistant:` lines). The retrieval query is prepared from
the follow-up plus that history; the answer prompt receives the same history.

- Default sample: `sample_corpus.json` + `sample_dataset.jsonl`, **BGE-M3** (local) + **extractive** LLM (no keys needed). Embedding defaults ignore `.env`.
- No-model smoke run: `EVAL_EMBEDDING_PROVIDER=hashing python evaluation/evaluate.py` — hashing is **non-semantic**, so retrieval scores are expected to be poor.
- Real generation: `EVAL_LLM_PROVIDER=openai python evaluation/evaluate.py` (uses `LLM_*` from `.env`).
- Tune the cut-off: `EVAL_MIN_RELEVANCE=0.45` (BGE-M3; use ~0.35 for hashing).
- **For a formal evaluation:** index a real university corpus, replace the sample dataset with **reference answers from domain specialists**, and ideally add an LLM-as-judge for faithfulness. The harness structure is unchanged.

Outputs `evaluation/results/report.json` plus `report_<embedding>_<llm>.json`.
