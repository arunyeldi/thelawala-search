# AI Usage Disclosure

## 1. AI Tools Used

- **Antigravity AI Coding Assistant (Gemini):** Used as an interactive engineering pair-programmer for design proposals, code implementation, test authoring, and documentation drafting under explicit step-by-step review.

---

## 2. What AI Assisted With

- **Data auditing:** Wrote a temporary read-only inspection script to verify row counts, supplier price units, duplicate `(name, size)` / `(name, brand, size)` groups, inventory status distributions (`in_stock`, `out_of_stock`, `discontinued`, and 30 missing-inventory SKUs), and `search_log.jsonl` event fields.
- **Backend implementation:** Drafted and implemented `data_loader.py`, `query_parser.py`, `log_signals.py`, `engine.py`, `batch.py`, and `__init__.py` following the approved module boundaries and business rules B1–B7.
- **Frontend & tests:** Drafted `app.py` (Streamlit UI) and the 29-test `pytest` suite in `tests/test_search.py`, including the 20,000-product scalability test.
- **Documentation:** Drafted `README.md` and `AI_USAGE.md`.

---

## 3. What Was Independently Reviewed, Tested, and Verified

- **Data & environment verification:** Independently verified dataset files in `data/`, created and activated `.venv`, and ran `python -m pytest tests/ -v` locally across features.
- **Issues caught and resolved during review & testing:**
  1. *Unicode tokenization bug:* Initial `\w` regex split Telugu/Devanagari vowel marks (`పాలు` → `['ప', 'ల']`); fixed to preserve Unicode combining marks in `query_parser.py`.
  2. *Pandas 3.x `None` coercion:* `pandas 3.1.2` converted `None` in `restock_eta`/`updated_at` to `NaN`; fixed using explicit `dtype=object` columns in `data_loader.py`.
  3. *Typo fallback granularity:* Whole-string `token_set_ratio` missed single-token typos like `panner` against `paneer <brand>`; switched to vocabulary-level `fuzz.ratio` (`>= 82.0`) in `engine.py`, which also improved 20k-product latency.
  4. *Catalog reality check:* Verified `catalog.csv` contains zero `ghee` products and `Deccan Gold` is not a catalog brand, ensuring `ghee under 500` returns `[]` and `deccan gold oil` does not falsely lock onto `"Gold Winner"`.
  5. *IDE & environment setup:* Resolved interpreter mismatch (`miniconda3` vs `.venv`) and added `.gitignore` (with owner approval) to keep `.venv/` and cache directories out of Git.
- **Automated & UI verification:** Executed all 29 `pytest` tests (`29 passed`), ran Streamlit `AppTest` smoke checks on `app.py`, and benchmarked 1.1k and 20k catalogs.

---

## 4. Suggestions Rejected or Deferred

- **Adding extra directories, web frameworks, or external LLM/vector APIs:** Rejected to preserve the strict project structure and local-first architecture.
- **Silently assuming missing-inventory SKUs are in stock:** Rejected in favour of explicit `stock_status="unknown"` (`is_in_stock=False`) per B6.
- **Counting `sponsored: true` log events in organic relevance:** Rejected per B7 to avoid reinforcing paid-placement bias.
