# Thelawala Grocery Search

## 1. Overview

Thelawala Grocery Search is a local, relevance-based grocery product search system built for the Two Theta take-home assignment. It turns natural customer queries—across English, Telugu, Hindi, spelling typos, brand names, budget constraints, and pack sizes—into at most 10 ranked catalog SKUs while enforcing business and inventory rules.

The project includes:
1. A modular Python backend (`src/thelawala_search/`).
2. A batch search CLI (`src/thelawala_search/batch.py`) producing JSONL output.
3. An interactive Streamlit web application (`app.py`).
4. An automated `pytest` suite (`tests/test_search.py`).

---

## 2. Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.10+ | Core backend and CLI (verified on Python 3.11.5) |
| Streamlit | Interactive web search interface (`app.py`) |
| Pandas | Catalog and inventory loading, validation, and joining |
| NumPy | Benchmark evaluation |
| RapidFuzz | Vocabulary-level fuzzy matching for typo tolerance |
| BM25 | Custom field-weighted lexical retrieval and ranking |
| CSV / JSONL | Supplied datasets and batch search output |
| Pytest | Automated unit, integration, and scalability testing |
| Git | Feature-branch version control |

---

## 3. Project Structure

```text
thelawala-search/
│
├── data/
│   ├── catalog.csv
│   ├── inventory.csv
│   └── search_log.jsonl
│
├── src/
│   └── thelawala_search/
│       ├── __init__.py       # Public package exports
│       ├── batch.py          # Batch CLI and JSONL runner
│       ├── data_loader.py    # CSV loading, cleaning, size normalization, stock status
│       ├── engine.py         # Inverted index, BM25, RapidFuzz, business rules, ranking
│       ├── log_signals.py    # Search-log parsing and bounded relevance signals
│       └── query_parser.py   # Query normalization, aliases, brand/budget/size extraction
│
├── tests/
│   └── test_search.py        # 29 automated unit, integration, and 20k-scale tests
│
├── AI_USAGE.md
├── app.py
├── README.md
└── requirements.txt
```

---

## 4. Dataset Findings (Data Care)

Inspecting the supplied files in `data/` revealed several important characteristics handled by the loader and ranking pipeline:

1. **`catalog.csv` (1,100 rows, `SKU0001`–`SKU1100`):**
   - All 5 suppliers (`FreshKart Wholesale`, `Metro Supply Co`, `Deccan Distributors`, `Local Farm Network`, `SouthMart Foods`) use consistent INR pricing (`₹16.83`–`₹400.37`), so no currency-unit conversion is required.
   - Pack sizes span `g`, `kg`, `ml`, `l`, `pc`, and `pcs`; all 1,100 rows normalize cleanly into canonical base units (`g`, `ml`, `pcs`).
   - There are **131 `(name, size)` duplicate groups** and **251 `(name, brand, size)` duplicate groups** across different `sku_id`s and prices.
   - `catalog.csv` contains **no ghee products**, so queries such as `ghee under 500` legitimately return `[]`.
2. **`inventory.csv` (1,070 rows):**
   - Actual `status` values are `in_stock` (871), `out_of_stock` (187; 139 with `restock_eta`, 48 without), and `discontinued` (12), rather than `active`/`discontinued`.
   - **30 catalog SKUs (`SKU1071`–`SKU1100`) have no row in `inventory.csv`**.
3. **`search_log.jsonl` (6,500 lines):**
   - Uses `timestamp` (rather than `ts`), has 0 malformed JSON lines, 161 blank queries, and 819 zero-result searches.
   - Contains 5,910 events (`2,974` `add_to_cart`, `2,936` `click`), of which **708 are `sponsored: true`** and **2,969 have `source: "browse"`**.

---

## 5. Search Pipeline

1. **Data Preparation (`data_loader.py`):** Loads and validates `catalog.csv` and `inventory.csv`, normalizes text and pack sizes (`g`, `ml`, `pcs`), excludes `discontinued` SKUs (12), and classifies `in_stock`, `out_of_stock`, and `unknown` stock.
2. **Query Understanding (`query_parser.py`):** Extracts hard price bounds (`min_price`, `max_price`), cheapest-first intent (`sort_by_price`), canonical pack size, local-language/synonym aliases (Telugu/Hindi scripts and transliterations like `paalu`, `పాలు`, `दूध`, `పెరుగు`, `kandi pappu`, `కందిపప్పు`, `biyyam`, `चावल`, `vankaya`, `munagakaya`, `eggplant`, `red lentils`), whole-word catalog brand matches, and milk/flavour intent flags.
3. **One-Time Index Construction (`engine.py`):** Builds lightweight `_IndexedProduct` records, an inverted index, and field-weighted BM25 statistics (`name: 3.0`, `brand: 2.0`, `category: 1.0`, `description: 1.0`; `k1=1.5`, `b=0.75`) once at initialization.
4. **Fuzzy Fallback (`engine.py`):** For out-of-vocabulary query tokens (length ≥ 3, e.g. `panner`, `MILK CHOCOLAATE`), matches against the catalog vocabulary using RapidFuzz `fuzz.ratio` with threshold `82.0`.
5. **Business-Rule Scoring & Two-Level Ranking (`engine.py`):** Applies hard budget filtering, brand/private-label adjustments, pack-size proximity boosts, plain-milk prioritization, bounded historical signals, and inventory tiering (`is_in_stock` first) with deterministic tie-breaking (`(-score, price, sku_id)` or `(price, -score, sku_id)` for cheapest-first queries).

