#!/usr/bin/env python3
"""GP Shop demo: Python e-commerce site (frontend + backend + SQLite).
Run: python app.py  ->  http://127.0.0.1:8001
Digital payment is a demo option; connect bKash/Nagad/card gateway for real payment.
"""
import json, os, re, sqlite3
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "shop.db"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8001"))
DELIVERY_CHARGE = 60  # BDT, cash on delivery extra charge

PRODUCTS = [
    {"id":1,"name":"GP SIM Card","category":"GP Product","price":200,"icon":"📶","desc":"New GP SIM with starter offer"},
    {"id":2,"name":"GP Internet Pack Card","category":"GP Product","price":499,"icon":"🌐","desc":"Monthly internet pack voucher"},
    {"id":3,"name":"GP Recharge Card 100","category":"GP Product","price":100,"icon":"💳","desc":"100 taka recharge card"},
    {"id":4,"name":"Wireless Earbuds","category":"Accessories","price":1499,"icon":"🎧","desc":"Bluetooth earbuds with case"},
    {"id":5,"name":"Fast Charger 25W","category":"Accessories","price":899,"icon":"🔌","desc":"USB-C fast charger adapter"},
    {"id":6,"name":"Type-C Cable","category":"Accessories","price":349,"icon":"🔗","desc":"1m braided charging cable"},
    {"id":7,"name":"Power Bank 10000mAh","category":"Accessories","price":1799,"icon":"🔋","desc":"Fast charging power bank"},
    {"id":8,"name":"Phone Cover","category":"Accessories","price":449,"icon":"📱","desc":"Shockproof mobile cover"},
    {"id":9,"name":"Tempered Glass","category":"Accessories","price":299,"icon":"🪟","desc":"9H screen protector glass"},
]
BY_ID = {p["id"]: p for p in PRODUCTS}

def db():
    c = sqlite3.connect(DB_PATH); c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS orders(
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, phone TEXT, address TEXT,
      payment TEXT, items TEXT, subtotal INTEGER, delivery INTEGER, total INTEGER,
      status TEXT, created_at TEXT)""")
    return c

PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>GP Shop</title><style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;background:#f4f7fb;color:#10233f}
header{background:linear-gradient(135deg,#0072bc,#00a651);color:#fff;padding:22px 18px;position:sticky;top:0;z-index:5}
header h1{margin:0;font-size:28px}header p{margin:4px 0 0;opacity:.92}
.wrap{max-width:1050px;margin:auto;padding:18px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px}
.card{background:#fff;border-radius:16px;padding:18px;box-shadow:0 4px 18px #0001}
.icon{font-size:44px}.cat{color:#0072bc;font-size:13px;font-weight:700}.price{font-size:22px;font-weight:800;color:#008a43}
button{background:#00a651;color:#fff;border:0;border-radius:10px;padding:12px 16px;font-weight:800;cursor:pointer;width:100%}
button.alt{background:#0072bc}button:disabled{opacity:.5}
.panel{background:#fff;border-radius:16px;padding:18px;margin-top:18px;box-shadow:0 4px 18px #0001}
input,textarea,select{width:100%;padding:12px;margin:6px 0 12px;border:1px solid #cbd5e1;border-radius:10px;font-size:16px}
.row{display:flex;justify-content:space-between;gap:12px;padding:7px 0}.total{font-size:20px;font-weight:900}
.qty button{width:34px;padding:5px}.muted{color:#64748b}.ok{color:#008a43;font-weight:800}.err{color:#dc2626;font-weight:700}
</style></head><body>
<header><h1>🛒 GP Shop</h1><p>GP products + mobile accessories</p></header>
<div class="wrap">
 <h2>Products</h2><div class="grid" id="products"></div>
 <div class="panel"><h2>🛍️ Cart</h2><div id="cart" class="muted">Cart khali. Product add koro.</div>
  <div class="row"><span>Subtotal</span><b id="sub">৳0</b></div>
  <div class="row"><span>Delivery charge (COD)</span><b id="del">৳0</b></div>
  <div class="row total"><span>Total</span><span id="tot">৳0</span></div></div>
 <form class="panel" id="checkout"><h2>Checkout</h2>
  <label>Naam</label><input id="name" required placeholder="Tomar naam">
  <label>Mobile number</label><input id="phone" required placeholder="01XXXXXXXXX">
  <label>Address</label><textarea id="address" required placeholder="Basha, road, elaka, jela"></textarea>
  <label>Payment</label><select id="payment">
   <option value="cod">Cash on Delivery (+৳60 delivery)</option>
   <option value="bkash">bKash (digital payment demo)</option>
   <option value="nagad">Nagad (digital payment demo)</option>
   <option value="card">Card (digital payment demo)</option></select>
  <button>Order confirm koro</button><p id="msg"></p></form>
 <div class="panel"><h2>Recent orders</h2><ul id="orders"></ul></div>
</div><script>
let products=[],cart={};const $=id=>document.getElementById(id),tk=n=>'৳'+n.toLocaleString('en-IN');
async function load(){products=(await(await fetch('/api/products')).json()).products;
 $('products').innerHTML=products.map(p=>`<div class="card"><div class="icon">${p.icon}</div>
 <div class="cat">${p.category}</div><h3>${p.name}</h3><p class="muted">${p.desc}</p>
 <p class="price">${tk(p.price)}</p><button onclick="add(${p.id})">Add to Cart</button></div>`).join('');orders();}
function add(id){cart[id]=(cart[id]||0)+1;render()}
function change(id,d){cart[id]+=d;if(cart[id]<=0)delete cart[id];render()}
function totals(){let sub=Object.entries(cart).reduce((s,[id,q])=>s+products.find(p=>p.id==id).price*q,0);
 let del=sub&&$('payment').value==='cod'?60:0;return{sub,del,total:sub+del}}
function render(){let rows=Object.entries(cart).map(([id,q])=>{let p=products.find(x=>x.id==id);
 return `<div class="row"><span>${p.icon} ${p.name}</span><span class="qty">
 <button onclick="change(${id},-1)">−</button> ${q} <button onclick="change(${id},1)">+</button></span>
 <b>${tk(p.price*q)}</b></div>`}).join('');
 $('cart').innerHTML=rows||'Cart khali. Product add koro.';let t=totals();
 $('sub').textContent=tk(t.sub);$('del').textContent=tk(t.del);$('tot').textContent=tk(t.total);}
$('payment').onchange=render;
async function orders(){let d=await(await fetch('/api/orders')).json();
 $('orders').innerHTML=d.orders.map(o=>`<li>#${o.id} ${o.payment.toUpperCase()} — ${tk(o.total)} — ${o.status}</li>`).join('')||'<li>No orders yet.</li>'}
$('checkout').onsubmit=async e=>{e.preventDefault();
 let items=Object.entries(cart).map(([id,qty])=>({id:+id,qty}));
 if(!items.length){$('msg').className='err';$('msg').textContent='Age cart e product add koro.';return}
 let r=await fetch('/api/orders',{method:'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({name:$('name').value,phone:$('phone').value,address:$('address').value,
 payment:$('payment').value,items})});let d=await r.json();
 $('msg').className=r.ok?'ok':'err';
 $('msg').textContent=r.ok?`✅ Order #${d.order_id} confirm! Total ${tk(d.total)} (${d.payment.toUpperCase()})`:d.error;
 if(r.ok){cart={};render();orders();}};
load();
</script></body></html>"""

