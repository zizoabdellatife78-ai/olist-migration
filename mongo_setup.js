// Run in mongosh after: use olist
db.orders.createIndex({ "customer.uniqueId": 1, purchasedAt: -1 });
db.orders.createIndex({ "items.sellerId": 1, purchasedAt: -1 });
db.orders.createIndex({ "items.productId": 1 });
db.orders.createIndex({ status: 1, purchasedAt: -1 });
db.orders.createIndex({ purchasedAt: 1 });
db.reviews.createIndex({ "_id.orderId": 1 });

function rules(name, required, props = {}) {
  return db.runCommand({ collMod: name, validator: { $jsonSchema: {
    bsonType: "object", required: required, properties: props } } });
}
rules("orders", ["customer","status","purchasedAt","items"],
      { purchasedAt: { bsonType: "date" }, items: { bsonType: "array" } });
rules("customers", ["customerIds","zip"]);
rules("products", ["category"]);
rules("sellers", ["zip","state"]);
rules("reviews", ["score"], { score: { bsonType: "int", minimum: 1, maximum: 5 } });
rules("geolocation", ["location"]);

db.createUser({ user: "etl_writer", pwd: passwordPrompt(), roles: ["readWrite"] })
db.createUser({ user: "app_reader", pwd: passwordPrompt(), roles: ["read"] })