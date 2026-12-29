# ☕ Full-Stack Coffee Shop POS & Loyalty System

A full-stack Point-of-Sale (POS), inventory management, and customer loyalty platform built with **FastAPI**, **PostgreSQL**, **SQLAlchemy**, and **Vanilla JS**, deployed live on **Render**.

🔗 **Live Demo:** `https://coffee-shop-kiosk-pos.onrender.com/`  
*(Note: Hosted on Render's free tier—initial wake-up may take ~20–30 seconds after inactivity.)*

### 🔑 Demo Credentials
* **Manager Account:** `manager` / `demo123` *(Full access: checkout, add menu items, restock inventory)*
* **Cashier Account:** `cashier` / `demo123` *(Checkout, member lookup/enrollment, live stock sync)*
* **Sample Loyalty Phone Numbers:** `555-10000` through `555-44999` *(or click **+ New Member** to enroll)*

### ✨ Key Engineering Highlights
* **Normalized Relational Schema:** 5-table PostgreSQL architecture (`users`, `menu_items`, `customers`, `orders`, `order_items`) enforcing foreign-key integrity and immutable historical pricing (`price_at_purchase`).
* **B-Tree Query Optimization:** Benchmarked across **35,000 customer profiles** and **70,000+ orders** (~245,000 relational rows) using PostgreSQL `EXPLAIN ANALYZE`, cutting customer lookup latency from **2.302 ms** (Sequential Scan) to **0.041 ms** (B-Tree Index Scan).
* **Concurrency Control (`SELECT FOR UPDATE`):** Pessimistic row-level database locking prevents race conditions and negative inventory when multiple registers check out the last remaining item simultaneously.
* **JWT Role-Based Access Control:** Stateless `HS256` JWT tokens and `bcrypt` password hashing restrict inventory mutations to Managers while allowing Cashiers to process orders and loyalty redemptions.
* **Collaborative Filtering Recommendations:** Real-time SQL aggregation queries historical order pairings to recommend top co-purchased items during checkout.
* **Automated Testing:** 16 unit, integration, and multi-threaded concurrency tests using **Pytest** and FastAPI's `TestClient`.

### 🛠️ Local Setup
```bash
git clone https://github.com
cd coffee-pos-loyalty/coffee-pos
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
