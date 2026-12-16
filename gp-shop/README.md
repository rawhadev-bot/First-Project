# Raha Store — Python e-commerce demo

Frontend + backend + SQLite database in one Python file. No pip installs.

## Run
python app.py
Then open http://127.0.0.1:8001

## Features
- GP products + mobile accessories with prices in BDT
- Add to cart, quantity +/-, cart subtotal
- Checkout: name, mobile, address
- Cash on Delivery with ৳60 delivery charge
- Digital payment options (bKash / Nagad / Card) — demo only, connect a real payment gateway to take real money
- Orders saved in SQLite (`shop.db`), recent orders list
- API: GET /api/products, POST /api/orders, GET /api/orders, GET /api/health
