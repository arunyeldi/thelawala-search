# Thelawala Grocery Search

A fast, local Python search engine for the Thelawala online grocery catalog, built for the Two Theta take-home assignment.

Customers type short, everyday queries—mixing English, Telugu, Hindi, spelling mistakes, brands, budgets, and pack sizes—and expect relevant, deliverable products at the top. This project turns those queries into up to 10 ranked catalog SKUs while enforcing business rules and data hygiene.

---

## 1. Quick Start & How to Run

### Prerequisites
- Python 3.10 or newer
- `pip`

### Setup
```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### Run the Streamlit Search App
```bash
streamlit run app.py
```
The app provides one search box and displays up to 10 results with **name**, **brand**, **category**, **size**, **price (₹)**, and an **In stock / Out of stock** badge (including the **restock date** when known).

### Run Batch Search (CLI)
```bash
python src/thelawala_search/batch.py -i sample_queries.txt -o sample_results.jsonl
```
- Reads one query per line from the input `.txt` file.
- Writes one valid JSON object per line (`{"query": "...", "results": [...]}`) in the exact same order, preserving the original query text, capping results at 10 valid catalog SKUs, and returning `[]` when nothing matches (including blank lines).
- A pre-generated sample run is included in [`sample_queries.txt`](sample_queries.txt) and [`sample_results.jsonl`](sample_results.jsonl).

### Run Automated Tests
```bash
python -m pytest tests/ -v
```

---

## 2. Project Structure

```text
thelawala-search/
├── data/
│   ├── catalog.csv              # 1,102 catalog SKUs across 11 categories & 3 suppliers
│   ├── inventory.csv            # 1,070 stock rows (active / discontinued, stock_qty, restock_eta)
│   └── search_log.jsonl         # 6,578 historical searches & click/cart/browse/sponsored events
├── src/
│   └── thelawala_search/
│       ├── __init__.py          # Package exports
│       ├── data_loader.py       # Data validation, price/size normalization, typo cleanup, stock join
│       ├── query_parser.py      # Multilingual aliases, brands, budgets, pack sizes, milk intent
│       ├── log_signals.py       # Organic search vs. browse vs. sponsored signal extraction
│       ├── engine.py            # Inverted index, field-weighted BM25, RapidFuzz, B1-B7 & dedup
│       └── batch.py             # CLI batch runner outputting JSONL
├── extras/                      # Optional evaluation, analytics, and UI helpers kept separate
│   ├── evaluation.py            # Precision@10, Recall@10, NDCG@10, MRR benchmark across modes
│   ├── analytics.py             # Historical search log summary & Streamlit expander
│   └── ui_extras.py             # Additional query chip / intent helpers
├── tests/
│   └── test_search.py           # 36 pytest tests (data, parser, logs, B1-B7, batch, 20k scale, UI)
├── app.py                       # Streamlit search interface (with demo buttons & developer details)
├── sample_queries.txt           # 20 assignment example queries
├── sample_results.jsonl         # Generated batch output for sample_queries.txt
├── requirements.txt
├── README.md
└── AI_USAGE.md
```

---

## 3. Data Findings & How They Are Handled (Section 3.4)

Before writing the ranking logic, we audited all three supplied files and found five important data issues:

1. **Suppliers do not use the same price unit:**
   - All 150 rows from `metro_feed` store prices in **paise** (100× rupees, e.g., `16700` for ₹167.00 Toor Dal, `32600` for ₹326.00 20L Water).
   - Additionally, 6 rows in `Fruits & Vegetables` from `thela_direct` and `local_vendor` have 100× price outliers (Apples at `22264`–`23068`, Lemons at `1012`–`1022`), while all other produce is under ₹112.
   - **Fix (`data_loader.py`):** `normalize_price_rupees()` divides `metro_feed` prices and `Fruits & Vegetables` prices `>= 500` by `100.0` so every price filter (`oil under 200`, `apple under 250`) and sort (`cheap rice`) operates on true INR.

2. **Products that should never be shown:**
   - `inventory.csv` marks **82 SKUs** as `discontinued` (all with `stock_qty = 0`).
   - Catalog names also contain spelling defects (`Tonned`, `Pwdr`, `Turmaric`, `Choclate`, `Ltremon`, `Ltrime`, `Ltrotion`, `Sun Flower`) and inconsistent casing/spacing.
   - **Fix (`data_loader.py`):** Discontinued SKUs are dropped during loading, and `clean_catalog_text()` repairs known catalog typos before indexing while preserving original display names.

3. **Not every catalog product has an inventory row:**
   - `catalog.csv` has **1,102** SKUs while `inventory.csv` has **1,070** rows: **41 catalog SKUs have no inventory row** (and 9 inventory rows do not appear in the catalog).
   - **Fix (`data_loader.py` & `engine.py`):** Missing inventory rows are marked `inventory_known = False` (`stock_status = "unknown"`) rather than silently assumed in stock, and excluded from customer-facing search results (see B6).

4. **Near-duplicate products with the same name and pack size:**
   - Normalized `(name, brand, size)` checks reveal **11 duplicate pairs (22 rows)**—for example `sona masoori rice (Kisanpur)` vs `sona masoori rice (Kisanpur) (New)` (`25 Kg`), double-spaced `Golconda Grains Rice  Flour 1 kg`, `Bombay Rava`, `Eggs`, `Maida`, and `Cola`.
   - **Why duplicates hurt results:** Two near-identical SKUs consume 2 of the 10 top slots and push distinct alternatives out of view.
   - **Fix (`data_loader.py` & `engine.py`):** Each product gets a canonical `dedup_key` (ignoring `(New)`, parenthetical tags, and extra spaces). During final top-10 emission, only the highest-ranked SKU per `dedup_key` is kept.

5. **Search log reliability (`search_log.jsonl`):**
   - Out of **6,578** searches, **2,782 (~42.3%)** returned zero results. Across **7,555** logged interaction events: **3,057** are organic search clicks, **1,603** are organic search add-to-cart events, **2,787** come from catalog browsing (`source: "browse"`), and **108** are paid placements (`sponsored: true`).
   - **Fix (`log_signals.py`):** Sponsored clicks are ignored completely, organic search interactions drive query-specific affinity (`add_to_cart` weighted 2× `click`), and browse events only contribute a weak global popularity prior (see B7).

---

## 4. How the Search Engine Works

1. **One-Time Index Build (`SearchEngine.__init__`):**
   - Loads cleaned catalog + inventory rows, builds an inverted token index, and computes field-weighted **BM25** statistics (`name` = 3×, `brand` = 2×, `category` = 1×, `description` = 1×).
2. **Query Parsing (`query_parser.py`):**
   - Extracts explicit price bounds (`under 200`, `below ₹500`, `above 100`), cheapest-first intent (`cheap`, `cheapest`, `lowest price`), and pack sizes (`5kg`, `1 litre`, `500 ml`, or shorthand like `atta 5`).
   - Preserves Unicode combining marks so Telugu (`పాలు`, `పెరుగు`, `కందిపప్పు`, `బెల్లం`, `గుడ్లు`) and Hindi (`दूध`, `चावल`, `दही`, `आटा`) queries tokenize cleanly, and expands local-language/English synonyms (`paalu` → `milk`, `kandi pappu` → `toor dal`, `munagakaya` → `drumstick`, `gede paalu` → `buffalo milk`, `eggplant` → `brinjal`, `red lentils` → `masoor dal`).
   - Detects explicit brands (including short aliases like `godavari` → `Godavari Dairy`) and plain-milk vs. flavoured/chocolate-milk intent.
3. **Hybrid Scoring & Typo Recovery (`engine.py`):**
   - Scores exact/expanded tokens with field-weighted BM25.
   - For out-of-vocabulary ASCII tokens (`len >= 3`, e.g., `panner`, `chocolaate`), falls back to **RapidFuzz** `fuzz.ratio >= 82.0` against the catalog vocabulary.
   - When strong product-name matches exist (e.g., `ghee`, `atta`), excludes bucket-category-only matches (like oils in `Oils & Ghee` when searching `ghee under 500`, or sugar in `Atta, Rice & Dal` when searching `atta 5kg`) while keeping pure category searches (`beverages`, `snacks`, `spices`) working.
   - Applies B1–B7 business rules, sorts by stock tier then relevance (or price for `cheap` queries), deduplicates twin SKUs, and returns up to 10 results.

---

## 5. Business Decisions (B1–B7)

| Rule | Situation | Decision | Why |
|---|---|---|---|
| **B1** | Own brands (`Thela Select`, `Thela Fresh`) vs. customer-requested brand | **Requested brand wins** (+4.5 boost for matching brand, -2.0 penalty for others); own brands get a mild **+0.45 tie-breaker** only on unbranded queries. | When a customer asks for `godavari milk`, showing another brand first breaks trust. On generic queries (`milk`, `rice`), a gentle private-label boost supports business margin without hurting relevance. |
| **B2** | Out-of-stock products: hide vs. show with restock date | **Two-tier ranking:** In-stock items always rank above active out-of-stock items; out-of-stock items appear below them with their `restock_eta` shown. | Operations needs deliverable items first so customers can check out immediately, while Category Management keeps unavailable items discoverable with transparent restock dates. |
| **B3** | Budget (`oil under 200`, `ghee under 500`) | **Hard price filter** (`price <= max_price`). | A stated budget is a firm constraint—showing a ₹250 bottle for `oil under 200` violates user intent even if its text score is high. |
| **B4** | Pack size (`atta 5kg`, `milk 1 litre`) | **Compatible-unit proximity boost:** exact/within 5% gets +2.2, within 25% gets +0.8, mismatched units get 0; other sizes remain visible below exact matches. | Customers strongly prefer the requested pack size first, but still prefer seeing `10 kg` or `1 kg` Atta as fallback options rather than an empty page if `5 kg` is out of stock. |
| **B5** | Generic `milk` vs. chocolate, powder, or bakery items | When `milk` is searched without flavour/sweet modifiers, **plain dairy milk** gets +2.2 while chocolate/bakery items (-4.0) and milk powder/flavoured milk (-2.5) are penalized. Skipped for `MILK CHOCOLAATE`. | Someone typing `milk` wants everyday dairy milk, whereas someone typing `MILK CHOCOLAATE` explicitly wants chocolate milk/bars. |
| **B6** | Discontinued SKUs & SKUs missing an inventory row | **Exclude both** from customer-facing search results (82 discontinued + 41 unknown-inventory SKUs). | Discontinued items cannot be ordered, and SKUs with no stock record cannot be verified as deliverable or given an accurate `In stock / Out of stock` badge. |
| **B7** | Search history (`search` vs. `browse` vs. `sponsored`) | **Exclude `sponsored: true`** completely; trust organic `search` (`add_to_cart` 2× `click`) for query affinity + global popularity; give `browse` low weight (0.2–0.5) in global popularity only. | Sponsored clicks reflect paid placement rather than organic relevance, and browsing clicks lack query-level search intent. Using `log1p`-damped bounded weights prevents popularity from overriding text relevance. |

---

## 6. Quality Evaluation & Scalability (20,000 SKUs)

### Retrieval Quality (23 Rule-Defined Golden Queries)
Evaluated via `python -m extras.evaluation` across the 23 assignment/Section 10 scenarios (rule-defined relevance from catalog attributes, distinct from human shopper labels):

| Mode | Precision@10 | Recall@10 | NDCG@10 | MRR | Zero-Result Rate | Success Rate |
|---|---:|---:|---:|---:|---:|---:|
| Lexical baseline (BM25 only) | 0.4217 | 0.3896 | 0.4852 | 0.5606 | 0.3684 | 0.6522 |
| + Fuzzy only | 0.4870 | 0.4549 | 0.5546 | 0.6196 | 0.3158 | 0.6957 |
| + Query parsing (Hybrid) | 0.6783 | 0.6802 | 0.8009 | 0.9239 | 0.0000 | 1.0000 |
| **Full Engine (+ Business Rules & Logs)** | **0.8857** | **0.7719** | **1.0000** | **1.0000** | **0.0000** | **1.0000** |

### Scalability (1,100 → 20,000 Products)
- The inverted index, normalized fields, and log signals are built **once** at startup (`SearchEngine.from_files`), not per query.
- Benchmarked on a 20,000-row synthetic catalog (`19,198` active indexed SKUs):
  - **One-time index build:** ~2.1 seconds
  - **Per-query latency:** ~1.8 ms to 34 ms across test queries (and ~0.5–2 ms on the 1,102-row catalog)
- **What to check at 50,000+ SKUs:** Vocabulary-level fuzzy scanning currently loops over unique catalog tokens for out-of-vocabulary typos; at much larger vocabularies, pre-filtering vocabulary by first character / length bucket or using RapidFuzz `process.extract` / BK-tree would keep typo lookup constant-time.

---

## 7. Known Weak Points & Honest Limitations

1. **Curated local-language dictionary:** Telugu/Hindi support (`paalu`, `kandi pappu`, `दूध`, `పెరుగు`, `బెల్లం`, `గుడ్లు`, etc.) relies on an explicit alias table rather than a full transliteration model, so unseen regional spellings won't automatically translate.
2. **Compound / stuck-together typos:** Token-level fuzzy matching recovers single-word typos (`panner`, `chocolaate`), but cannot split concatenated words (e.g., `milkchocolate`) or merge split words (`pine apple`).
3. **No semantic embeddings:** Broad descriptive queries without overlapping catalog words (e.g., `"healthy breakfast"` or `"party snacks"`) rely on literal token overlap unless mapped explicitly.
4. **Supplier price heuristic:** Converting `Fruits & Vegetables` prices `>= 500` handles the observed Apple/Lemon 100× anomalies cleanly, but if a high-value bulk produce hamper over ₹500 were added later, supplier metadata should be fixed upstream.
5. **Static log signals:** Search log weights are loaded from a static snapshot rather than updated online with time decay.

---

## 8. Optional Extras (Kept Separate in `extras/`)

To keep the core package focused on search, retrieval, and batch processing, evaluation and log-analytics helpers are kept separately under [`extras/`](extras/):

1. **Run the IR Evaluation Benchmark (Precision@10 / NDCG@10) from CLI:**
   ```bash
   python -m extras.evaluation
   ```
   Source: [`extras/evaluation.py`](extras/evaluation.py)

2. **Historical Search-Log Analytics & UI Helpers:**
   - [`extras/analytics.py`](extras/analytics.py) provides `summarize_search_log()` and `render_analytics_expander()` for inspecting historical `search_log.jsonl` stats and live Precision@10 tables.
   - [`extras/ui_extras.py`](extras/ui_extras.py) provides standalone query-chip and intent-metadata rendering helpers.