---

## 6. Business Decisions & Rationale (B1–B7)

| Rule | Decision | Rationale |
|---|---|---|
| **B1 — Customer brand vs. own brands** | Explicit customer brand match receives `+4.5` and other brands receive `-2.0`. Private-label brands (`Thela Fresh`, `Thela Select`) receive `+0.45` only when no brand is specified. | Customer intent must override promotional bias; if someone asks for `godavari milk`, Godavari should win, while generic `milk` can gently favour own brands. |
| **B2 — Out-of-stock products** | Two-tier ranking: all `in_stock` products appear before `out_of_stock` / `unknown` products; out-of-stock items remain visible with `restock_eta` when known. | Balances Operations' deliverability need (available items first) with Category Management's discoverability need (showing restock dates instead of hiding items). |
| **B3 — Budget constraints** | Hard filter: products with `price > max_price` or `price < min_price` are strictly excluded. | A stated budget (`oil under 200`) is an explicit constraint, not a soft preference. |
| **B4 — Pack size** | Compatible units only (canonical `g`, `ml`, `pcs`): relative difference `<= 5%` gets `+2.2`, `<= 25%` gets `+0.8`, incompatible units get `0.0`. | Prioritizes exact/near-exact pack sizes while allowing reasonable substitutes when an exact size is unavailable. |
| **B5 — Generic searches (`milk`)** | For generic milk queries (not requesting chocolate/flavoured/powder), plain dairy milk gets `+2.0`, flavoured/powder milk gets `-2.5`, and chocolate/bakery items get `-4.0`. | Prevents chocolate milk, milk powder, or bread from outranking plain dairy milk on a generic `milk` search while preserving `MILK CHOCOLAATE`. |
| **B6 — Discontinued & unknown stock** | `discontinued` SKUs are excluded completely at load time. SKUs missing from `inventory.csv` (`SKU1071`–`SKU1100`) are marked `stock_status="unknown"` and `is_in_stock=False`. | Discontinued items cannot be sold; missing inventory is never silently assumed deliverable, so unknown-stock items never outrank verified `in_stock` products. |
| **B7 — Historical search signals** | `sponsored: true` events are excluded (`0.0`). Organic `search` `add_to_cart` (`2.0`) and `click` (`1.0`) feed both query affinity and global popularity; `browse` events (`0.5` / `0.2`) feed global popularity only. Scores are `log1p`-damped and scaled to `[0, 1]`. | Separates organic relevance from paid placements and browsing noise while keeping popularity as a bounded supporting signal (`1.2 * query_aff + 0.35 * global_pop`). |

---

## 7. Installation & Execution

### Setup
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### Run the Streamlit App
```powershell
streamlit run app.py
```

### Run the Batch Search CLI
```powershell
python src/thelawala_search/batch.py --input path/to/queries.txt --output path/to/results.jsonl
```
Output format (one JSON object per line, preserving query text and order, at most 10 SKUs):
```json
{"query": "milk", "results": ["SKU0001", "..."]}
{"query": "oil under 200", "results": ["SKU0024", "..."]}
```

### Run Automated Tests
```powershell
python -m pytest tests/ -v
```
All **29 tests** cover data loading/validation, query parsing, search-log signals, business rules B1–B7, batch CLI output contracts, all 23 required search scenarios, and a 20,000-product scalability test.

---

## 8. Performance Observations

Measured locally on Python 3.11.5 (`.venv`):
- **Supplied Catalog (1,088 active/unknown SKUs, 6,500 log records):**
  - Data load: `152.8 ms` | Log load: `212.6 ms` | Index build: `202.2 ms`
  - Peak traced memory: `3.04 MB`
  - Query latency across 20 queries: **mean `0.411 ms`, P95 `0.630 ms`**
- **20,000-Product Synthetic Catalog:**
  - Index build: `768.6 ms`
  - Query latency across 20 queries: **mean `5.908 ms`, P95 `12.207 ms`**

---

## 9. Known Limitations & Future Improvements

1. **Duplicate `(name, brand, size)` SKUs:** The catalog contains 251 `(name, brand, size)` duplicate groups across suppliers; currently all matching SKUs can appear in the top 10 rather than deduplicating or grouping by lowest price.
2. **Static alias table:** Telugu/Hindi mappings in `query_parser.py` are explicit dictionary rules; unseen transliterations rely on RapidFuzz character similarity (`>= 82`).
3. **Relevance evaluation:** Search quality has been verified against all 23 scenario assertions and business rules; adding a human-labelled query-SKU benchmark would enable formal `Precision@10` and `NDCG@10` tracking.
4. **Fuzzy scaling:** Vocabulary-level RapidFuzz matching is fast at 20,000 products (`~5.9 ms` mean), though a much larger, noisier vocabulary could benefit from a BK-tree or length-bucketed prefilter.
