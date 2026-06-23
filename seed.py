import sqlite3
import random
import uuid
from datetime import datetime, timedelta

DB_PATH = "products.db"
NUM_PRODUCTS = 200_000
BATCH_SIZE = 10_000
CATEGORIES = [
    "Home", "Garden", "Electronics", "Clothing", "Books",
    "Toys", "Beauty", "Sports", "Health", "Office",
    "Outdoors", "Kitchen", "Pet", "Automotive", "Tools",
    "Baby", "Fitness", "Games", "Stationery", "Music",
]


def create_schema(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL;")
    cur.execute("PRAGMA synchronous=NORMAL;")
    cur.execute("DROP TABLE IF EXISTS products;")
    cur.execute(
        """
        CREATE TABLE products (
            id TEXT PRIMARY KEY,
            seq INTEGER NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    # Composite indexes for fast keyset pagination
    cur.execute(
        "CREATE INDEX idx_products_order ON products(created_at DESC, seq DESC);"
    )
    cur.execute(
        "CREATE INDEX idx_products_category_order ON products(category, created_at DESC, seq DESC);"
    )
    conn.commit()


def generate_batch(start_idx: int, count: int, base_time: datetime) -> list:
    """Generate a batch of product rows efficiently."""
    rows = []
    for i in range(start_idx, start_idx + count):
        product_id = str(uuid.uuid4())
        category = random.choice(CATEGORIES)
        name = f"{category} Product {i + 1}"
        price = round(random.uniform(5.0, 999.99), 2)
        # Spread products across the last 365 days
        created_at = base_time - timedelta(seconds=(i * 37) % (365 * 24 * 3600))
        updated_at = created_at + timedelta(seconds=random.randint(0, 86400 * 10))
        rows.append((
            product_id,
            i + 1,           # seq as INTEGER (not string)
            name,
            category,
            price,
            created_at.isoformat(timespec="microseconds"),
            updated_at.isoformat(timespec="microseconds"),
        ))
    return rows


def seed_database() -> None:
    base_time = datetime.utcnow()
    with sqlite3.connect(DB_PATH) as conn:
        create_schema(conn)
        cur = conn.cursor()

        for batch_start in range(0, NUM_PRODUCTS, BATCH_SIZE):
            batch_count = min(BATCH_SIZE, NUM_PRODUCTS - batch_start)
            rows = generate_batch(batch_start, batch_count, base_time)
            cur.executemany(
                "INSERT INTO products(id, seq, name, category, price, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            conn.commit()
            print(f"Inserted {batch_start + batch_count:,} / {NUM_PRODUCTS:,} products")

    print("Seeding complete.")


if __name__ == "__main__":
    print("Creating products database...")
    seed_database()
    print("Done. Start the server with: uvicorn main:app --reload")
