import time, random, statistics
import pymysql
from pymongo import MongoClient


sql = pymysql.connect(host="localhost", user="root", password=PASSWORD, database="olist_raw",
                      charset="utf8mb4", autocommit=False)
db = MongoClient("mongodb://localhost:27017")["olist"]

def q(query, args=None):
    cur = sql.cursor()
    cur.execute(query, args)
    return cur.fetchall()
def mg(pipeline, coll="orders"):
    return list(db[coll].aggregate(pipeline, allowDiskUse=True))
def m2(v): return round(float(str(v)), 2)
def check(name, expected, actual):
    print(f"{name:32} expected={expected}  actual={actual}  {'PASS' if expected == actual else 'FAIL'}")

# indexes used by W1 and W2 in MySQL (fair comparison)
for name, table, col in [("ix_items_prod", "olist_order_items_dataset", "product_id"),
                         ("ix_cu_uid", "olist_customers_dataset", "customer_unique_id")]:
    if not q(f"SHOW INDEX FROM {table} WHERE Key_name='{name}'"):
        q(f"CREATE INDEX {name} ON {table} ({col}(32))")

print("--- VALIDATION ---")
check("Orders", q("SELECT COUNT(*) FROM olist_orders_dataset")[0][0], db.orders.count_documents({}))
for field, table in [("items", "olist_order_items_dataset"), ("payments", "olist_order_payments_dataset")]:
    check(field + " (embedded)", q(f"SELECT COUNT(*) FROM {table}")[0][0],
          mg([{"$unwind": "$" + field}, {"$count": "n"}])[0]["n"])
s = q("SELECT SUM(price+freight_value) FROM olist_order_items_dataset")[0][0]
t = mg([{"$unwind": "$items"}, {"$group": {"_id": None, "v": {"$sum": {"$add": ["$items.price", "$items.freight"]}}}}])
check("Sum of item amounts", m2(s), m2(t[0]["v"]))

ids = random.sample([r[0] for r in q("SELECT order_id FROM olist_orders_dataset")], 1000)
bad = 0
for oid in ids:
    d = db.orders.find_one({"_id": oid})
    a = q("SELECT order_status FROM olist_orders_dataset WHERE order_id=%s", oid)[0][0]
    b = q("SELECT COUNT(*), COALESCE(SUM(price+freight_value),0) FROM olist_order_items_dataset WHERE order_id=%s", oid)[0]
    c = q("SELECT COALESCE(SUM(payment_value),0) FROM olist_order_payments_dataset WHERE order_id=%s", oid)[0][0]
    total = sum(m2(i["price"]) + m2(i["freight"]) for i in d["items"])
    paid = sum(m2(p["value"]) for p in d["payments"])
    if (d["status"], len(d["items"]), round(total, 2), round(paid, 2)) != (a, b[0], m2(b[1]), m2(c)):
        bad += 1
check("Sample of 1000 orders: errors", 0, bad)
products = {p["_id"] for p in db.products.find({}, {"_id": 1})}
check("Items with missing product", 0, sum(1 for r in mg([{"$unwind": "$items"},
      {"$project": {"p": "$items.productId"}}]) if r["p"] not in products))
check("Orders flagged totalMismatch", 303, db.orders.count_documents({"totalMismatch": True}))

# --- W1 to W4 ---
pid = q("SELECT product_id FROM olist_order_items_dataset GROUP BY product_id ORDER BY COUNT(*) DESC LIMIT 1")[0][0]
uid = q("""SELECT c.customer_unique_id FROM olist_customers_dataset c JOIN olist_orders_dataset o
           ON o.customer_id=c.customer_id GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1""")[0][0]

def w1_sql():
    q("SELECT * FROM olist_products_dataset WHERE product_id=%s", pid)
    return {r[0] for r in q("SELECT DISTINCT seller_id FROM olist_order_items_dataset WHERE product_id=%s", pid)}
def w1_mongo():
    db.products.find_one({"_id": pid})
    return {r["_id"] for r in mg([{"$match": {"items.productId": pid}}, {"$unwind": "$items"},
            {"$match": {"items.productId": pid}}, {"$group": {"_id": "$items.sellerId"}}])}

def w2_sql():
    return {r[0] for r in q("""SELECT o.order_id, i.product_id, p.product_category_name
        FROM olist_customers_dataset c JOIN olist_orders_dataset o ON o.customer_id=c.customer_id
        LEFT JOIN olist_order_items_dataset i ON i.order_id=o.order_id
        LEFT JOIN olist_products_dataset p ON p.product_id=i.product_id
        WHERE c.customer_unique_id=%s""", uid)}
def w2_mongo():
    return {d["_id"] for d in db.orders.find({"customer.uniqueId": uid}).sort("purchasedAt", -1).limit(20)}

# W3: place an order (MySQL is rolled back, MongoDB document is deleted)
def row(table):
    cur = sql.cursor(pymysql.cursors.DictCursor)
    cur.execute(f"SELECT * FROM {table} LIMIT 1")
    return cur.fetchone()
tables = ["olist_orders_dataset", "olist_order_items_dataset", "olist_order_payments_dataset"]
new_rows = [(t, dict(row(t), order_id="test_w3")) for t in tables]
sample = db.orders.find_one({"items.0": {"$exists": True}})
def w3_sql():
    for t, r in new_rows:
        q(f"INSERT INTO {t} ({','.join(r)}) VALUES ({','.join(['%s'] * len(r))})", list(r.values()))
    sql.rollback()
def w3_mongo():
    db.orders.insert_one(dict(sample, _id="test_w3"))
    db.orders.delete_one({"_id": "test_w3"})

def w4_sql():
    return m2(sum(r[3] for r in q("""SELECT DATE(o.order_purchase_timestamp), p.product_category_name,
        c.customer_state, SUM(i.price) FROM olist_orders_dataset o
        JOIN olist_order_items_dataset i ON i.order_id=o.order_id
        JOIN olist_products_dataset p ON p.product_id=i.product_id
        JOIN olist_customers_dataset c ON c.customer_id=o.customer_id GROUP BY 1,2,3""")))
def w4_mongo():
    out = mg([{"$unwind": "$items"}, {"$group": {"_id": {
        "day": {"$dateToString": {"format": "%Y-%m-%d", "date": "$purchasedAt", "timezone": "America/Sao_Paulo"}},
        "category": "$items.category", "state": "$customer.state"}, "v": {"$sum": "$items.price"}}}])
    return m2(sum(float(str(r["v"])) for r in out))

def timed(f, runs):
    times = []
    for _ in range(runs):
        start = time.perf_counter(); f(); times.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(times), 1)
def examined(f):
    db.command("profile", 0); db.system.profile.drop()
    db.command("profile", 2); f(); db.command("profile", 0)
    logs = list(db.system.profile.find({"ns": {"$in": ["olist.orders", "olist.products"]}}))
    plans = sorted({x.get("planSummary", x["op"]) for x in logs})
    return sum(x.get("docsExamined", 0) for x in logs), ", ".join(plans)

for name, a, b, runs in [("W1", w1_sql, w1_mongo, 10), ("W2", w2_sql, w2_mongo, 10),
                         ("W3", w3_sql, w3_mongo, 10), ("W4", w4_sql, w4_mongo, 5)]:
    if name != "W3":
        print(name, "same result:", a() == b())
    docs, plan = examined(b)
    print(f"{name}: MySQL {timed(a, runs)} ms | MongoDB {timed(b, runs)} ms | examined {docs} | {plan}")