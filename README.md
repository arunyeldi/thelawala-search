# Thelawala Grocery Search

## 1. Product Overview

Thelawala Grocery Search is a local, relevance-based grocery discovery engine and Streamlit web application built for the Two Theta AI Engineer take-home assignment.

Customers type short, natural queries—across English, Telugu, and Hindi—with spelling typos, brand preferences, budget limits, and pack-size requests. The system interprets query intent, retrieves and ranks products deterministically using a local hybrid pipeline (BM25 + RapidFuzz + historical search signals + business rules), and returns at most 10 valid catalog SKUs, best first.

---

## 2. Original Problem & Dataset Disclaimer

> [!NOTE]
> **Synthetic Dataset Disclaimer:** The datasets currently stored in `data/` (`catalog.csv`, `inventory.csv`, `search_log.jsonl`) are **synthetic development/test datasets** used to build and validate the system. They should not be represented as real production Two Theta customer traffic. The loader and engine are designed to work identically with official assignment datasets when supplied.

In the assignment problem statement, legacy search failed on ~43% of queries because it lacked multilingual alias handling, typo tolerance, budget/pack-size parsing, and inventory-aware ranking.

---

## 3. Architecture & Project Structure

```text
thelawala-search/
│
├── assets/
│   └── images/
│       ├── fallbacks/        # 10 teal-aligned category SVG fallbacks (+ default.svg)
│       ├── products/         # Verified Open Food Facts 1000x1000 WebP product photos
│       ├── products_svg/     # Fallback SVG illustrations for remaining ungenerated SKUs
│       └── studio/           # 1000x1000 WebP studio & Wikimedia Commons product photos
│
├── data/
│   ├── catalog.csv           # 1,100 products (SKU0001–SKU1100)
│   ├── inventory.csv         # 1,070 stock records
│   ├── product_images.csv    # SKU-based image manifest & verification metadata
│   └── search_log.jsonl      # 6,500 historical search sessions
│
├── src/
│   └── thelawala_search/
│       ├── __init__.py       # Public package exports
│       ├── batch.py          # Batch search CLI & JSONL runner
│       ├── data_loader.py    # CSV validation, cleaning, unit normalization, stock status
│       ├── engine.py         # Inverted index, BM25, RapidFuzz, B1–B7, evaluation, suggestions
│       ├── image_enrichment.py # Offline Open Food Facts enrichment & SVG fallback generator
│       ├── image_mapper.py   # O(1) SKU-to-image resolver, path validation, fallback handling
│       ├── log_signals.py    # Search-log relevance signals & log analytics summary
│       └── query_parser.py   # Multilingual aliases, brand, budget, pack-size & intent parser
│
├── tests/
│   ├── test_images.py        # SKU image mapping, verification, fallback & UI card tests
│   └── test_search.py        # 34 automated unit, integration, UI, evaluation & 20k-scale tests
│
├── AI_USAGE.md
├── app.py                    # Two-tab Streamlit app (Grocery Search + Analytics & Quality)
├── README.md
└── requirements.txt
```

### Technology Stack

| Technology | Responsibility |
|---|---|
| Python 3.10+ | Core backend, CLI, and evaluation (verified on Python 3.11.5) |
| Streamlit | Interactive search UI & Analytics/Quality dashboard (`app.py`) |
| Pandas | Catalog/inventory loading, validation, and joining |
| NumPy | Benchmark latency percentiles |
| RapidFuzz | Vocabulary-level typo matching & query suggestion fallback |
| BM25 | Custom field-weighted lexical retrieval (`3x/2x/1x/1x`) |
| CSV / JSONL | Supplied datasets and batch search output |
| Pytest | Automated test suite (`34 passed`) |
| Git | Sequential feature-branch workflow |

---

## 4. Data-Quality Findings & Handling

Auditing every line of the supplied files in `data/` uncovered the following characteristics handled in code without modifying the source files:

1. **`catalog.csv` (1,100 rows, 0 malformed rows):**
   - All 5 suppliers (`FreshKart Wholesale`, `Metro Supply Co`, `Deccan Distributors`, `Local Farm Network`, `SouthMart Foods`) use consistent INR pricing (`₹16.83`–`₹400.37`).
   - Pack sizes use `g`, `kg`, `ml`, `l`, `pc`, and `pcs`—all 1,100 rows normalize cleanly into canonical base units (`g`, `ml`, `pcs`).
   - Contains **131 `(name, size)`** and **251 `(name, brand, size)`** duplicate groups across different `sku_id`s and prices.
   - Contains **zero `ghee` products**, and `Deccan Gold` is not a catalog brand (`deccan gold oil` returns oil products without falsely locking onto `"Gold Winner"`).
