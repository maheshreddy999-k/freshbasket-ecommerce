# FreshBasket — Python E-Commerce Store for Vegetables & Fruits

A full-featured, responsive grocery e-commerce web application built with **Python (Flask)**, **SQLite**, **HTML5/CSS3**, and **vanilla JavaScript**.

## Features

- **Clean Storefront**: Responsive grocery interface with hero banner, category pills, live search, price sorting, and organic filter.
- **Product Listings & Details**: 16 pre-seeded fruits, vegetables, leafy greens, and organic produce with stock status, unit pricing (`₹`), farm origin, nutrition highlights, and customer ratings/reviews.
- **Shopping Cart**: Persistent database/session cart with AJAX add-to-cart, live quantity steppers, coupon codes (`FRESH10`, `FIRST50`, `ORGANIC15`), and automatic free delivery over `₹299`.
- **Checkout & Payment Methods**:
  - Delivery address form & slot selector (Morning, Afternoon, Evening)
  - Payment options: **UPI** (GPay / PhonePe / Paytm), **Credit / Debit Card**, **Net Banking**, and **Cash on Delivery (COD)**
- **Order Management**:
  - Printable order receipts & visual delivery tracking timeline (`Placed` → `Packed` → `Out for Delivery` → `Delivered`)
  - Customer order cancellation & one-click reorder
- **Admin Dashboard (`/admin`)**:
  - KPI overview (Revenue, Orders, Low Stock Alerts, Active Products)
  - Full product management (Add, Edit price/stock, Delete)
  - Order management (Filter by status & update order status inline)
- **REST API Endpoints**: `/api/products`, `/api/cart`, `/api/cart/count`, `/api/orders/<id>`

## Quick Start

1. **Create a virtual environment (recommended)**:
   ```bash
   python -m venv venv
   source venv/bin/activate   # On Windows: venv\Scripts\activate
   ```
2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
3. **Run the server**:
   ```bash
   python app.py
   ```
4. **Open in browser**:
   Visit [http://127.0.0.1:5000](http://127.0.0.1:5000)

The SQLite database (`freshbasket.db`) is automatically created and seeded on first startup.

## Demo Accounts

| Role | Email | Password |
| :--- | :--- | :--- |
| Customer | `buyer@freshbasket.in` | `buyer123` |
| Admin | `admin@freshbasket.in` | `admin123` |

## Coupon Codes

- `FRESH10` — 10% off on orders above ₹199
- `FIRST50` — Flat ₹50 off on orders above ₹250
- `ORGANIC15` — 15% off on orders above ₹400

## Note on Payments

Payment processing in this starter app is simulated for safe local testing and demonstration. To accept real payments in production, integrate a gateway such as Razorpay or Stripe in the `/checkout` route.
