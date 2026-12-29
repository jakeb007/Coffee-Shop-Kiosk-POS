import random
from datetime import datetime, timedelta, timezone
from sqlalchemy import text, func
from app.database import SessionLocal, engine
from app import models

def run_benchmark(target_customers=35000, target_orders=70000):
    db = SessionLocal()

    # 1. Scale up customers to 35,000
    existing = db.query(func.count(models.Customer.id)).scalar()
    if existing < target_customers:
        print(f"Seeding {target_customers - existing:,} more customers...")
        first = ["Alex", "Jordan", "Taylor", "Morgan", "Casey", "Riley", "Jamie", "Quinn"]
        last = ["Smith", "Johnson", "Lee", "Patel", "Garcia", "Brown", "Kim", "Davis"]
        batch = [
            models.Customer(
                name=f"{random.choice(first)} {random.choice(last)}",
                phone=f"555-{10000 + i}",
                points=random.randint(10, 150)
            )
            for i in range(existing, target_customers)
        ]
        db.bulk_save_objects(batch)
        db.commit()

    # 2. Give ~12,000 active regulars 5-7 orders each (~70,000 total orders)
    existing_orders = db.query(func.count(models.Order.id)).scalar()
    if existing_orders < target_orders:
        print("Seeding 5-7 orders per active loyalty member (~70,000 total)...")
        cust_ids = [c[0] for c in db.query(models.Customer.id).order_by(models.Customer.id.desc()).limit(12000).all()]
        menu_items = db.query(models.MenuItem).all()
        now = datetime.now(timezone.utc)

        orders = []
        for cid in cust_ids:
            for _ in range(random.randint(5, 7)):
                orders.append(models.Order(
                    customer_id=cid,
                    total_amount=9.25,
                    discount_applied=0.0,
                    created_at=now - timedelta(days=random.randint(0, 90))
                ))

        db.bulk_save_objects(orders, return_defaults=True)
        db.commit()

        order_items = []
        for o in orders:
            chosen = random.sample(menu_items, 2)
            for item in chosen:
                order_items.append(models.OrderItem(
                    order_id=o.id,
                    menu_item_id=item.id,
                    quantity=1,
                    price_at_purchase=item.price
                ))
        db.bulk_save_objects(order_items)
        db.commit()

    db.close()

    # 3. Measure BEFORE vs AFTER B-Tree Index Latency with PostgreSQL EXPLAIN ANALYZE
    target_phone = f"555-{10000 + target_customers - 5}"
    with engine.connect() as conn:
        conn.execute(text("DROP INDEX IF EXISTS ix_customers_phone;"))
        conn.commit()
        unindexed = conn.execute(
            text("EXPLAIN ANALYZE SELECT * FROM customers WHERE phone = :p;"),
            {"p": target_phone}
        ).fetchall()

        conn.execute(text("CREATE UNIQUE INDEX ix_customers_phone ON customers (phone);"))
        conn.commit()
        indexed = conn.execute(
            text("EXPLAIN ANALYZE SELECT * FROM customers WHERE phone = :p;"),
            {"p": target_phone}
        ).fetchall()

    print("\n--- BEFORE (No Index - Sequential Scan) ---")
    for row in unindexed:
        if "Execution Time" in row[0]:
            print(row[0])

    print("\n--- AFTER (With B-Tree Index - Index Scan) ---")
    for row in indexed:
        if "Execution Time" in row[0]:
            print(row[0])

if __name__ == "__main__":
    run_benchmark()