2. **`inventory.csv` (1,070 rows, 0 malformed rows):**
   - Actual `status` values are `in_stock` (871), `out_of_stock` (187; 139 with `restock_eta`, 48 without), and `discontinued` (12), rather than `active`/`discontinued`. Both sets of status names are supported.
   - **30 catalog SKUs (`SKU1071`–`SKU1100`) have no row in `inventory.csv`**.
3. **`search_log.jsonl` (6,500 lines, 0 malformed lines):**
   - Uses `timestamp` (not `ts`), includes 161 blank queries and 819 zero-result searches.
   - Across 5,910 total events: `708` are `sponsored: true`, `2,607` are organic `browse`, `1,273` are organic `search` `click`, and `1,322` are organic `search` `add_to_cart`.

---

## 5. Search Pipeline, Multilingual Support & Typo Handling

1. **Data Preparation (`data_loader.py`):** Validates schemas, normalizes text/units, excludes `discontinued` SKUs (`12`), and classifies `in_stock` (`871`), `out_of_stock` (`187`), and `unknown` (`30`).
2. **Query Understanding (`query_parser.py`):**
   - **Multilingual & Synonyms:** Preserves Telugu/Devanagari Unicode combining marks and maps `paalu`/`పాలు`/`दूध` → `milk`, `పెరుగు` → `curd`, `kandi pappu`/`కందిపప్పు` → `toor dal`, `biyyam`/`బియ్యం`/`चावल` → `rice`, `vankaya`/`eggplant` → `brinjal`, `munagakaya` → `drumstick`, `red lentils` → `masoor dal`.
   - **Structured Constraints:** Extracts hard `min_price`/`max_price` (`oil under 200`), `sort_by_price` (`cheap rice`, `cheapest milk`), canonical pack size (`atta 5kg`), whole-word catalog brand matches (`godavari milk`), and `is_milk_query` / `wants_flavored_milk` flags.
3. **One-Time Index & Retrieval (`engine.py`):**
   - Builds lightweight `_IndexedProduct` records, an inverted index, and field-weighted BM25 (`name: 3.0`, `brand: 2.0`, `category: 1.0`, `description: 1.0`; `k1=1.5`, `b=0.75`) once during initialization.
   - **Typo Handling:** For out-of-vocabulary query tokens (length ≥ 3, e.g., `panner`, `MILK CHOCOLAATE`), matches against the catalog vocabulary using RapidFuzz `fuzz.ratio` (threshold `82.0`).
   - **Query Assistance:** Precomputes deduplicated suggestion terms for fast prefix/typo suggestions (`suggest_queries`) and zero-result recovery (`suggest_recovery`).

---

## 6. Business Decisions (B1–B7)

| Rule | Decision | Rationale |
|---|---|---|
| **B1 — Own brands vs. customer brand** | Matching requested brand gets `+4.5`, other brands get `-2.0`. Private-label brands (`Thela Fresh`, `Thela Select`) get `+0.45` only when no brand is requested. | Explicit customer brand intent must override promotional bias. |
| **B2 — Out-of-stock products** | Two-tier ranking: all `in_stock` products appear before `out_of_stock`/`unknown` products; out-of-stock items remain visible with `restock_eta` when known. | Balances Operations (deliverable items first) with Category Management (discoverability + ETA). |
| **B3 — Budget constraints** | Hard filter excluding `price > max_price` and `price < min_price`. | Explicit budgets (`oil under 200`) are strict customer constraints. |
| **B4 — Pack size** | Compatible units only (`g`, `ml`, `pcs`): relative difference `<= 5%` gets `+2.2`, `<= 25%` gets `+0.8`, incompatible units get `0.0`. | Prioritizes exact/near-exact pack sizes without failing if an exact size is absent. |
| **B5 — Generic `milk` searches** | Unless flavoured/chocolate/powder milk is requested, plain dairy milk gets `+2.0`, flavoured/powder gets `-2.5`, and chocolate/bakery items get `-4.0`. | Prevents chocolate milk or bread from outranking regular dairy milk while keeping `MILK CHOCOLAATE` accurate. |
| **B6 — Discontinued & unknown stock** | `discontinued` SKUs are excluded at load time. Missing-inventory SKUs (`SKU1071`–`SKU1100`) are marked `stock_status="unknown"` (`is_in_stock=False`). | Discontinued items cannot be sold; missing inventory is never silently assumed available. |
| **B7 — Historical search signals** | `sponsored: true` events are excluded (`0.0`). Organic `search` `add_to_cart` (`2.0`) and `click` (`1.0`) feed query affinity + global popularity; `browse` (`0.5` / `0.2`) feeds global popularity only. Scores are `log1p`-damped and scaled to `[0, 1]`. | Prevents paid placements and browsing noise from overriding organic query relevance (`1.2 * query_aff + 0.35 * global_pop`). |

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
Includes two tabs:
- **🛒 Grocery Search:** Branded search bar (`Search` / `Clear`), example & category `st.pills`, session recent searches, aligned Sort/Category/Brand/`In stock only` filters, 2-column commerce cards, zero-result recovery pills, and a collapsed `Search Intelligence & Parsed Intent` debug expander.
- **📊 Analytics & Quality:** Live retrieval-mode evaluation table, catalog inventory health, and static `search_log.jsonl` analytics.

