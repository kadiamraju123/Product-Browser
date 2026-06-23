import base64
import json
import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

DB_PATH = os.getenv("DB_PATH", "products.db")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: verify DB exists
    if not os.path.exists(DB_PATH):
        raise RuntimeError(f"Database not found at '{DB_PATH}'. Run: python seed.py")
    yield
    # Shutdown: nothing to clean up


app = FastAPI(
    title="Product Browser",
    description="Browse products with fast cursor-based pagination and stable snapshot pagination.",
    lifespan=lifespan,
)


class Product(BaseModel):
    id: str
    name: str
    category: str
    price: float
    created_at: str
    updated_at: str


class ProductPage(BaseModel):
    items: List[Product]
    next_cursor: Optional[str]
    snapshot: Dict[str, str]


def get_db_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def encode_cursor(cursor: Dict[str, Any]) -> str:
    payload = json.dumps(cursor, separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode()).decode()


def decode_cursor(cursor: str) -> Dict[str, Any]:
    try:
        payload = base64.urlsafe_b64decode(cursor.encode()).decode()
        return json.loads(payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid cursor") from exc


def build_query(
    category: Optional[str],
    cursor: Optional[Dict[str, Any]],
    snapshot: Optional[Dict[str, Any]],
    limit: int,
) -> tuple[str, List[Any]]:
    filters: List[str] = []
    params: List[Any] = []

    if category:
        filters.append("category = ?")
        params.append(category)

    # Snapshot: only show rows that existed at snapshot time (prevents new inserts appearing mid-session)
    if snapshot is not None:
        filters.append(
            "(created_at < ? OR (created_at = ? AND seq <= ?))"
        )
        params.extend([snapshot["created_at"], snapshot["created_at"], snapshot["seq"]])

    # Cursor: only show rows after the last seen item (keyset pagination)
    if cursor is not None:
        filters.append(
            "(created_at < ? OR (created_at = ? AND seq < ?))"
        )
        params.extend([cursor["last_created_at"], cursor["last_created_at"], cursor["last_seq"]])

    where = "WHERE " + " AND ".join(filters) if filters else ""
    query = (
        "SELECT id, name, category, price, created_at, updated_at, seq "
        "FROM products "
        f"{where} "
        "ORDER BY created_at DESC, seq DESC "
        "LIMIT ?"
    )
    params.append(limit + 1)  # fetch one extra to detect if there's a next page
    return query, params


def select_snapshot_top(
    conn: sqlite3.Connection, category: Optional[str]
) -> Optional[Dict[str, Any]]:
    """Get the top row to anchor a new browsing session snapshot."""
    sql = "SELECT created_at, seq FROM products"
    params: List[Any] = []
    if category:
        sql += " WHERE category = ?"
        params.append(category)
    sql += " ORDER BY created_at DESC, seq DESC LIMIT 1"
    row = conn.execute(sql, params).fetchone()
    if row is None:
        return None
    return {"created_at": row["created_at"], "seq": row["seq"]}


@app.get("/products", response_model=ProductPage)
def list_products(
    category: Optional[str] = Query(None, description="Filter by category"),
    limit: int = Query(50, ge=1, le=200),
    cursor: Optional[str] = Query(None, description="Opaque cursor for pagination"),
    snapshot: Optional[str] = Query(None, description="Snapshot anchor for stable browsing"),
) -> ProductPage:
    conn = get_db_connection()
    try:
        # Resolve snapshot: use provided one or create a new session snapshot
        snapshot_state: Optional[Dict[str, Any]] = None
        if snapshot:
            snapshot_state = decode_cursor(snapshot)
        else:
            snapshot_state = select_snapshot_top(conn, category)
            if snapshot_state is None:
                return ProductPage(items=[], next_cursor=None, snapshot={})

        # Resolve cursor for keyset pagination
        cursor_state: Optional[Dict[str, Any]] = None
        if cursor:
            cursor_state = decode_cursor(cursor)
            # If snapshot wasn't passed separately, recover it from the cursor payload
            if "snapshot_created_at" in cursor_state and "snapshot_seq" in cursor_state:
                snapshot_state = {
                    "created_at": cursor_state["snapshot_created_at"],
                    "seq": cursor_state["snapshot_seq"],
                }

        query, params = build_query(category, cursor_state, snapshot_state, limit)
        rows = conn.execute(query, params).fetchall()

        items = [
            Product(**{k: row[k] for k in row.keys() if k != "seq"})
            for row in rows[:limit]
        ]

        next_cursor = None
        if len(rows) > limit:
            last_row = rows[limit - 1]
            next_cursor = encode_cursor(
                {
                    "last_created_at": last_row["created_at"],
                    "last_seq": last_row["seq"],
                    # Embed snapshot in cursor so clients only need to pass cursor
                    "snapshot_created_at": snapshot_state["created_at"],
                    "snapshot_seq": snapshot_state["seq"],
                }
            )

        snapshot_payload = encode_cursor(snapshot_state)
        return ProductPage(
            items=items,
            next_cursor=next_cursor,
            snapshot={"cursor": snapshot_payload},
        )
    finally:
        conn.close()


@app.get("/categories")
def categories() -> List[str]:
    conn = get_db_connection()
    try:
        rows = conn.execute(
            "SELECT DISTINCT category FROM products ORDER BY category"
        ).fetchall()
        return [row["category"] for row in rows]
    finally:
        conn.close()


static_dir = os.path.join(os.path.dirname(__file__), "static")
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/")
def read_index() -> FileResponse:
    return FileResponse(os.path.join(static_dir, "index.html"))
