# AI Usage Disclosure

## 1. AI Tools Used

- **Antigravity AI Coding Assistant (Gemini):** Used as an interactive engineering pair-programmer for architecture design, iterative feature implementation, Streamlit UI/UX refinement, test authoring, and documentation under human review and approval at each step.

---

## 2. What AI Assisted With

- **Data Auditing:** Generated a temporary read-only audit script to inspect `catalog.csv` (1,100 rows), `inventory.csv` (1,070 rows), and `search_log.jsonl` (6,500 lines), identifying duplicate `(name, brand, size)` groups, actual status labels (`in_stock`, `out_of_stock`, `discontinued`), 30 missing-inventory SKUs, and sponsored/browse event distributions.
- **Backend & Evaluation:** Implemented `data_loader.py`, `query_parser.py`, `log_signals.py`, `engine.py`, `batch.py`, `__init__.py`, reproducible `evaluate_search()` metrics (`Precision@10`, `Recall@10`, `NDCG@10`, `MRR`), and precomputed query suggestions/recovery.
- **Frontend (`app.py`):** Implemented the two-tab Streamlit experience (`Grocery Search` + `Analytics & Quality`) using native `st.pills`, `st.toggle`, `st.tabs`, aligned `st.columns(..., vertical_alignment="bottom")`, subtle glassmorphism, and responsive 2-column commerce cards.
- **Testing & Docs:** Authored the 34-test `pytest` suite (`tests/test_search.py`), `README.md`, and `AI_USAGE.md`.

---

## 3. Independent Review, Testing & Issues Caught

- **All features were executed and verified locally** in `.venv` (Python 3.11.5) via `python -m pytest tests/ -v` (`34 passed`), `streamlit run app.py` browser inspection (both light and dark modes), and CLI `batch.py` runs.
- **Defects caught and fixed during human + automated verification:**
  1. *Unicode tokenization bug:* `\w` regex split Telugu/Devanagari combining vowel signs (`పాలు` → `['ప', 'ల']`); fixed to preserve Unicode combining marks in `query_parser.py`.
  2. *Pandas 3.x `None` coercion:* `pandas 3.1.2` coerced `None` in `restock_eta`/`updated_at` to `NaN`; fixed with explicit `dtype=object` columns in `data_loader.py`.
  3. *Typo fallback granularity:* Whole-string `token_set_ratio` missed `panner` against `paneer <brand>`; switched to vocabulary-level `fuzz.ratio` (`>= 82.0`) in `engine.py`.
  4. *Markdown code-block rendering in Streamlit status bar:* Blank `chips_html` left an indented `</div>` after a blank line, rendering `<span class="tw-latency">` as a code block in dark mode; fixed by emitting single-line HTML in `app.py` and adding an `AppTest` assertion.
  5. *Mutually exclusive log event attribution:* Clarified `summarize_search_log` so `sponsored` (`708`) is counted separately before `browse` (`2,607`) and organic `search` (`1,273` clicks + `1,322` carts), summing cleanly to `5,910`.

---

## 4. Suggestions Rejected or Deferred

- **External APIs, LLMs, or unrequested web frameworks:** Rejected to keep search 100% local, fast, and aligned with the assignment stack.
- **Unverified product image URLs:** Rejected to avoid mismatched or fabricated product photography; category icons are used instead.
- **Counting `sponsored: true` events or assuming missing inventory is in stock:** Rejected per business rules B6 and B7.
