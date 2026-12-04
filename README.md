# Thelawala Grocery Search

> **Turning natural English, Telugu, and Hindi grocery searches into the right, deliverable products—fast, locally, and aligned with business rules.**

Built for the **Two Theta** take-home assignment. Out of **6,578** historical searches in the supplied logs, **2,782 (42.3%)** previously returned zero results. This search engine resolves multilingual aliases, spelling mistakes, brand requests, budgets, pack sizes, and messy supplier data to return up to **10 ranked, deliverable SKUs** in **~1 ms**.

---

## Table of Contents
1. [Quick Start](#1-quick-start)
2. [Before vs. After Impact](#2-before-vs-after-impact)
3. [System Architecture](#3-system-architecture)
4. [Data Findings & Hygiene (Section 3.4)](#4-data-findings--hygiene-section-34)
5. [Retrieval & Ranking Logic](#5-retrieval--ranking-logic)
6. [Business Decisions (B1–B7)](#6-business-decisions-b1b7)
7. [Evaluation & 20,000-Product Scalability](#7-evaluation--20000-product-scalability)
8. [Known Weak Points & Future Improvements](#8-known-weak-points--future-improvements)
9. [Project Structure & Optional Extras](#9-project-structure--optional-extras)

---

## 1. Quick Start

### Prerequisites & Setup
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
- Single search box with quick-test demo buttons (`milk`, `oil under 200`, `paalu`, `kandi pappu`, `godavari milk`, `panner`, `apple under 250`, `atta 5kg`).
- Displays **name, brand, category, size, price (₹)**, **In stock / Out of stock** status (with restock date when known), response time, and parsed-query developer details.

### Run Batch Search (CLI)
```bash
python src/thelawala_search/batch.py -i sample_queries.txt -o sample_results.jsonl
```
- Reads one query per line from the input `.txt` file and outputs valid JSONL (`{"query": "...", "results": [...]}`) in the **exact same line order**, preserving original query text and returning `[]` for blank/unmatched queries.
- Pre-generated deliverable: [`sample_queries.txt`](sample_queries.txt) → [`sample_results.jsonl`](sample_results.jsonl).

### Run Automated Tests
```bash
python -m pytest tests/ -v
```
All **36 tests** pass with zero warnings.

---

## 2. Before vs. After Impact

| Metric / Scenario | Lexical Baseline | Full Engine (Final) |
|---|---:|---:|
| **Precision@10** (23 golden queries) | 0.4217 | **0.8857** |
| **NDCG@10** | 0.4852 | **1.0000** |
| **MRR (Mean Reciprocal Rank)** | 0.5606 | **1.0000** |
| **Zero-Result Rate** (on valid queries) | 36.84% | **0.00%** |
| **Search Success Rate** | 65.22% | **100.00%** |

| Query | Earlier Behavior | Final Behavior |
|---|---|---|
| `cheap rice` | Returned *Iodised Salt* (₹22) & *Rice Flour* (₹35) first | **Sona Masoori Rice (₹57, ₹71)** and **Basmati Rice** cheapest-first |
| `eggplant` | `[]` (0 results) | **6 Brinjal SKUs** (`Purple Brinjal`, `Green Long Brinjal`) |
| `red lentils` | *Red Chilli Powder* filled top 6 slots | **100% Masoor Dal** (in-stock first, out-of-stock with ETA below) |
| `ghee under 500` | *Gingelly Oil* & *Groundnut Oil* filled slots 6–10 | **100% Ghee** under ₹500 |
| `kandi pappu` | Mixed *Chana Dal* / *Moong Dal* at bottom | **100% Toor Dal** |
| `cheapest milk` | Included *Flavoured Milk* at ₹28 | **100% plain dairy milk** sorted ₹23–₹33 |
| `apple under 250` | Missed ₹22,264–₹23,068 apples stored in paise | Normalizes to **₹222.64–₹230.68** and returns all 7 Apple SKUs |

---

## 3. System Architecture

The search index is built **once at startup** (`SearchEngine.from_files` / `ThelawalaSearchEngine`) and serves every query in **~1 ms** with zero external API calls.

```mermaid
flowchart LR
    A["Data Files<br/>catalog.csv, inventory.csv,<br/>search_log.jsonl"] --> B["Data Loader<br/>Price INR normalization,<br/>typo cleanup, stock join,<br/>discontinued drop"]
    B --> C["One-Time Index<br/>Field-Weighted BM25 (3:2:1:1)<br/>+ Inverted Index + Log Signals"]
    Q["Customer Query<br/>(English / Telugu / Hindi)"] --> P["Query Parser<br/>Budget, Size, Brand,<br/>Unicode Tokens, Aliases"]
    P --> R["Hybrid Retrieval<br/>BM25 + RapidFuzz (>=82)"]
    C --> R
    R --> F["Hard Filters & Guards<br/>Budget Filter, Name-Match Guard,<br/>Full-Coverage Multi-Word Filter,<br/>Plain Milk / Plain Rice Rules"]
    F --> S["Business Scoring & Tiering<br/>B1 Brand, B4 Size, B5 Milk,<br/>B7 Organic Logs, Stock Tier"]
    S --> D["Twin Deduplication<br/>& Top-10 Cap"]
    D --> O["Output<br/>Up to 10 Ranked SKUs"]
```

---

## 4. Data Findings & Hygiene (Section 3.4)

| Audit Question | What We Found in the Supplied Data | How We Handle It |
|---|---|---|
| **Do all suppliers use the same price unit?** | **No.** All **150** `metro_feed` rows store prices in **paise** (`16700` = ₹167). Plus **6** `Fruits & Vegetables` rows from `thela_direct`/`local_vendor` have 100× outliers (Apples at `22264`–`23068`, Lemons at `1012`–`1022`). | `normalize_price_rupees()` divides `metro_feed` prices and `Fruits & Vegetables` prices `>= 500` by `100.0` before indexing/filtering. |
| **Are there products that should never be shown?** | **Yes.** `inventory.csv` marks **82 SKUs** as `discontinued` (`stock_qty = 0`). Catalog text also contains typos (`Tonned`, `Pwdr`, `Turmaric`, `Choclate`, `Ltremon`, `Ltrime`, `Ltrotion`, `Sun Flower`). | Discontinued SKUs are removed on load. `clean_catalog_text()` fixes known spelling defects while keeping original display names intact. |
| **Does every catalog product have a stock row?** | **No.** `catalog.csv` has **1,102** SKUs vs. **1,070** rows in `inventory.csv` (**41 catalog SKUs missing** from inventory; 9 inventory rows not in catalog). | Missing-inventory SKUs are flagged `inventory_known=False` (`stock_status="unknown"`) and excluded from customer search results (B6). |
| **Are there products with the same name and size?** | **Yes.** Normalized `(name, brand, size)` checks find **11 duplicate pairs (22 rows)** (e.g. `sona masoori rice (Kisanpur)` vs `(New)`, double-spaced `Rice  Flour 1 kg`, `Bombay Rava`, `Eggs`, `Maida`, `Cola`). | Each SKU gets a canonical `dedup_key`. Top-10 emission keeps only the best-ranked SKU per `dedup_key` so duplicates don't waste result slots. |
| **Which log events can you trust?** | Across **6,578** searches (**7,555** events): **3,057** organic search clicks, **1,603** organic search add-to-carts, **2,787** browse events, and **108** `sponsored: true` events. | Exclude `sponsored: true` completely. Weight organic `search` (`add_to_cart` 2× `click`) for query affinity + popularity; down-weight `browse` into global popularity only (B7). |

---

## 5. Retrieval & Ranking Logic

### Step-by-Step Query Pipeline
1. **Query Parsing (`query_parser.py`):**
   - Extracts explicit price bounds (`under 200`, `below ₹500`, `above 100`), cheapest-first intent (`cheap`, `cheapest`, `lowest price`), and pack sizes (`5kg`, `1 litre`, `500 ml`, or shorthand `atta 5`).
   - Preserves Unicode combining vowel marks so Telugu (`పాలు`, `పెరుగు`, `కందిపప్పు`, `బెల్లం`, `గుడ్లు`) and Hindi (`दूध`, `चावल`, `दही`, `आटा`) tokenize intact.
   - Expands curated local-language & English aliases (`paalu` → `milk`, `kandi pappu` → `toor dal`, `munagakaya` → `drumstick`, `gede paalu` → `buffalo milk`, `eggplant` → `brinjal`, `red lentils` → `masoor dal`) and detects brands (including short forms like `godavari` → `Godavari Dairy`).
2. **Candidate Scoring (`engine.py`):**
   - **Field-weighted BM25:** `name` (`3.0×`), `brand` (`2.0×`), `category` (`1.0×`), `description` (`1.0×`).
   - **Fuzzy typo recovery:** Out-of-vocabulary ASCII tokens (`len >= 3`, e.g., `panner`, `chocolaate`) are matched against catalog vocabulary via RapidFuzz (`fuzz.ratio >= 82.0`).
   - **Precision guards:**
     - *Bucket-category guard:* When `>= 3` product-name matches exist (e.g., `ghee`, `atta`), category-only matches (`Oils & Ghee` oils, `Atta, Rice & Dal` sugar) are excluded, while pure category searches (`beverages`, `snacks`, `spices`, `dairy`) continue to work.
     - *Multi-word coverage guard:* When `>= 3` candidates match **all** non-brand tokens (e.g., `toor + dal`, `masoor + dal`), partial single-token matches are excluded.
     - *Plain-item guards:* Unflavored `milk` prioritizes plain dairy milk over chocolate/bakery/powder; plain `rice` / `cheap rice` prioritizes grain rice over `Rice Flour`, `Rice Bran Oil`, and `Baby Cereal - Rice`.
3. **Final Sort Key:**
   - Normal queries: `(is_in_stock tier, -total_score, price, sku_id)`
   - Price-oriented queries (`cheap rice`, `cheapest milk`): `(is_in_stock tier, price, -total_score, sku_id)` after enforcing a `0.70 × max_text` relevance floor and name-match filter.

---

## 6. Business Decisions (B1–B7)

| Rule | Competing Needs | Decision | Rationale |
|---|---|---|---|
| **B1** | Own brands (`Thela Select`, `Thela Fresh`) vs. requested brand | **Requested brand wins** (+4.5 boost vs. -2.0 penalty); own brands get **+0.45** only on unbranded queries. | Overriding an explicit brand query (`godavari milk`) erodes trust; a mild tie-breaker on generic queries supports own-brand margin fairly. |
| **B2** | Operations (hide out-of-stock) vs. Category Mgmt (show with ETA) | **Two-tier sort:** All in-stock items first; active out-of-stock items below with `restock_eta`. | Keeps checkout-ready items at the top while letting customers see restock dates for out-of-stock products. |
| **B3** | Budget constraint (`oil under 200`) | **Hard filter** (`price <= max_price`). | Stated budgets are strict limits, not soft hints. |
| **B4** | Pack size (`atta 5kg`) | **Same-unit proximity boost:** ≤5% diff (+2.2), ≤25% diff (+0.8); other sizes remain below. | Puts exact `5 kg` packs first while keeping `10 kg` / `1 kg` options visible if `5 kg` runs out. |
| **B5** | Generic `milk` vs. chocolate/powder/bakery | Plain dairy milk boosted (+2.2); chocolate/bakery (-4.0) & powder/flavoured (-2.5) penalized unless requested. | `milk` users want everyday dairy milk; `MILK CHOCOLAATE` disables the penalty automatically. |
| **B6** | Discontinued (82) & missing-inventory (41) SKUs | **Exclude both** from search results. | Discontinued items cannot be ordered, and unverified stock rows cannot promise delivery or display a reliable stock status. |
| **B7** | Search logs (`search` vs. `browse` vs. `sponsored`) | **Ignore `sponsored: true`**; trust organic `search` (`add_to_cart` 2× `click`) for query affinity; use `browse` only as weak global popularity. | Eliminates paid-ad bias and browse noise; `log1p` damping caps log influence so popularity never overrides text relevance. |

---

## 7. Evaluation & 20,000-Product Scalability

### Retrieval Quality (`python -m extras.evaluation`)
Evaluated on 23 rule-defined golden queries derived from catalog attributes (distinct from human shopper labels):

| Mode | Precision@10 | Recall@10 | NDCG@10 | MRR | Zero-Result Rate | Success Rate |
|---|---:|---:|---:|---:|---:|---:|
| Lexical baseline (BM25 only) | 0.4217 | 0.3896 | 0.4852 | 0.5606 | 0.3684 | 0.6522 |
| + Fuzzy only | 0.4870 | 0.4549 | 0.5546 | 0.6196 | 0.3158 | 0.6957 |
| + Query parsing (Hybrid) | 0.6783 | 0.6802 | 0.8009 | 0.9239 | 0.0000 | 1.0000 |
| **Full Engine (+ Business Rules & Logs)** | **0.8857** | **0.7719** | **1.0000** | **1.0000** | **0.0000** | **1.0000** |

### Scalability (1,102 → 20,000 Products)
- **Built once:** Inverted index, TF/IDF tables, normalized attributes, and log signals are precomputed during `SearchEngine.__init__` (cached in Streamlit via `@st.cache_resource`).
- **20,000-row benchmark (`19,198` active indexed SKUs):**
  - One-time index build: **~2.1 seconds**
  - Per-query search latency: **~1.8–34 ms** (and **~0.5–2 ms** on the 1,102-row catalog)
- **Next optimization at 50k+ SKUs:** Bucket vocabulary by `(length, prefix)` or use a BK-tree for OOV fuzzy matching instead of scanning all unique vocabulary tokens.

---

## 8. Known Weak Points & Future Improvements

1. **Curated multilingual dictionary:** Regional terms (`paalu`, `kandi pappu`, `బెల్లం`, `दूध`, etc.) rely on explicit alias tables—unseen spelling variants like `bhiyyam` or unmapped terms like `jamakaya` won't automatically translate without adding phonetic/transliteration rules.
2. **Compound / split typos:** Single-token fuzzy matching fixes `panner` and `chocolaate`, but does not split merged words (`milkchocolate`) or merge split words (`pine apple`).
3. **No semantic embeddings:** Broad intent queries with zero overlapping words (`"healthy breakfast"`) require explicit synonym rules or a lightweight local embedding reranker.
4. **Price outlier heuristic:** Normalizing `Fruits & Vegetables` prices `>= 500` handles all observed Apple/Lemon 100× anomalies cleanly, but upstream supplier price units should be standardized in ETL.
5. **Static log signals:** Log signals come from a static file rather than an online pipeline with recency decay.

---

## 9. Project Structure & Optional Extras

```text
thelawala-search/
├── data/
│   ├── catalog.csv              # 1,102 SKUs across 11 categories & 3 suppliers
│   ├── inventory.csv            # 1,070 stock rows (active / discontinued)
│   └── search_log.jsonl         # 6,578 historical searches & interaction events
├── src/thelawala_search/
│   ├── __init__.py              # Package exports
│   ├── data_loader.py           # Validation, INR price & size normalization, typos, dedup keys
│   ├── query_parser.py          # Multilingual aliases, brands, budgets, pack sizes, milk intent
│   ├── log_signals.py           # Organic search vs. browse vs. sponsored signal extraction
│   ├── engine.py                # Inverted index, BM25, RapidFuzz, B1-B7 rules & SearchEngine
│   └── batch.py                 # CLI batch runner outputting valid JSONL
├── extras/                      # Optional evaluation, analytics, and UI helpers (kept separate)
│   ├── evaluation.py            # CLI Precision@10 / NDCG@10 benchmark (`python -m extras.evaluation`)
│   ├── analytics.py             # Historical search log summary & Streamlit expander
│   └── ui_extras.py             # Standalone query chips & parsed-intent helpers
├── tests/test_search.py         # 36 pytest tests (data, parser, logs, B1-B7, batch, 20k scale, UI)
├── app.py                       # Streamlit search interface
├── sample_queries.txt           # 20 assignment test queries
├── sample_results.jsonl         # Generated batch output for sample_queries.txt
├── requirements.txt
├── README.md
└── AI_USAGE.md
```
