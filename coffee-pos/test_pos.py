import pytest
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app import models

client = TestClient(app)

@pytest.fixture(scope="module")
def tokens():
    client.post("/register", json={"username": "test_mgr", "password": "pw", "role": "manager"})
    client.post("/register", json={"username": "test_cash", "password": "pw", "role": "cashier"})
    
    mgr_res = client.post("/login", data={"username": "test_mgr", "password": "pw"})
    cash_res = client.post("/login", data={"username": "test_cash", "password": "pw"})
    return {
        "manager": {"Authorization": f"Bearer {mgr_res.json()['access_token']}"},
        "cashier": {"Authorization": f"Bearer {cash_res.json()['access_token']}"},
    }

def test_login_invalid_credentials():
    res = client.post("/login", data={"username": "fakeuser", "password": "wrong"})
    assert res.status_code == 401

def test_checkout_requires_auth():
    res = client.post("/checkout", json={"items": [{"menu_item_id": 1, "quantity": 1}]})
    assert res.status_code == 401

def test_cashier_blocked_from_adding_menu_item(tokens):
    res = client.post(
        "/menu",
        json={"name": "Secret Drink", "category": "Coffee", "price": 9.99, "stock": 5},
        headers=tokens["cashier"]
    )
    assert res.status_code == 403

def test_manager_can_add_menu_item(tokens):
    res = client.post(
        "/menu",
        json={"name": "Test Espresso", "category": "Coffee", "price": 3.00, "stock": 10},
        headers=tokens["manager"]
    )
    assert res.status_code == 200
    assert res.json()["name"] == "Test Espresso"

def test_get_menu_returns_items():
    res = client.get("/menu")
    assert res.status_code == 200
    assert len(res.json()) > 0

def test_checkout_empty_cart_rejected(tokens):
    res = client.post("/checkout", json={"items": []}, headers=tokens["cashier"])
    assert res.status_code == 400

def test_checkout_nonexistent_item_rejected(tokens):
    res = client.post("/checkout", json={"items": [{"menu_item_id": 999999, "quantity": 1}]}, headers=tokens["cashier"])
    assert res.status_code == 404

def test_checkout_exceeding_stock_rejected(tokens):
    menu = client.get("/menu").json()
    item = menu[0]
    res = client.post(
        "/checkout",
        json={"items": [{"menu_item_id": item["id"], "quantity": item["stock"] + 50}]},
        headers=tokens["cashier"]
    )
    assert res.status_code == 400

def test_guest_checkout_succeeds(tokens):
    menu = client.get("/menu").json()
    res = client.post(
        "/checkout",
        json={"items": [{"menu_item_id": menu[0]["id"], "quantity": 1}]},
        headers=tokens["cashier"]
    )
    assert res.status_code == 200
    assert res.json()["customer_points_balance"] is None

def test_new_loyalty_member_enrolled_and_earns_points(tokens):
    menu = client.get("/menu").json()
    res = client.post(
        "/checkout",
        json={
            "items": [{"menu_item_id": menu[0]["id"], "quantity": 2}],
            "customer_phone": "555-9999",
            "customer_name": "Pytest Member"
        },
        headers=tokens["cashier"]
    )
    assert res.status_code == 200
    assert res.json()["customer_points_balance"] >= 0

def test_loyalty_points_redemption_applies_discount(tokens):
    db = SessionLocal()
    cust = db.query(models.Customer).filter_by(phone="555-9999").first()
    cust.points = 60
    db.commit()
    db.close()

    menu = client.get("/menu").json()
    expensive = max(menu, key=lambda x: x["price"])
    res = client.post(
        "/checkout",
        json={
            "items": [{"menu_item_id": expensive["id"], "quantity": 2}],
            "customer_phone": "555-9999",
            "redeem_points": True
        },
        headers=tokens["cashier"]
    )
    assert res.status_code == 200
    assert res.json()["discount_applied"] == 5.0

def test_customer_receipt_history_lookup():
    res = client.get("/customers/555-9999")
    assert res.status_code == 200
    assert len(res.json()["receipts"]) >= 1

def test_unknown_customer_lookup_returns_404():
    res = client.get("/customers/000-0000")
    assert res.status_code == 404

def test_recommendations_return_paired_items():
    menu = client.get("/menu").json()
    res = client.get(f"/recommendations/{menu[0]['id']}")
    assert res.status_code == 200
    assert isinstance(res.json(), list)

def test_recommendations_exclude_self():
    menu = client.get("/menu").json()
    target_id = menu[0]["id"]
    recs = client.get(f"/recommendations/{target_id}").json()
    assert all(r["id"] != target_id for r in recs)

def test_concurrent_checkout_last_item_prevents_overselling(tokens):
    item_res = client.post(
        "/menu",
        json={"name": "Last Rare Croissant", "category": "Bakery", "price": 4.00, "stock": 1},
        headers=tokens["manager"]
    )
    item_id = item_res.json()["id"]

    def attempt_buy(_):
        return client.post(
            "/checkout",
            json={"items": [{"menu_item_id": item_id, "quantity": 1}]},
            headers=tokens["cashier"]
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(attempt_buy, range(2)))

    assert sorted(results) == [200, 400]
