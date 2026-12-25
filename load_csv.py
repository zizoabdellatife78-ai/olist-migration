import glob
from getpass import getpass
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

url = URL.create("mysql+pymysql", username="root", password=getpass("MySQL password: "),
                 host="localhost", query={"charset": "utf8mb4"})
with create_engine(url).begin() as con:
    con.execute(text("CREATE DATABASE IF NOT EXISTS olist_raw CHARACTER SET utf8mb4"))
engine = create_engine(url.set(database="olist_raw"))

for file in glob.glob("*.csv"):
    name = file[:-4]
    print("Loading", name, "...")
    df = pd.read_csv(file, encoding="utf-8-sig")
    df.to_sql(name, engine, if_exists="replace", index=False, chunksize=5000)
    print("Done:", len(df), "rows")
print("All files loaded")