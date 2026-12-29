from sqlalchemy.orm import Session
from sqlalchemy import func
from app import models

def get_item_recommendations(menu_item_id: int, db: Session, limit: int = 3):
    # 1. Find all order IDs that included this menu item
    subquery = (
        db.query(models.OrderItem.order_id)
        .filter(models.OrderItem.menu_item_id == menu_item_id)
        .subquery()
    )

    # 2. Find other items bought in those same orders, ranked by co-occurrence count
    co_occurring = (
        db.query(
            models.MenuItem,
            func.count(models.OrderItem.id).label("pair_count")
        )
        .join(models.OrderItem, models.MenuItem.id == models.OrderItem.menu_item_id)
        .filter(models.OrderItem.order_id.in_(subquery))
        .filter(models.MenuItem.id != menu_item_id)
        .filter(models.MenuItem.stock > 0)
        .group_by(models.MenuItem.id)
        .order_by(func.count(models.OrderItem.id).desc())
        .limit(limit)
        .all()
    )

    return [
        {
            "id": item.id,
            "name": item.name,
            "price": item.price,
            "category": item.category,
            "co_purchases": count
        }
        for item, count in co_occurring
    ]
