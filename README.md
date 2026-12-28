# ClaimCheck

Checks an AI-written report against its source files, sentence by sentence. It marks what the sources contradict, what they never say, and the exact passage behind each verdict. It runs offline on a CPU, and checks 240 sentences against 840 passages in about 0.3 seconds.

![A marked-up report with margin notes and an evidence panel](docs/report.png)

**0.66 report-level F1 on the RAGTruth test split, using a 200 KB model.** The published score for prompting GPT-4-turbo on the same split is 0.63.

## Run it

```bash
docker compose up --build
```

Open http://localhost:8000 and choose **Try an example**. The example report has five planted mistakes.

Without Docker, you need Python 3.11+ and Node 22+:

```bash
cd frontend && npm ci && npm run build && cd ..
cd backend && pip install -e ".[dev]"
uvicorn claimcheck.api:app --port 8000
```

For a second opinion from a local model, install [Ollama](https://ollama.com) and run `ollama pull qwen2.5:7b` (4.7 GB). ClaimCheck finds it by itself. For a lighter option, pull `llama3.2` (2 GB) and set `OLLAMA_MODEL=llama3.2`, but expect weaker explanations.

## How it works

```mermaid
flowchart LR
    R[Report] --> S[Split into sentences]
    F[PDF, Word, CSV, JSON, text] --> I[Passages with page or row]
    S --> E[Find closest passages]
    I --> E
    E --> C[Compare facts]
    C --> M[Tree model scores the risk]
    M --> V[Verdict, reasons, evidence]
    V -. flagged sentences .-> J[Local LLM]
    J -. quote must exist in the source .-> V
```

1. **Find evidence.** Each sentence is matched to source passages, with rare words counting more than common ones.
2. **Compare facts.** Plain code checks numbers, names, direction and negation. It knows that "1.2 million" is a fair rounding of 1,234,567 but not the reverse, and that 120 to 144 is a 20% rise.
3. **Score.** Gradient-boosted trees turn 33 measurements into a risk score. They are stored as JSON and run in plain Python.
4. **Ask a second opinion, if you want one.** The local model must quote the source. If the quote is not there word for word, it gets one retry, then its answer is ignored. It can never clear a proven number conflict.

## Results

[RAGTruth](https://github.com/ParticleMedia/RAGTruth) contains real LLM answers in which people marked every unsupported span. The test split has 2,700 answers and 19,013 sentences.

**Does this report contain a problem?**

| Method | Precision | Recall | F1 |
|---|---|---|---|
| Flag every report | 0.349 | 1.000 | 0.517 |
| GPT-4-turbo, prompted (published) | 0.469 | 0.979 | 0.634 |
| **ClaimCheck** | **0.548** | **0.843** | **0.664** |
| Llama-2-13B, fine-tuned (published) | 0.769 | 0.807 | 0.787 |

Published rows are from [Niu et al., 2024](https://arxiv.org/abs/2401.00396). ClaimCheck and the fine-tuned Llama were trained on RAGTruth's training split. The GPT-4-turbo prompt was not, so that comparison favours ClaimCheck.

**Which sentence is the problem?** Only 8.2% of sentences have one, so this is much harder.

| Method | Precision | Recall | F1 |
|---|---|---|---|
| Word overlap | 0.159 | 0.634 | 0.254 |
| ClaimCheck, thorough | 0.223 | 0.731 | 0.341 |
| ClaimCheck, balanced | 0.363 | 0.507 | 0.423 |
| ClaimCheck, strict | 0.472 | 0.296 | 0.364 |

Sentence-level AUC is 0.847, against 0.721 for word overlap.

Reproduce it with:

```bash
pip install -e "backend[bench]"
python bench/run.py          # train and evaluate, about 2 minutes on 2 cores
python bench/run.py --check  # evaluate the committed model
```

Thresholds come from cross-validation inside the training split. The test split was scored after several rounds of changes, but no threshold or rule was chosen from it.

## Limits

- **Expect false alarms.** In balanced mode about two of every three marks are on sentences that human annotators accepted, and about half of the real problems are missed. A mark means "verify this".
- **It does worse on unfamiliar material.** Trained without one type of source and tested on it, AUC falls to between 0.71 and 0.86. RAGTruth covers news, web answers and business listings, not legal or medical text.
- **Forced flags cost accuracy.** A number that no source contains is always flagged, even when the model disagrees. That lowers sentence F1 from 0.447 to 0.423. I kept it because a wrong number is the mistake readers most need to see.
- **Two rules are barely measured.** The "rose or fell" and "did not approve" checks almost never fire on RAGTruth. They have tests, but no reliable precision figure.
- **Paraphrases can fool it.** It compares words, not meaning, and it reads English only.
- **The second opinion is not benchmarked.** The guard proves that a quote is real, not that the reasoning is sound. On the example report, `llama3.2` once gave a correct verdict with a backwards reason. `qwen2.5:7b` explained the same sentence correctly, but that is a spot check, not a measurement.
- **It has no login.** Run it on your own machine rather than the open internet.

## Layout

```
backend/claimcheck/   parsing, evidence search, fact checks, scorer, judge, API
backend/tests/        unit and API tests
frontend/src/         React interface
bench/                dataset download, training, evaluation, results.json
examples/             a fictional company's sources and a flawed report
```

## Licence

MIT. RAGTruth is also MIT licensed. Its data is downloaded by the benchmark and is not included here.
