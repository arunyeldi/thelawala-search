# Thelawala Grocery Search

## Table of Contents
- [1. Project Overview](#1-project-overview)
- [2. Technology Stack](#2-technology-stack)
- [3. Project Structure](#3-project-structure)
- [4. Dataset Understanding & Data Findings (Section 3.4)](#4-dataset-understanding--data-findings-section-34)
- [5. Search Architecture](#5-search-architecture)
- [6. Business Decisions and Ranking Strategy (B1–B7)](#6-business-decisions-and-ranking-strategy-b1b7)
- [7. Interactive Search Application](#7-interactive-search-application)
- [8. Batch Search](#8-batch-search)
- [9. Installation and Execution](#9-installation-and-execution)
- [10. Testing & Quality Evaluation](#10-testing--quality-evaluation)
- [11. Performance and Scalability](#11-performance-and-scalability)
- [12. Limitations and Future Improvements](#12-limitations-and-future-improvements)
- [13. Conclusion](#13-conclusion)

---

## 1. Project Overview

Thelawala Grocery Search is a local, relevance-based grocery product search system developed as part of the Two Theta take-home assignment.

The objective is to improve grocery product discovery by understanding how customers naturally search for products rather than relying only on exact product-name matching. In the supplied search logs, **2,782 of 6,578 searches (42.3%)** returned zero results.

Customers search using:
- Product names: `milk`, `rice`, `shampoo`
- Brand names: `godavari milk`, `deccan gold oil`
- Local-language terms: `paalu`, `kandi pappu`, `दूध`, `పెరుగు`, `బెల్లం`, `గుడ్లు`
- Pack sizes: `atta 5kg`, `milk 1 litre`
- Budget and price intent: `oil under 200`, `ghee under 500`, `cheap rice`
- Spelling variations and typos: `panner`, `MILK CHOCOLAATE`

The system processes these queries, identifies relevant products, applies business rules (B1–B7), and returns at most **10 ranked, deliverable SKU IDs**, best first.

The solution includes:
1. A Python search engine for data cleaning, query parsing, retrieval, and ranking.
2. A batch-search CLI script outputting JSONL results.
3. An interactive Streamlit search application.
4. An automated `pytest` suite covering search quality, business rules, batch output, and 20,000-product scale.

---

## 2. Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.10+ | Core application and search logic |
| Streamlit | Interactive search interface (`app.py`) |
| Pandas | Catalogue and inventory loading, cleaning, and joining |
| RapidFuzz | Typo-tolerant fuzzy string matching (`fuzz.ratio`) |
| BM25 | Field-weighted lexical product ranking |
| CSV / JSONL | Catalogue, inventory, historical search logs, and batch output |
| Pytest | Automated unit, integration, scale, and UI testing |
| Git | Version control |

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
│       ├── __init__.py
│       ├── batch.py
│       ├── data_loader.py
│       ├── engine.py
│       ├── log_signals.py
│       └── query_parser.py
│
├── extras/
│   ├── __init__.py
│   ├── analytics.py
│   ├── evaluation.py
│   └── ui_extras.py
│
├── tests/
│   └── test_search.py
│
├── AI_USAGE.md
├── app.py
├── README.md
├── requirements.txt
├── sample_queries.txt
└── sample_results.jsonl
```

### Module responsibilities

| File | Responsibility |
|---|---|
| `app.py` | Streamlit search interface with single search box, demo buttons, and product cards |
| `src/thelawala_search/batch.py` | Batch CLI runner reading queries from `.txt` and writing JSONL output |
| `src/thelawala_search/engine.py` | One-time inverted index, BM25 + RapidFuzz retrieval, precision guards, B1–B7 rules, and deduplication |
| `src/thelawala_search/data_loader.py` | Loads, validates, cleans typos, normalizes prices/sizes, and joins catalogue + inventory |
| `src/thelawala_search/query_parser.py` | Extracts budgets, pack sizes, brands, cheapest intent, and multilingual aliases |
| `src/thelawala_search/log_signals.py` | Extracts bounded organic search and browse signals while excluding sponsored events |
| `extras/evaluation.py` | Reproducible IR benchmark (`Precision@10`, `Recall@10`, `NDCG@10`, `MRR`) across retrieval modes |
| `extras/analytics.py` | Historical search-log summary helper |
| `tests/test_search.py` | 36 automated tests validating data care, search quality, B1–B7, batch output, UI, and 20k scale |
| `AI_USAGE.md` | Documents AI tools used and manual verification performed |

---

## 4. Dataset Understanding & Data Findings (Section 3.4)

The implementation uses the three datasets supplied with the assignment and addresses five specific data issues discovered during auditing:

### 4.1 `catalog.csv` (1,102 rows, 11 categories, 3 suppliers)
- **Supplier price unit mismatch:** All **150** rows from `metro_feed` store prices in **paise** (100× rupees, e.g. `16700` for ₹167.00 Toor Dal). In addition, **6** `Fruits & Vegetables` rows from `thela_direct` and `local_vendor` have 100× outliers (Apples at `22264`–`23068`, Lemons at `1012`–`1022`), while normal produce is under ₹112. `normalize_price_rupees()` divides `metro_feed` prices and `Fruits & Vegetables` prices `>= 500` by `100.0` so all budgets and price sorts run on INR.
- **Inconsistent casing and typos:** Product names contain spelling defects (`Tonned`, `Pwdr`, `Turmaric`, `Choclate`, `Ltremon`, `Ltrime`, `Ltrotion`, `Sun Flower`) and inconsistent casing/whitespace. `clean_catalog_text()` repairs these at index time while keeping original display names intact.
- **Near-duplicate `(name, brand, size)` pairs:** Normalized checks reveal **11 duplicate pairs (22 rows)**—such as `sona masoori rice (Kisanpur)` vs. `sona masoori rice (Kisanpur) (New)` (`25 Kg`) and double-spaced `Golconda Grains Rice  Flour 1 kg`. If left unhandled, duplicate entries consume 2 of the top 10 slots and push distinct alternatives down. A canonical `dedup_key` ensures only the best-ranked SKU per twin appears in top-10 results.

### 4.2 `inventory.csv` (1,070 rows)
- **Discontinued products:** **82** rows are marked `discontinued` (all with `stock_qty = 0`). These are excluded during loading so they are never shown.
- **Missing stock rows:** **41** catalog SKUs have no row in `inventory.csv` (and 9 inventory rows do not appear in the catalog). Missing rows are marked `inventory_known = False` (`stock_status = "unknown"`) rather than assumed in stock, and excluded from search results (see B6).
- **Restock dates:** **59** active out-of-stock SKUs carry a `restock_eta`, which is surfaced in the Streamlit UI.

### 4.3 `search_log.jsonl` (6,578 searches, 7,555 interaction events)
- **Zero-result baseline:** **2,782** searches (**42.3%**) had `results_count = 0`.
- **Signal reliability:** Across **7,555** events, **3,057** are organic search clicks, **1,603** are organic search add-to-carts, **2,787** are catalog `browse` events, and **108** are `sponsored: true` placements. Sponsored events are ignored completely, organic search events drive query affinity + global popularity, and browse events contribute only weak global popularity (see B7).

---

## 5. Search Architecture

The system uses a local hybrid search approach combining field-weighted BM25 retrieval, structured query parsing, vocabulary-level fuzzy matching, precision guards, and business-rule ranking.

### Search pipeline

```text
       Customer Query
              |
              v
        Query Parser  (budgets, pack sizes, brands, Unicode Telugu/Hindi/English aliases)
              |
              v
    Candidate Retrieval & Scoring
      ├── Field-Weighted BM25 (Name 3x, Brand 2x, Category 1x, Description 1x)
      └── RapidFuzz Fallback (fuzz.ratio >= 82 on out-of-vocabulary ASCII tokens)
              |
              v
    Hard Filters & Precision Guards
      ├── Hard budget filter (B3)
      ├── Bucket-category guard (drops category-only hits when >= 3 name matches exist)
      ├── Multi-word full-coverage guard (when >= 3 full matches exist)
      └── Plain milk (B5) & plain rice guards + cheapest relevance floor
              |
              v
     Business Rule Adjustments (B1 brand, B4 pack size, B7 organic log signals)
              |
              v
     Inventory Tiering (In-stock before Out-of-stock) & Twin Deduplication
              |
              v
      Top 10 Products
```

### 5.1 Data preparation and one-time indexing
Catalogue and inventory datasets are loaded, cleaned, normalized, and joined once during engine initialization (`SearchEngine.from_files` / `ThelawalaSearchEngine`). Precomputing normalized fields, weighted term frequencies, IDF values, and inverted-index postings at startup keeps query execution fast (~1 ms on the supplied catalog) and avoids rebuilding on every search.

### 5.2 Query understanding
`query_parser.py` extracts structured intent before retrieval:
- Preserves Unicode combining vowel marks so Telugu (`పాలు`, `పెరుగు`, `కందిపప్పు`, `బెల్లం`, `గుడ్లు`) and Hindi (`दूध`, `चावल`, `दही`, `आटा`) queries tokenize cleanly.
- Expands curated multi-word and single-token aliases (`paalu` → `milk`, `kandi pappu` → `toor dal`, `munagakaya` → `drumstick`, `gede paalu` → `buffalo milk`, `eggplant` → `brinjal`, `red lentils` → `masoor dal`).
- Extracts explicit brands (including short aliases like `godavari` → `godavari dairy`), budget bounds (`under`, `below`, `above`, `<=`, `₹`), pack sizes (`5kg`, `1 litre`, `500 ml`), and cheapest-first intent (`cheap`, `cheapest`, `lowest price`).

### 5.3 BM25-based retrieval
Field-weighted BM25 ranks documents using term frequency, inverse document frequency, and document length:

| Product field | Weight | Reason |
|---|---:|---|
| Product name | 3x | Primary indicator of what the product actually is |
| Brand | 2x | Important for brand-specific queries (`godavari milk`, `deccan gold oil`) |
| Category | 1x | Supports broad category searches (`beverages`, `dairy`, `snacks`) |
| Description | 1x | Provides supplementary matching context |

### 5.4 Fuzzy matching
When a customer types a misspelled ASCII word not found in the inverted index (e.g. `panner`, `MILK CHOCOLAATE`), RapidFuzz (`fuzz.ratio >= 82.0`) matches the unknown token against the catalog vocabulary, preferring matches in product `name` or `brand`.

### 5.5 Precision guards & search-log intelligence
- **Bucket-category guard:** Multi-item category labels like `Oils & Ghee` or `Atta, Rice & Dal` can cause oils to match `ghee` or salt/sugar to match `rice`/`atta`. When `>= 3` candidates match in product `name`, category-only matches are filtered out.
- **Multi-word coverage guard:** For queries like `kandi pappu` (`toor dal`) or `red lentils` (`masoor dal`), when `>= 3` candidates match all non-brand tokens, partial matches (`moong dal`, `chana dal`) are excluded.
- **Rice-derivative guard:** Plain `rice` and `cheap rice` keep grain rice (`Sona Masoori Rice`, `Basmati Rice`) ahead of `Rice Flour`, `Rice Bran Oil`, and `Baby Cereal - Rice`.
- **Search-log signals (`log_signals.py`):** Log-damped (`log1p`) organic search affinity and global popularity act as bounded tie-breakers so historical clicks support relevance without overriding textual match.

---

## 6. Business Decisions and Ranking Strategy (B1–B7)

### 6.1 B1: Customer brand preference versus own brands (`Thela Select`, `Thela Fresh`)
- **Decision:** Explicit customer brand preference wins (**+4.5** boost for matching brand, **-2.0** penalty for other brands). Own brands receive a mild **+0.45** boost only when no brand is specified.
- **Reason:** When someone searches `godavari milk`, showing another brand first hurts customer trust. On unbranded searches (`milk`, `rice`), a gentle own-brand boost supports margin fairly.

### 6.2 B2: Out-of-stock products
- **Decision:** Two-tier ranking—all **in-stock** products appear first, followed by active **out-of-stock** products showing their `restock_eta` when known.
- **Reason:** Operations gets immediately deliverable items at the top of every search, while Category Management keeps temporarily unavailable items discoverable with transparent restock dates.

### 6.3 B3: Budget constraints
- **Decision:** Hard filtering (`price <= max_price` and `price >= min_price`) after INR price normalization.
- **Reason:** A stated budget such as `oil under 200` or `ghee under 500` is a firm customer constraint, not a soft ranking hint.

### 6.4 B4: Pack-size matching
- **Decision:** Compatible-unit proximity boost—sizes within **5%** of the requested pack size get **+2.2**, sizes within **25%** get **+0.8**, and incompatible units get no boost, while other pack sizes remain visible below.
- **Reason:** Customers searching `atta 5kg` see `5 kg` packs first, while `10 kg` or `1 kg` Atta packs remain available if `5 kg` is out of stock.

### 6.5 B5: Generic searches (`milk`)
- **Decision:** Unmodified `milk` queries boost plain dairy milk (**+2.2**) and penalize chocolate/bakery items (**-4.0**) and milk powder/flavoured milk (**-2.5**). These adjustments are skipped when flavour/sweet terms (`MILK CHOCOLAATE`) are present.
- **Reason:** Customers typing `milk` want everyday dairy milk, whereas `MILK CHOCOLAATE` clearly asks for chocolate milk/bars.

### 6.6 B6: Discontinued and unknown stock
- **Decision:** Both **82 discontinued SKUs** and **41 catalog SKUs missing an inventory row** are excluded from customer-facing search results.
- **Reason:** Discontinued items cannot be ordered, and SKUs with no stock record cannot be verified as deliverable or labeled accurately as In Stock / Out of Stock.

### 6.7 B7: Search history signals
- **Decision:** `sponsored: true` events (108) are excluded completely. Organic `source: "search"` (`add_to_cart` 2× `click`) feeds query-specific affinity and global popularity; `source: "browse"` feeds only weak global popularity (0.2–0.5 weight).
- **Reason:** Sponsored clicks reflect paid placement bias, and browse clicks do not reflect query-level search relevance.

---

## 7. Interactive Search Application

The Streamlit application (`app.py`) provides:
- One search box with quick-test demo buttons.
- Result cards displaying **product name, brand, category, pack size, price (₹)**, **In stock (with unit count) / Out of stock (with restock ETA)**, own-brand tag, and SKU ID.
- Response-time metric, interpreted query readout, and expandable developer details.

```bash
streamlit run app.py
```

---

## 8. Batch Search

`src/thelawala_search/batch.py` processes a text file of queries (one per line) and writes one valid JSON object per line in the exact same order, preserving the original query text, capping results at 10 valid catalog SKUs, and returning `[]` for blank or unmatched lines.

```bash
python src/thelawala_search/batch.py -i sample_queries.txt -o sample_results.jsonl
```

Example output format (`sample_results.jsonl`):
```json
{"query": "milk", "results": ["MF40423", "MF10230", "MF24704", "MF79574", "MF20227", "MF33192", "TW55386", "TW78353", "TW17197", "TW82758"]}
{"query": "fish", "results": []}
```

---

## 9. Installation and Execution

### Prerequisites
- Python 3.10 or newer
- `pip` and `git`

### Setup & Run
```bash
git clone https://github.com/arunyeldi/thelawala-search.git
cd thelawala-search

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

Run the app, tests, batch script, and optional evaluation benchmark:
```bash
streamlit run app.py
python -m pytest tests/ -v
python src/thelawala_search/batch.py -i sample_queries.txt -o sample_results.jsonl
python -m extras.evaluation
```

---

## 10. Testing & Quality Evaluation

All **36 tests** in `tests/test_search.py` pass (`python -m pytest tests/ -v`), covering:
- Unit checks for price/size normalization, catalog typo repair, missing files/columns, discontinued and unknown-stock handling.
- Multilingual queries (`paalu`, `दूध`, `పెరుగు`, `kandi pappu`, `munagakaya`, `eggplant`, `red lentils`, `gede paalu`, `బెల్లం`, `గుడ్లు`), typos (`panner`, `MILK CHOCOLAATE`), brands (`godavari milk`, `deccan gold oil`), budgets (`oil under 200`, `ghee under 500`, `apple under 250`), pack sizes (`atta 5kg`), cheapest (`cheap rice`, `cheapest milk`), twin deduplication, blank/unsupported queries, batch JSONL contract, 20,000-product scalability, and Streamlit `AppTest`.

### Search quality benchmark (`python -m extras.evaluation`)
Evaluated on 23 rule-defined golden queries derived from catalog attributes (distinct from human shopper labels):

| Mode | Precision@10 | Recall@10 | NDCG@10 | MRR | Zero-Result Rate | Success Rate |
|---|---:|---:|---:|---:|---:|---:|
| Lexical baseline (BM25 only) | 0.4217 | 0.3896 | 0.4852 | 0.5606 | 36.84% | 65.22% |
| + Fuzzy only | 0.4870 | 0.4549 | 0.5546 | 0.6196 | 31.58% | 69.57% |
| + Query parsing (Hybrid) | 0.6783 | 0.6802 | 0.8009 | 0.9239 | 0.00% | 100.00% |
| **Full Engine (+ Business Rules & Logs)** | **0.8857** | **0.7719** | **1.0000** | **1.0000** | **0.00%** | **100.00%** |

---

## 11. Performance and Scalability

- The inverted index, normalized attributes, and log signals are built **once** during initialization (`SearchEngine.from_files`) and cached in Streamlit via `@st.cache_resource` keyed on dataset file signatures.
- Benchmarked on a 20,000-row synthetic catalog (`19,198` active indexed SKUs):
  - **One-time index build:** ~2.09 seconds
  - **Per-query latency:** ~1.8–34 ms (and ~0.5–2 ms on the 1,102-row catalog)
- **At 50,000+ SKUs:** Out-of-vocabulary fuzzy matching currently scans unique catalog tokens; bucketing vocabulary by token length/prefix or using a BK-tree would keep typo lookup constant-time as vocabulary grows.

---

## 12. Limitations and Future Improvements

1. **Curated multilingual dictionary:** Regional language support relies on an explicit alias table rather than a full phonetic transliteration model, so unmapped regional terms or unseen transliterations require adding entries.
2. **Compound and split typos:** Single-token fuzzy matching recovers single-word typos (`panner`, `chocolaate`), but does not split concatenated words or merge split words.
3. **No semantic embeddings:** Broad intent queries without overlapping catalog keywords cannot match semantically unless expanded or paired with a lightweight local embedding reranker.
4. **Price outlier heuristic:** Dividing `Fruits & Vegetables` prices `>= 500` by `100` cleanly handles current supplier outliers, though supplier price units should ideally be standardized upstream.
5. **Static search-log signals:** Log affinity comes from a static snapshot rather than online click/cart updates with recency decay.

---

## 13. Conclusion

Thelawala Grocery Search combines field-weighted BM25 retrieval, structured multilingual query parsing, RapidFuzz typo recovery, organic search-log signals, and explicit business rules (B1–B7) in a lightweight local engine. The architecture prioritizes customer intent and deliverable inventory while remaining fast, explainable, and scalable to 20,000+ products.
