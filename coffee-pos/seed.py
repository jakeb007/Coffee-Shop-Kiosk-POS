import random
from datetime import datetime, timedelta
from app.database import SessionLocal
from app import models, auth

def run_seed():
    db = SessionLocal()

    # 1. Create default demo staff accounts for hiring managers
    if not db.query(models.User).filter_by(username="manager").first():
        db.add(models.User(username="manager", hashed_password=auth.hash_password("demo123"), role="manager"))
        db.add(models.User(username="cashier", hashed_password=auth.hash_password("demo123"), role="cashier"))

    # 2. Seed Menu Items
    menu_data = [
        ("Iced Caramel Latte", "Coffee", 5.25, 45),
        ("Cold Brew", "Coffee", 4.50, 50),
        ("Espresso Double Shot", "Coffee", 3.25, 60),
        ("Matcha Oat Latte", "Tea", 5.75, 35),
        ("Chai Spice Latte", "Tea", 4.95, 40),
        ("Butter Croissant", "Bakery", 3.75, 25),
        ("Blueberry Muffin", "Bakery", 3.50, 2),   # Low stock for concurrency testing!
        ("Almond Biscotti", "Bakery", 2.75, 30),
        ("Avocado Toast", "Food", 8.50, 15),
        ("Bacon Egg Brioche", "Food", 7.25, 18),
    ]
    menu_objs = []
    for name, cat, price, stock in menu_data:
        item = db.query(models.MenuItem).filter_by(name=name).first()
        if not item:
            item = models.MenuItem(name=name, category=cat, price=price, stock=stock)
            db.add(item)
            db.flush()
        menu_objs.append(item)

    # 3. Seed 520 Simulated Loyalty Customers
    first_names = ["Alex", "Jordan", "Taylor", "Morgan", "Casey", "Riley", "Jamie", "Quinn", "Avery", "Sam"]
    last_names = ["Smith", "Johnson", "Lee", "Patel", "Garcia", "Brown", "Kim", "Davis", "Martinez", "Wilson"]
    
    customers = []
    for i in range(520):
        phone = f"555-{1000 + i}"
        cust = db.query(models.Customer).filter_by(phone=phone).first()
        if not cust:
            cust = models.Customer(
                name=f"{random.choice(first_names)} {random.choice(last_names)}",
                phone=phone,
                points=random.randint(10, 120)
            )
            db.add(cust)
        customers.append(cust)
    db.flush()

    # 4. Seed 1,200 Simulated Orders with Realistic Item Pairings
    pairings = [
        (0, 5),  # Iced Caramel Latte + Butter Croissant
        (1, 6),  # Cold Brew + Blueberry Muffin
        (3, 7),  # Matcha Oat Latte + Almond Biscotti
        (2, 9),  # Espresso + Bacon Egg Brioche
    ]

    for _ in range(1200):
        cust = random.choice(customers)
        drink_idx, food_idx = random.choice(pairings)
        chosen = [menu_objs[drink_idx], menu_objs[food_idx]]
        if random.random() < 0.3:
            chosen.append(random.choice(menu_objs))

        total = round(sum(i.price for i in chosen), 2)
        order = models.Order(
            customer_id=cust.id,
            total_amount=total,
            discount_applied=0.0,
            created_at=datetime.utcnow() - timedelta(days=random.randint(0, 60))
        )
        db.add(order)
        db.flush()

        for item in chosen:
            db.add(models.OrderItem(
                order_id=order.id,
                menu_item_id=item.id,
                quantity=1,
                price_at_purchase=item.price
            ))

    db.commit()
    db.close()
    print("SEEDED 520 CUSTOMERS & 1,200 ORDERS!")

if __name__ == "__main__":
    run_seed()
