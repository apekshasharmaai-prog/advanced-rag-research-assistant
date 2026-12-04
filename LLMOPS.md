# PaperLens LLMOps runbook

| Area | Where |
|---|---|
| Evaluation (DeepEval, 5 metrics) | `evaluate.py`, `goldens.json` |
| Regression gate (floors + max drop vs baseline) | `evals/gate.py`, `evals/thresholds.json`, `evals/baseline.json` |
| Guardrails (input, SSRF-safe URLs, uploads, output redaction) | `backend/guardrails.py`, `tests/test_guardrails.py` |
| Container | `Dockerfile` (slim, non-root, healthcheck), `docker-compose.yml` |
| CI / Eval / CD | `.github/workflows/{ci,eval,deploy}.yml` |
| AWS | `deploy/AWS_SETUP.md`, `deploy/deploy.sh` |
| Tracing | LangSmith via env vars in `.env.example` |

## Run end to end locally
```bash
cp .env.example .env            # fill in keys
pip install -r requirements.txt pytest ruff
python -m pytest -q tests                                   # 1. unit + guardrail tests
python evaluate.py --limit 3                                # 2. smoke eval
python evaluate.py                                          # 3. full eval -> eval_results.json
python -m evals.gate --results eval_results.json --report eval_report.md   # 4. regression gate (exit 1 = regression)
docker compose up --build                                   # 5. app at http://localhost:8501
```
After an *intentional* improvement: `python -m evals.gate --results eval_results.json --update-baseline` and commit `evals/baseline.json`.

## Screenshots to capture
1. `pytest` all green
2. `evaluate.py` finishing + DeepEval summary
3. `eval_report.md` / gate table PASSED
4. A gate FAIL demo: lower a floor-sensitive value (e.g. edit a copy of results) to show exit 1
5. `docker compose up` healthy + app in browser; try a blocked prompt-injection and `http://169.254.169.254` URL
6. GitHub Actions: CI, RAG evaluation (job summary), Deploy to AWS runs
7. LangSmith trace of one question
8. Running app on the EC2 public IP

## Known weak spot
Contextual Relevancy mean is 0.58 (target 0.70); 5/10 cases fail it. Floors are set just under the current baseline; ratchet them up as retrieval improves (reranking, smaller k, better chunking).