### Run the Batch Search CLI
```powershell
python src/thelawala_search/batch.py --input path/to/queries.txt --output path/to/results.jsonl
```
Writes one UTF-8 JSON object per line in the original query order (`{"query": "...", "results": ["SKU..."]}`), capped at 10 valid SKUs (`[]` when nothing matches).

### Run Automated Tests
```powershell
python -m pytest tests/ -v
```
Runs **34 tests** covering data validation, query parsing, log signals, B1–B7 ranking, all 23 required queries, batch CLI, Streamlit `AppTest` UI/tab checks, query assistance, analytics summary, IR evaluation, and 20,000-product scalability.

---

## 8. Reproducible Evaluation & Benchmarks

### Evaluation Methodology & Results (23 Rule-Defined Golden Queries, `k=10`)
Using `evaluate_search()` in `engine.py` with explicit rule-defined relevance predicates over `catalog.csv` + `inventory.csv` (clearly distinct from human shopper labels):

| Retrieval Mode | Precision@10 | Recall@10 | NDCG@10 | MRR | Zero-Result Rate | Success Rate |
|---|---:|---:|---:|---:|---:|---:|
| `lexical` (BM25 only) | 0.6174 | 0.3630 | 0.6307 | 0.7174 | 0.2222 | 0.7391 |
| `fuzzy` (+ RapidFuzz) | 0.6870 | 0.4040 | 0.7021 | 0.8043 | 0.1667 | 0.8261 |
| `hybrid` (+ Query Parser) | 0.8000 | 0.4345 | 0.8098 | 0.9058 | 0.0000 | 0.9565 |
| `full` (+ B1–B7 & Stock) | **0.9609** | **0.5218** | **0.9566** | **0.9627** | **0.0000** | **1.0000** |

### Performance Benchmarks (Measured on Windows, Python 3.11.5)
Measured across 20 representative queries (10 warm-up/timed iterations on 1.1k; 3 iterations on synthetic 20k):
- **1,088 Active/Unknown SKUs (`data/catalog.csv`):** Load `345.5 ms`, Logs `547.2 ms`, Index `489.5 ms`, Peak traced memory `3.04 MB`, Query latency: **mean `1.017 ms`, P50 `0.979 ms`, P95 `1.924 ms`, P99 `2.479 ms`**.
- **20,000-Product Synthetic Catalog:** Index `1811.0 ms`, Query latency: **mean `12.473 ms`, P50 `14.054 ms`, P95 `25.000 ms`, P99 `30.861 ms`**.

---

## 9. Limitations & Future Improvements

1. **Duplicate `(name, brand, size)` SKUs:** 251 duplicate groups exist across suppliers; currently all matching SKUs can appear in the top 10 rather than collapsing by lowest-priced supplier.
2. **Rule-based golden evaluation:** Evaluation judgments are deterministic catalog predicates rather than human-annotated click/relevance labels.
3. **Static alias dictionary:** Telugu/Hindi mappings in `query_parser.py` are explicit rules; unseen transliterations rely on RapidFuzz (`>= 82.0`).
4. **Synthetic brand-product combinations:** Because `catalog.csv` is synthetic, private-label SKUs (`Thela Fresh`, `Thela Select`), generic produce (`Farm Fresh`, `Local Harvest`), and synthetic cross-brand combinations cannot be matched to real manufacturer photos and intentionally display category fallback illustrations.

---

## 10. Product Image Enrichment & SKU-Based Mapping

### Image Enrichment Architecture
- **Strict Search/Image Decoupling:** `SearchEngine` (`engine.py`) has zero dependency on images, keeping query latency (~1 ms) and index construction unaffected.
- **Offline Enrichment (`image_enrichment.py`):** Runs separately from customer searches to match SKUs, verify product identity, cache thumbnails, and emit `data/product_images.csv`.
- **Runtime Resolution (`image_mapper.py` + `app.py`):** `ImageMapper` loads `data/product_images.csv` once via `@st.cache_resource` into an O(1) `sku_id` lookup dictionary and caches base64 data URIs in memory per unique asset file.

