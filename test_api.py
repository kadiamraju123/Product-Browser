from starlette.testclient import TestClient
from main import app

client = TestClient(app)


def test_categories_and_products():
    categories_resp = client.get("/categories")
    assert categories_resp.status_code == 200
    categories = categories_resp.json()
    assert isinstance(categories, list)
    assert len(categories) > 0

    products_resp = client.get("/products?limit=20")
    assert products_resp.status_code == 200
    data = products_resp.json()
    assert data["items"]
    assert len(data["items"]) == 20
    assert data["snapshot"]["cursor"]
    assert data["next_cursor"]

    first_page_ids = [item["id"] for item in data["items"]]

    next_resp = client.get(
        "/products",
        params={
            "limit": 20,
            "cursor": data["next_cursor"],
            "snapshot": data["snapshot"]["cursor"],
        },
    )
    assert next_resp.status_code == 200
    next_data = next_resp.json()
    assert len(next_data["items"]) == 20
    assert not any(item["id"] in first_page_ids for item in next_data["items"])


if __name__ == "__main__":
    test_categories_and_products()
    print("API smoke test passed")
