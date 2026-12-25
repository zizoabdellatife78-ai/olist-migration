
import time, logging, getpass
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
import pymysql
from pymongo import MongoClient, ReplaceOne
from bson.decimal128 import Decimal128

logging.basicConfig(filename="etl.log", level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
BATCH = 1000
TZ = ZoneInfo("America/Sao_Paulo")
EXTRA = {"pc_gamer": "gaming_pc",
         "portateis_cozinha_e_preparadores_de_alimentos": "portable_kitchen_food_preparators"}

def text(v):   return None if v is None or str(v).strip() == "" else str(v).strip()
def num(v):    return None if text(v) is None else int(float(v))
def money(v):  return Decimal(str(v).strip()).quantize(Decimal("0.01"))
def zipc(v):   return str(v).strip().zfill(5)
def date(v):
    if text(v) is None: return None
    local = datetime.strptime(str(v).strip()[:19], "%Y-%m-%d %H:%M:%S")
    return local.replace(tzinfo=TZ).astimezone(timezone.utc)

def rows(sql):
    with src.cursor() as cur:
        cur.execute(sql)
        names = [d[0].lstrip("\ufeff") for d in cur.description]
        for r in cur.fetchall():
            yield dict(zip(names, r))

def group(sql):
    out = {}
    for r in rows(sql):
        out.setdefault(r["order_id"], []).append(r)
    return out

def load(name, source, build):
    start, batch, written, errors = time.time(), [], 0, 0
    def flush():
        nonlocal written
        if batch:
            db[name].bulk_write(batch, ordered=False)   # upsert = safe to re-run
            written += len(batch)
            batch.clear()
    for item in source:
        try:
            doc = build(item)
            batch.append(ReplaceOne({"_id": doc["_id"]}, doc, upsert=True))
        except Exception as e:
            errors += 1
            logging.error("%s %s: %r", name, item, e)
        if len(batch) == BATCH: flush()
    flush()
    line = f"{name}: written={written} errors={errors} time={time.time()-start:.1f}s"
    print(line); logging.info(line)

src = pymysql.connect(host="localhost", user="root", charset="utf8mb4",
                      password=getpass.getpass("MySQL password: "), database="olist_raw")
db = MongoClient("mongodb://localhost:27017")["olist"]

# products
tr = {r["product_category_name"]: r["product_category_name_english"].strip()
      for r in rows("SELECT * FROM product_category_name_translation")}
tr.update(EXTRA)
category = {}
def product(r):
    pt = text(r["product_category_name"]) or "unknown"
    category[r["product_id"]] = en = tr.get(pt, "unknown")
    return {"_id": r["product_id"], "category": {"pt": pt, "en": en},
            "nameLength": num(r["product_name_lenght"]),
            "descriptionLength": num(r["product_description_lenght"]),
            "photosQty": num(r["product_photos_qty"]), "weightG": num(r["product_weight_g"]),
            "dimensionsCm": {"length": num(r["product_length_cm"]),
                             "height": num(r["product_height_cm"]),
                             "width": num(r["product_width_cm"])}}
load("products", rows("SELECT * FROM olist_products_dataset"), product)

load("sellers", rows("SELECT * FROM olist_sellers_dataset"), lambda r: {
    "_id": r["seller_id"], "zip": zipc(r["seller_zip_code_prefix"]),
    "city": r["seller_city"], "state": r["seller_state"]})

# customers: one document per customer_unique_id
people, lookup = {}, {}
for r in rows("SELECT * FROM olist_customers_dataset ORDER BY customer_id"):
    uid = r["customer_unique_id"]
    lookup[r["customer_id"]] = (uid, r["customer_state"])
    p = people.setdefault(uid, {"_id": uid, "customerIds": [],
            "zip": zipc(r["customer_zip_code_prefix"]),
            "city": r["customer_city"], "state": r["customer_state"]})
    p["customerIds"].append(r["customer_id"])
load("customers", people.values(), lambda d: d)

# orders with embedded items and payments
items = group("SELECT * FROM olist_order_items_dataset")
pays = group("SELECT * FROM olist_order_payments_dataset")
def order(r):
    oid = r["order_id"]
    uid, state = lookup[r["customer_id"]]
    its = [{"itemNo": num(i["order_item_id"]), "productId": i["product_id"],
            "sellerId": i["seller_id"], "category": category[i["product_id"]],
            "price": money(i["price"]), "freight": money(i["freight_value"]),
            "shippingLimitAt": date(i["shipping_limit_date"])} for i in items.get(oid, [])]
    pms = [{"seq": num(p["payment_sequential"]), "type": p["payment_type"],
            "installments": num(p["payment_installments"]),
            "value": money(p["payment_value"])} for p in pays.get(oid, [])]
    diff = sum(i["price"] + i["freight"] for i in its) - sum(p["value"] for p in pms)
    mismatch = bool(its and pms and abs(diff) > Decimal("0.01"))
    for i in its:
        i["price"], i["freight"] = Decimal128(i["price"]), Decimal128(i["freight"])
    for p in pms:
        p["value"] = Decimal128(p["value"])
    delivered = date(r["order_delivered_customer_date"])
    return {"_id": oid,
            "customer": {"uniqueId": uid, "customerId": r["customer_id"], "state": state},
            "status": r["order_status"],
            "purchasedAt": date(r["order_purchase_timestamp"]),
            "approvedAt": date(r["order_approved_at"]),
            "carrierAt": date(r["order_delivered_carrier_date"]),
            "deliveredAt": delivered,
            "estimatedAt": date(r["order_estimated_delivery_date"]),
            "items": sorted(its, key=lambda i: i["itemNo"]),
            "payments": sorted(pms, key=lambda p: p["seq"]),
            "totalMismatch": mismatch,
            "deliveryDateMissing": r["order_status"] == "delivered" and delivered is None}
load("orders", rows("SELECT * FROM olist_orders_dataset"), order)

load("reviews", rows("SELECT * FROM olist_order_reviews_dataset"), lambda r: {
    "_id": {"reviewId": r["review_id"], "orderId": r["order_id"]},
    "score": num(r["review_score"]),
    "title": text(r["review_comment_title"]), "comment": text(r["review_comment_message"]),
    "createdAt": date(r["review_creation_date"]),
    "answeredAt": date(r["review_answer_timestamp"])})

load("geolocation", rows("""SELECT geolocation_zip_code_prefix z,
        AVG(geolocation_lat + 0) lat, AVG(geolocation_lng + 0) lng
        FROM olist_geolocation_dataset GROUP BY geolocation_zip_code_prefix"""),
    lambda r: {"_id": zipc(r["z"]), "location": {"type": "Point",
               "coordinates": [float(r["lng"]), float(r["lat"])]}})
db.orders.create_index([("customer.uniqueId", 1), ("purchasedAt", -1)])
db.orders.create_index([("items.sellerId", 1), ("purchasedAt", -1)])
db.orders.create_index("items.productId")
db.orders.create_index([("status", 1), ("purchasedAt", -1)])
db.orders.create_index("purchasedAt")
db.reviews.create_index("_id.orderId")