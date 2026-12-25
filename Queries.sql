
SHOW DATABASES;
USE olist_raw;
SHOW TABLES;
#show rows
SELECT 'customers' t, COUNT(*) c FROM olist_customers_dataset
UNION ALL SELECT 'geolocation', COUNT(*) FROM olist_geolocation_dataset
UNION ALL SELECT 'orders', COUNT(*) FROM olist_orders_dataset
UNION ALL SELECT 'items', COUNT(*) FROM olist_order_items_dataset
UNION ALL SELECT 'payments', COUNT(*) FROM olist_order_payments_dataset
UNION ALL SELECT 'reviews', COUNT(*) FROM olist_order_reviews_dataset
UNION ALL SELECT 'products', COUNT(*) FROM olist_products_dataset
UNION ALL SELECT 'sellers', COUNT(*) FROM olist_sellers_dataset
UNION ALL SELECT 'translation', COUNT(*) FROM product_category_name_translation;
-- 2) Cardinalities (min / avg / max)
SELECT 'orders-items' rel, MIN(COALESCE(x.c,0)) min_c, AVG(COALESCE(x.c,0)) avg_c, MAX(COALESCE(x.c,0)) max_c
FROM olist_orders_dataset o
LEFT JOIN (SELECT order_id, COUNT(*) c FROM olist_order_items_dataset GROUP BY order_id) x ON x.order_id=o.order_id
UNION ALL
SELECT 'orders-payments', MIN(COALESCE(x.c,0)), AVG(COALESCE(x.c,0)), MAX(COALESCE(x.c,0))
FROM olist_orders_dataset o
LEFT JOIN (SELECT order_id, COUNT(*) c FROM olist_order_payments_dataset GROUP BY order_id) x ON x.order_id=o.order_id
UNION ALL
SELECT 'orders-reviews', MIN(COALESCE(x.c,0)), AVG(COALESCE(x.c,0)), MAX(COALESCE(x.c,0))
FROM olist_orders_dataset o
LEFT JOIN (SELECT order_id, COUNT(*) c FROM olist_order_reviews_dataset GROUP BY order_id) x ON x.order_id=o.order_id
UNION ALL
SELECT 'customer_id-orders', MIN(COALESCE(x.c,0)), AVG(COALESCE(x.c,0)), MAX(COALESCE(x.c,0))
FROM olist_customers_dataset p
LEFT JOIN (SELECT customer_id, COUNT(*) c FROM olist_orders_dataset GROUP BY customer_id) x ON x.customer_id=p.customer_id
UNION ALL
SELECT 'customer_unique_id-orders', MIN(c), AVG(c), MAX(c)
FROM (SELECT cu.customer_unique_id, COUNT(o.order_id) c FROM olist_customers_dataset cu
      LEFT JOIN olist_orders_dataset o ON o.customer_id=cu.customer_id GROUP BY cu.customer_unique_id) t
UNION ALL
SELECT 'products-items', MIN(COALESCE(x.c,0)), AVG(COALESCE(x.c,0)), MAX(COALESCE(x.c,0))
FROM olist_products_dataset p
LEFT JOIN (SELECT product_id, COUNT(*) c FROM olist_order_items_dataset GROUP BY product_id) x ON x.product_id=p.product_id
UNION ALL
SELECT 'sellers-items', MIN(COALESCE(x.c,0)), AVG(COALESCE(x.c,0)), MAX(COALESCE(x.c,0))
FROM olist_sellers_dataset s
LEFT JOIN (SELECT seller_id, COUNT(*) c FROM olist_order_items_dataset GROUP BY seller_id) x ON x.seller_id=s.seller_id;
-- 3) Orphan rows
SELECT 'items-orders' chk, COUNT(*) n FROM olist_order_items_dataset i
 LEFT JOIN olist_orders_dataset o ON o.order_id=i.order_id WHERE o.order_id IS NULL
UNION ALL SELECT 'items-products', COUNT(*) FROM olist_order_items_dataset i
 LEFT JOIN olist_products_dataset p ON p.product_id=i.product_id WHERE p.product_id IS NULL
UNION ALL SELECT 'items-sellers', COUNT(*) FROM olist_order_items_dataset i
 LEFT JOIN olist_sellers_dataset s ON s.seller_id=i.seller_id WHERE s.seller_id IS NULL;
 -- 4) Duplicates
SELECT geolocation_zip_code_prefix, COUNT(*) c FROM olist_geolocation_dataset
GROUP BY geolocation_zip_code_prefix HAVING c>1 ORDER BY c DESC LIMIT 10;

SELECT COUNT(*) - COUNT(DISTINCT review_id) AS repeated_review_ids FROM olist_order_reviews_dataset;
-- 5) Zip codes missing from geolocation
SELECT 'customers' t, COUNT(*) n FROM olist_customers_dataset c
LEFT JOIN (SELECT DISTINCT geolocation_zip_code_prefix z FROM olist_geolocation_dataset) g
 ON g.z=c.customer_zip_code_prefix WHERE g.z IS NULL
UNION ALL
SELECT 'sellers', COUNT(*) FROM olist_sellers_dataset s
LEFT JOIN (SELECT DISTINCT geolocation_zip_code_prefix z FROM olist_geolocation_dataset) g
 ON g.z=s.seller_zip_code_prefix WHERE g.z IS NULL;
 -- 6) Categories without translation
SELECT DISTINCT p.product_category_name FROM olist_products_dataset p
LEFT JOIN product_category_name_translation t ON t.product_category_name=p.product_category_name
WHERE t.product_category_name IS NULL AND COALESCE(p.product_category_name,'')<>'';

-- 7) Missing values
SELECT SUM(COALESCE(product_category_name,'')='') AS products_no_category FROM olist_products_dataset;

SELECT SUM(COALESCE(CAST(order_approved_at AS CHAR),'')='') AS no_approved,
       SUM(COALESCE(CAST(order_delivered_carrier_date AS CHAR),'')='') AS no_carrier,
       SUM(COALESCE(CAST(order_delivered_customer_date AS CHAR),'')='') AS no_delivered
FROM olist_orders_dataset;

-- 8) Order status values
SELECT order_status, COUNT(*) c FROM olist_orders_dataset GROUP BY order_status ORDER BY c DESC;

-- 9) Payments vs items total
SELECT COUNT(*) AS mismatched_orders
FROM (SELECT order_id, SUM(price+freight_value) v FROM olist_order_items_dataset GROUP BY order_id) i
JOIN (SELECT order_id, SUM(payment_value) v FROM olist_order_payments_dataset GROUP BY order_id) p
  ON p.order_id=i.order_id
WHERE ABS(ROUND(i.v-p.v,2)) > 0.01;