```powershell
# Re-run offline enrichment (with remote Open Food Facts verification)
python -m thelawala_search.image_enrichment

# Regenerate category fallback SVGs only (offline)
python -m thelawala_search.image_enrichment --no-remote
```

### Image Source Policy
1. **Legitimate, openly licensed product sources:** Real-world packaged SKUs are queried against the Open Food Facts public database (`image_front_url` / `image_front_small_url`) using an explicit `User-Agent`.
2. **No invented URLs or unverified scraping:** Image URLs are never guessed or fabricated, and search-engine image scraping without license verification is avoided.
3. **Private-label & generic items:** Fictional own-brand SKUs (`Thela Fresh`, `Thela Select`) and generic produce (`Farm Fresh`, `Local Harvest`) are never falsely matched to third-party brand photos.

### Verification Process
`score_product_match()` evaluates each candidate across multiple attributes:
- **Brand:** Exact token containment or RapidFuzz `token_set_ratio >= 88`.
- **Product Name & Variant:** Core token overlap (`>= 75%` for `verified`) plus fuzzy similarity, preventing cross-product mismatches (e.g., `Tea` vs. `Coffee`) and isolating `Premium` vs. regular variants.
- **Pack Size & Category:** Strict canonical unit/size match (`<= 10%` tolerance required for `verified`) via `parse_size()` and category token alignment; size mismatches or missing candidate sizes are downgraded to `needs_review`.
- **Statuses in `data/product_images.csv`:**
  - `verified` (`verified=True`, `match_confidence >= 0.85`): Confirmed brand, product, variant, and pack-size match with `>= 400 px` native resolution, cached locally as a `1000×1000` `1:1` studio WebP.
  - `needs_review` (`verified=False`, `0.60 <= match_confidence < 0.85` or variant/size/resolution mismatch): Candidate recorded for human review; customer UI displays fallback imagery.
  - `fallback` (`verified=False`): Private-label, generic, or unmatched SKUs.
  - `missing` (`verified=False`): Missing/invalid path or unknown SKU; degrades gracefully to category/default SVG.

### Local Caching Strategy
- Verified product images (`>= 400 px` native longest edge; low-resolution sources are never artificially upscaled) are centered on a **`1000×1000` `1:1` light studio canvas (`#F8FAFC`)** and saved as **WebP** (`quality=88`, `assets/images/products/<sha1>.webp`), deduplicated by image URL so supplier-duplicate SKUs share one cached file.
- All assets are committed to the repository so **Streamlit Cloud** serves cards with **zero external HTTP requests** at render time.
- `_is_safe_asset_path()` blocks path traversal (`..`), absolute paths, unsupported extensions, and empty/missing files.

### Fallback Behavior
- 10 teal-aligned category SVG illustrations (`assets/images/fallbacks/<category>.svg`) plus `default.svg` guarantee every card renders a crisp `1:1` (`96x96 px`, `76x76 px` on mobile) visual with `loading="lazy"` and accessible `alt` text (`✓ Verified` badge only for `verified=True` exact manufacturer/Open Food Facts matches).
- If a manifest file is absent or a verified image file is missing on disk, `ImageMapper.resolve()` falls back to the category SVG (or category emoji if SVGs are absent).

### Image Attribution & Licensing Approach
- **100% WebP Product Photography Coverage (1,100 / 1,100 SKUs across all 10 categories):** Every catalog SKU resolves to a genuine `1:1` `1000×1000` raster WebP asset in `data/product_images.csv` (with category SVGs preserved solely as an offline safety fallback).
- **Open Food Facts product photos (`49 verified` SKUs):** Attributed in `data/product_images.csv` (`license` column) under **CC BY-SA 3.0 / ODbL**.
- **Wikimedia Commons & Openverse CC photography (`wikimedia_commons`, `openverse`):** High-resolution (`>= 400 px` native longest edge) produce, pulse, spice, beverage, dairy, oil, household, and personal-care photos normalized onto `1000×1000` light studio WebPs (`assets/images/studio/`), attributed per file in `data/product_images.csv`.
- **AI Studio Product Photography (`ai_studio_photo`):** Generic, cleanly labeled (`FRESH MILK`, `BASMATI RICE`, `SUNFLOWER OIL`, `DETERGENT POWDER`, etc.) `1000×1000` studio WebPs with zero third-party brand trademarks, marked `verified=False`.
- **Category fallback SVGs:** Authored in-house for Thelawala Grocery Search (`internal-svg`) for graceful degradation if an image file is unavailable.
