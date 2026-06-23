# Product Browser Backend

A backend for browsing ~200,000 products with fast keyset pagination and stable pagination across live data changes.

## What this implements

- **FastAPI** backend with SQLite (WAL mode for concurrent reads)
- **`seed.py`** — generates 200,000 products in bulk via batched `executemany` (no slow row-by-row inserts)
- **Keyset pagination** on `(created_at DESC, seq DESC)` — O(log n) with the index, stays fast on any page
- **Snapshot anchor** — on first load, the top row's `(created_at, seq)` is captured and passed back to the client. All subsequent pages are bounded by this snapshot, so new inserts never cause duplicates or skipped rows during a browsing session
- **Category filtering** with a dedicated composite index
- **Minimal UI** at `/` to browse products and categories

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python seed.py
uvicorn main:app --reload
```

Open `http://127.0.0.1:8000`

## API

### `GET /products`

| Param | Type | Description |
|-------|------|-------------|
| `category` | string | Optional filter by category name |
| `limit` | int | Page size (default 50, max 200) |
| `cursor` | string | Opaque base64 cursor from previous response's `next_cursor` |
| `snapshot` | string | Opaque snapshot anchor from first response's `snapshot.cursor` |

**Response:**
```json
{
  "items": [...],
  "next_cursor": "base64...",   // null on last page
  "snapshot": { "cursor": "base64..." }
}
```

### `GET /categories`

Returns list of all distinct category names.

## Design decisions

**Why keyset pagination?**  
OFFSET-based pagination (`LIMIT 50 OFFSET 5000`) does a full scan of 5,050 rows every time — gets slower as pages increase. Keyset uses the index to jump directly to the right position, O(log n) regardless of page depth.

**Why a snapshot anchor?**  
Without it, if 50 new products are inserted while someone is on page 3, the next "next page" request shifts all offsets and the user either sees duplicates or skips rows. The snapshot records the top-of-list at session start and bounds all subsequent pages to that point.

**Why `seq` as a tiebreaker?**  
Many products can share the same `created_at` timestamp. `seq` (the integer insertion order) guarantees a unique, stable ordering so the cursor always points to a precise position.
