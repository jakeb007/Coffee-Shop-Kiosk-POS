from typing import List, Optional
from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from pydantic import BaseModel
from app.database import get_db
from app import models, auth
from app import models, auth, recommender
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse



app = FastAPI(title="Coffee Shop POS & Loyalty")

# --- Pydantic Schemas ---
class UserCreate(BaseModel):
    username: str
    password: str
    role: str = "cashier"  # "cashier" or "manager"

class MenuItemCreate(BaseModel):
    name: str
    category: str
    price: float
    stock: int

class CartItem(BaseModel):
    menu_item_id: int
    quantity: int

class CheckoutRequest(BaseModel):
    items: List[CartItem]
    customer_phone: Optional[str] = None
    customer_name: Optional[str] = "Guest"
    redeem_points: bool = False  # 50 pts = $5.00 off

# --- Auth Endpoints ---
@app.post("/register")
def register(user: UserCreate, db: Session = Depends(get_db)):
    if db.query(models.User).filter(models.User.username == user.username).first():
        raise HTTPException(status_code=400, detail="Username already exists")
    new_user = models.User(
        username=user.username,
        hashed_password=auth.hash_password(user.password),
        role=user.role
    )
    db.add(new_user)
    db.commit()
    return {"message": f"Created {user.role} account for {user.username}"}

@app.post("/login")
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.username == form_data.username).first()
    if not user or not auth.verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = auth.create_access_token({"sub": user.username, "role": user.role})
    return {"access_token": token, "token_type": "bearer", "role": user.role}

# --- Menu Endpoints ---
@app.get("/menu")
def get_menu(db: Session = Depends(get_db)):
    return db.query(models.MenuItem).all()

@app.post("/menu")
def add_menu_item(
    item: MenuItemCreate,
    db: Session = Depends(get_db),
    manager: models.User = Depends(auth.require_manager)
):
    new_item = models.MenuItem(**item.model_dump())
    db.add(new_item)
    db.commit()
    db.refresh(new_item)
    return new_item

# --- Checkout Endpoint with SELECT FOR UPDATE Locking ---
@app.post("/checkout")
def checkout(
    order_req: CheckoutRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    if not order_req.items:
        raise HTTPException(status_code=400, detail="Cart is empty")

    try:
        subtotal = 0.0
        order_items_to_create = []

        # Sort by ID to prevent database deadlocks during concurrent requests
        sorted_items = sorted(order_req.items, key=lambda x: x.menu_item_id)

        for cart_item in sorted_items:
            # PESSIMISTIC LOCK: SELECT ... FOR UPDATE prevents race conditions on last stock
            db_item = (
                db.query(models.MenuItem)
                .filter(models.MenuItem.id == cart_item.menu_item_id)
                .with_for_update()
                .first()
            )
            if not db_item:
                raise HTTPException(status_code=404, detail=f"Item {cart_item.menu_item_id} not found")
            if db_item.stock < cart_item.quantity:
                raise HTTPException(
                    status_code=400,
                    detail=f"Insufficient stock for {db_item.name} (only {db_item.stock} left)"
                )

            db_item.stock -= cart_item.quantity
            subtotal += db_item.price * cart_item.quantity
            order_items_to_create.append((db_item, cart_item.quantity))

        # Loyalty Lookup / Creation & Points Redemption
        customer = None
        discount = 0.0
        if order_req.customer_phone:
            customer = db.query(models.Customer).filter(models.Customer.phone == order_req.customer_phone).first()
            if not customer:
                customer = models.Customer(name=order_req.customer_name or "Valued Guest", phone=order_req.customer_phone, points=0)
                db.add(customer)
                db.flush()

            if order_req.redeem_points and customer.points >= 50:
                discount = min(5.0, subtotal)
                customer.points -= 50

        final_total = round(subtotal - discount, 2)
        if customer:
            customer.points += int(final_total)  # Earn 1 pt per $1 spent

        new_order = models.Order(
            customer_id=customer.id if customer else None,
            total_amount=final_total,
            discount_applied=discount
        )
        db.add(new_order)
        db.flush()

        for db_item, qty in order_items_to_create:
            db.add(models.OrderItem(
                order_id=new_order.id,
                menu_item_id=db_item.id,
                quantity=qty,
                price_at_purchase=db_item.price
            ))

        db.commit()
        return {
            "order_id": new_order.id,
            "subtotal": round(subtotal, 2),
            "discount_applied": discount,
            "total_paid": final_total,
            "customer_points_balance": customer.points if customer else None
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/recommendations/{menu_item_id}")
def recommend_items(menu_item_id: int, db: Session = Depends(get_db)):
    return recommender.get_item_recommendations(menu_item_id, db)


@app.get("/customers/{phone}")
def get_customer_history(phone: str, db: Session = Depends(get_db)):
    customer = db.query(models.Customer).filter(models.Customer.phone == phone).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Loyalty member not found")
    receipts = []
    for o in sorted(customer.orders, key=lambda x: x.created_at, reverse=True)[:5]:
        receipts.append({
            "order_id": o.id,
            "date": o.created_at.strftime("%Y-%m-%d %H:%M"),
            "total": o.total_amount,
            "discount": o.discount_applied,
            "items": [f"{i.quantity}x {i.menu_item.name}" for i in o.items],
            "raw_items": [{"id": i.menu_item_id, "qty": i.quantity} for i in o.items]
        })
    return {"name": customer.name, "phone": customer.phone, "points": customer.points, "receipts": receipts}



from sqlalchemy import func

@app.get("/popular")
def get_popular_items(db: Session = Depends(get_db)):
    popular = (
        db.query(models.MenuItem, func.sum(models.OrderItem.quantity).label("sold"))
        .join(models.OrderItem, models.MenuItem.id == models.OrderItem.menu_item_id)
        .filter(models.MenuItem.stock > 0)
        .group_by(models.MenuItem.id)
        .order_by(func.sum(models.OrderItem.quantity).desc())
        .limit(4)
        .all()
    )
    return [{"id": i.id, "name": i.name, "category": i.category, "price": i.price, "stock": i.stock, "sold": int(sold)} for i, sold in popular]

@app.post("/menu/{item_id}/restock")
def restock_item(item_id: int, amount: int = 10, db: Session = Depends(get_db), manager: models.User = Depends(auth.require_manager)):
    item = db.query(models.MenuItem).filter(models.MenuItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    item.stock += amount
    db.commit()
    return {"id": item.id, "stock": item.stock}



class CustomerCreate(BaseModel):
    name: str
    phone: str

@app.post("/customers")
def create_customer(cust: CustomerCreate, db: Session = Depends(get_db)):
    if db.query(models.Customer).filter(models.Customer.phone == cust.phone).first():
        raise HTTPException(status_code=400, detail="Phone number already registered")
    new_cust = models.Customer(name=cust.name, phone=cust.phone, points=0)
    db.add(new_cust)
    db.commit()
    db.refresh(new_cust)
    return {"name": new_cust.name, "phone": new_cust.phone, "points": new_cust.points, "receipts": []}

@app.post("/menu/restock-all")
def restock_all_items(amount: int = 20, db: Session = Depends(get_db), manager: models.User = Depends(auth.require_manager)):
    items = db.query(models.MenuItem).all()
    for item in items:
        item.stock += amount
    db.commit()
    return {"message": f"Added {amount} stock to all items"}



app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def serve_pos():
    return FileResponse("static/index.html")


