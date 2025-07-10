import sqlite3
import os

# Connect to the database
conn = sqlite3.connect('db.sqlite3')
cursor = conn.cursor()

# Check if product with id=7 exists
cursor.execute("SELECT id, name, image FROM store_product WHERE id = 7")
result = cursor.fetchone()

if result:
    product_id, name, image_path = result
    print(f"Product ID: {product_id}")
    print(f"Name: {name}")
    print(f"Image path: {image_path}")
    
    # Check if the image file exists
    if image_path:
        full_path = os.path.join('media', image_path)
        if os.path.exists(full_path):
            print(f"✓ Image file exists at: {full_path}")
        else:
            print(f"✗ Image file NOT found at: {full_path}")
    else:
        print("✗ No image path in database")
else:
    print("Product with ID 7 not found")

# Let's also check all products
print("\nAll products:")
cursor.execute("SELECT id, name, image FROM store_product")
products = cursor.fetchall()
for product in products:
    print(f"ID: {product[0]}, Name: {product[1]}, Image: {product[2]}")

conn.close() 