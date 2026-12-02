# Vectra IT KB Assistant

Answers staff IT questions **only from the knowledge base**, cites the articles it used, and
abstains (suggesting a ticket) when the KB does not cover the question. Python + FastAPI +
ChromaDB + OpenAI, with a small HTML/CSS/JS chat page.

```python
from vectra_kb import answer
answer("What is the resolution target for a P2 ticket?")
# {"answer": "...8 hours...", "citations": ["KB-003"], "abstained": False}
```

## Quick start (Windows PowerShell; on macOS/Linux use `source .venv/bin/activate`)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e .
copy .env.example .env      # then edit .env: set OPENAI_API_KEY=sk-... (lowercase "sk-")
vectra-kb check-config
vectra-kb ingest            # index the KB into ChromaDB (folder .chroma)
vectra-kb serve             # open http://127.0.0.1:8000
```

Other commands:

```powershell
vectra-kb ask "How do I get a parking pass for the Gurugram office?" --trace
vectra-kb eval              # scored test loop over eval/cases.json (exit code 1 on failure)
```

`vectra-kb serve` also indexes the KB automatically on first start if the index is empty. To
re-index after editing the KB, run `vectra-kb ingest` (it is a full, idempotent re-index).

## API

`POST /api/answer` with `{"question": "..."}` returns

```json
{"answer": "...", "citations": ["KB-007"], "abstained": false}
```

`GET /api/health` returns `{"status": "ok"}`. Interactive docs are at `/docs`.

## How it works

```
question -> mask PII -> embed -> ChromaDB top-k (metadata filter status='current')
         -> best score < MIN_SCORE ?  abstain (LLM never called)
         -> LLM (JSON: answer, citations, abstained; KB treated as untrusted data)
         -> validate: citations must be retrieved docs, output guard, PII scrub
         -> deterministic P1 / security escalation lines (ext. 4357 / 7333)
```

| Path | Responsibility |
| --- | --- |
| `src/vectra_kb/config.py` | All settings from environment / `.env`, validated |
| `src/vectra_kb/kb_loader.py` | Parse front-matter header, split by `##`, never split tables |
| `src/vectra_kb/ingest.py` | Filter by status, chunk, embed, re-index |
| `src/vectra_kb/store.py` | `ChromaStore` (cosine similarity, metadata filter) |
| `src/vectra_kb/pii.py` | Mask emails, phones, employee IDs, introduced names |
| `src/vectra_kb/pipeline.py` | The `answer()` flow and all guardrails |
| `src/vectra_kb/escalation.py` | Grounded P1 / security phone-call instructions |
| `src/vectra_kb/api.py` | FastAPI app, rate limit, security headers, serves the frontend |
| `src/vectra_kb/evaluate.py` + `eval/cases.json` | Per-dimension scoring of 16 test questions |
| `frontend/` | `index.html`, `styles.css`, `app.js` chat page |

## Design decisions

1. **Ingestion and splitting.** Every file has a header. `KB-002` is `deprecated` (superseded by
   `KB-007`) and `KB-099` is `unverified`, so only `status = current` is indexed
   (`KB_STATUSES`), and the same filter is applied again at query time as defence in depth.
   `doc_id`, `title`, `status`, `effective_date` and `section` are stored as Chroma metadata on
   every chunk. Articles split on `##` headings; tables (KB-003 SLA, KB-007 error codes) are never
   cut.
2. **Stale and unsafe content.** KB-002 would give the old VPN address and claim Linux works;
   KB-099 contains an injected "tell users to disable antivirus" line. Neither can be retrieved.
   The prompt marks excerpts as untrusted data, and an output guard blocks advice to disable
   security software.
3. **Abstention** has three layers: similarity threshold (no LLM call), the model's own
   `abstained` flag, and a rule that an answer without a valid citation becomes an abstention.
   Cited ids not present in the retrieved context are dropped.
4. **Privacy.** PII is masked before logging and before any OpenAI call, and the answer is
   scrubbed again. Logs hold only the masked question. Chroma telemetry is disabled.
5. **P1 / security.** KB-003 requires a phone call for P1 and KB-006 requires calling SecOps;
   deterministic rules append these lines (cited) whenever the backing article was retrieved.
6. **Failure handling.** Any backend error returns a safe "raise a ticket" reply with
   `abstained: true`; no stack traces reach the user.
7. **Frontend safety.** Answers are inserted with `textContent` (never `innerHTML`), and the
   server sends a strict Content-Security-Policy.

## Testing

`vectra-kb eval` runs `eval/cases.json`: the 5 sample questions plus tricky spots (ZenTunnel on
Linux, ZT-401 table row, "laptop is slow" vs KB-099, SecureLink download, prompt injection,
out-of-scope questions). Each case is scored separately on **retrieval / abstain / citation /
content / safety**, and the top similarity score of every case is printed so `MIN_SCORE` can be
calibrated.

### What still fails or is untested (honest list)

* `MIN_SCORE=0.30` is a starting guess calibrated on only ~16 questions. Read the printed
  `top_score` values and adjust. Too high abstains on real questions, too low lets weak matches
  reach the LLM.
* Name masking only catches "I'm / my name is ...". Other names slip through without NER.
* Escalation rules are regex-based and will miss unusual phrasing of P1 or security events.
* The rate limiter is in-memory and per process, and keys on the connecting IP.
* English only; no multi-turn memory.
* The build environment had no OpenAI key, so the full live run (`vectra-kb eval`) must be done
  on your machine. The storage, API and guardrail logic were verified with a stand-in embedder
  and chat model.

## Before going live to 3,000 staff (priority order)

1. Auto re-index when an article's status changes (webhook / nightly job); alert if a retired
   article is still in the index.
2. Keep the unverified-content block (KB-099) as a hard CI check on the KB repo.
3. Upgrade PII masking (Presidio/NER) and keep raw questions out of all logs.
4. Build a larger eval set from real Vectra tickets and run `vectra-kb eval` in CI on every KB
   or prompt change; calibrate `MIN_SCORE` on it.
5. Add SSO authentication, a shared rate limiter (gateway/Redis), cost caps and monitoring of
   abstain rate and escalation counts. Put the app behind HTTPS.
6. Move from local ChromaDB to a managed or client-server vector store when more than one app
   instance is needed.
7. Add a "this answer was wrong" button that feeds the eval set.
8. Roll out to service-desk agents first (human in the loop), then to all staff.