class H(BaseHTTPRequestHandler):
    def log_message(self,*a): print(self.command,self.path)
    def send_json(self,s,p):
        b=json.dumps(p).encode();self.send_response(s)
        self.send_header("Content-Type","application/json");self.send_header("Content-Length",len(b));self.end_headers();self.wfile.write(b)
    def do_GET(self):
        if self.path=="/":
            b=PAGE.encode();self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",len(b));self.end_headers();self.wfile.write(b)
        elif self.path=="/api/products": self.send_json(200,{"products":PRODUCTS})
        elif self.path=="/api/health": self.send_json(200,{"ok":True,"database":"sqlite","delivery_charge":DELIVERY_CHARGE})
        elif self.path=="/api/orders":
            with db() as c: rows=c.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 20").fetchall()
            self.send_json(200,{"orders":[{"id":r["id"],"payment":r["payment"],"total":r["total"],
                "status":r["status"],"created_at":r["created_at"]} for r in rows]})
        else: self.send_json(404,{"error":"Not found"})
    def do_POST(self):
        if self.path!="/api/orders": return self.send_json(404,{"error":"Not found"})
        try: data=json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except Exception: data={}
        name,phone,address=str(data.get("name","")).strip(),str(data.get("phone","")).strip(),str(data.get("address","")).strip()
        payment=data.get("payment","cod"); items=data.get("items") or []
        if not name or not address or not re.fullmatch(r"01[3-9]\d{8}",re.sub(r"[\s-]","",phone)):
            return self.send_json(400,{"error":"Naam, sothik mobile number ar address dao."})
        if payment not in ("cod","bkash","nagad","card") or not items:
            return self.send_json(400,{"error":"Payment ar product select koro."})
        lines,subtotal=[],0
        for it in items:
            p=BY_ID.get(it.get("id")); qty=it.get("qty",0)
            if not p or not isinstance(qty,int) or not 1<=qty<=20:
                return self.send_json(400,{"error":"Cart e bhul product ache."})
            lines.append({"id":p["id"],"name":p["name"],"price":p["price"],"qty":qty}); subtotal+=p["price"]*qty
        delivery=DELIVERY_CHARGE if payment=="cod" else 0; total=subtotal+delivery
        status="pending_cod" if payment=="cod" else "pending_digital_payment"
        with db() as c:
            cur=c.execute("""INSERT INTO orders(name,phone,address,payment,items,subtotal,delivery,total,status,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",(name,phone,address,payment,json.dumps(lines),subtotal,delivery,total,status,
                datetime.now(timezone.utc).isoformat(timespec="seconds")))
            oid=cur.lastrowid
        self.send_json(201,{"ok":True,"order_id":oid,"subtotal":subtotal,"delivery":delivery,"total":total,"payment":payment,"status":status})

if __name__=="__main__":
    db().close(); print(f"GP Shop running at http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST,PORT),H).serve_forever()
