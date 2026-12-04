# AI Usage Disclosure

## 1. AI Tools Used

- **Antigravity AI Coding Assistant (Gemini):** Used as a pair-programming assistant to audit the supplied datasets, design and optimize the hybrid retrieval pipeline, refactor extra features into `extras/`, write automated tests, and draft/review documentation.

---

## 2. What AI Was Used For

1. **Dataset Auditing (Section 3.4):**
   - Wrote read-only Python inspection scripts to audit `data/catalog.csv` (1,102 rows), `data/inventory.csv` (1,070 rows), and `data/search_log.jsonl` (6,578 lines).
   - Identified `metro_feed` paise pricing (150 rows), `Fruits & Vegetables` 100× price outliers (Apples and Lemons), 82 `discontinued` SKUs, 41 catalog SKUs missing from `inventory.csv`, 11 near-duplicate `(name, brand, size)` pairs, catalog typos (`Tonned`, `Pwdr`, `Turmaric`, `Choclate`, `Ltremon`, `Ltrime`, `Ltrotion`), and top zero-result log queries.

2. **Search Engine & Batch Implementation:**
   - Implemented and refined [`src/thelawala_search/data_loader.py`](src/thelawala_search/data_loader.py), [`src/thelawala_search/query_parser.py`](src/thelawala_search/query_parser.py), [`src/thelawala_search/log_signals.py`](src/thelawala_search/log_signals.py), [`src/thelawala_search/engine.py`](src/thelawala_search/engine.py), and [`src/thelawala_search/batch.py`](src/thelawala_search/batch.py).
   - Structured optional evaluation/analytics/UI helpers into [`extras/`](extras/) while keeping [`app.py`](app.py) focused strictly on the requested search interface.

3. **Testing & Documentation:**
   - Authored the 35-test `pytest` suite in [`tests/test_search.py`](tests/test_search.py), [`README.md`](README.md), and this disclosure.

---

## 3. What Was Checked and Verified Manually

Every component was executed and verified locally in `.venv` (Python 3.11.5):
- **Automated test suite:** `python -m pytest tests/ -v` (**35 passed** with 0 warnings, covering unit checks, Section 4.2/10 queries, B1–B7 rules, batch JSONL contract, 20,000-product scalability, and Streamlit `AppTest`).
- **Batch CLI output:** Executed `python src/thelawala_search/batch.py -i sample_queries.txt -o sample_results.jsonl` and inspected all 20 output lines for exact query preservation, line order, and valid catalog SKUs.
- **IR evaluation benchmark:** Executed `python -m extras.evaluation` and inspected per-query results to verify bugs caught during testing:
  - Fixed `cheap rice` returning `iodised salt (Kisanpur)` (due to category-level `"Atta, Rice & Dal"` matching) by requiring product-name matching and a `0.70 * max_text` relevance floor for price-sorted queries.
  - Fixed `ghee under 500` and `atta 5kg` pulling in unrelated category-only items (`Oils & Ghee` oils / `Atta, Rice & Dal` sugar & rice) when strong product-name matches already exist.
  - Fixed `eggplant` (0 results) and `red lentils` (returning Red Chilli Powder) by adding explicit synonym mappings (`eggplant` → `brinjal`, `red lentils` → `masoor dal`) plus zero-result log terms (`gede paalu`, `బెల్లం`, `గుడ్లు`).
  - Fixed `batch.py` blank-line handling so blank input lines emit `{"query": ..., "results": []}` in exact line order instead of being skipped.
  - Fixed `Pandas4Warning` from `inplace=True` in `data_loader.py`.

---

## 4. Suggestions Rejected

- **External LLM / cloud search APIs:** Rejected so search runs 100% locally, deterministically, and in ~1–2 ms per query without external dependencies.
- **Using `sponsored: true` clicks as positive signals or assuming missing inventory is in stock:** Rejected per B6 and B7.
- **Keeping stale legacy image-enrichment assets:** Removed old `SKU0001`-mapped image files so the repository accurately reflects the current catalog and assignment scope.
