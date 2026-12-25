import os, getpass
import pymysql
from pymongo import MongoClient

SOURCE = os.getenv("DB_SOURCE", "mongo")   # configuration switch: mongo or mysql

def history_mysql(uid):
    sql = pymysql.connect(host="localhost", user="root", database="olist_raw",
                          password=os.getenv("MYSQL_PASSWORD") or getpass.getpass("MySQL password: "))
    cur = sql.cursor()
    cur.execute("""SELECT o.order_id, o.order_status FROM olist_orders_dataset o
        JOIN olist_customers_dataset c ON c.customer_id = o.customer_id
        WHERE c.customer_unique_id = %s
        ORDER BY o.order_purchase_timestamp DESC LIMIT 20""", (uid,))
    return list(cur.fetchall())

def history_mongo(uid):
    db = MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017"))["olist"]
    docs = db.orders.find({"customer.uniqueId": uid}).sort("purchasedAt", -1).limit(20)
    return [(d["_id"], d["status"]) for d in docs]

def order_history(uid):   # repository layer: the app calls only this
    return history_mysql(uid) if SOURCE == "mysql" else history_mongo(uid)

print("Source:", SOURCE)
for row in order_history("7c396fd4830fd04220f754e42b4e5bff"):
    print(*row)