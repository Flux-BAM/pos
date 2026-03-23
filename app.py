from flask import Flask, render_template, request, redirect, session
from flask_mysqldb import MySQL
from werkzeug.security import generate_password_hash, check_password_hash
import MySQLdb.cursors
import mysql.connector


app = Flask(__name__)
app.secret_key = "secretkey"

# MySQL Config
app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = ''
app.config['MYSQL_DB'] = 'brewinsight'

mysql = MySQL(app)

# ---------------- LOGIN ----------------
@app.route('/', methods=['GET', 'POST'])
def login():
    error = False
    register_success = request.args.get('register_success')
    register_error = request.args.get('register_error')

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        cursor.execute("SELECT * FROM users WHERE username=%s", (username,))
        user = cursor.fetchone()

        if user and check_password_hash(user['password'], password):
            session['loggedin'] = True
            session['id'] = user['id']
            session['username'] = user['username']
            return redirect('/dashboard')
        else:
            error = True

    return render_template(
        'login.html', 
        error=error,
        register_success=register_success,
        register_error=register_error
    )


# ---------------- REGISTER ----------------
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = generate_password_hash(request.form['password'])

        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

        # Check if username exists
        cursor.execute("SELECT * FROM users WHERE username=%s", (username,))
        existing_user = cursor.fetchone()

        if existing_user:
            return redirect('/?register_error=1')

        
        cursor.execute(
            "INSERT INTO users (username, password) VALUES (%s,%s)",
            (username, password)
        )
        mysql.connection.commit()

        return redirect('/?register_success=1')

    return redirect('/') 

# ---------------- DASHBOARD ----------------
@app.route('/dashboard')
def dashboard():
    if 'loggedin' not in session:
        return redirect('/')

    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    cursor.execute("SELECT SUM(total) as total FROM sales")
    total_sales = cursor.fetchone()['total'] or 0

    cursor.execute("""
        SELECT DATE(created_at) as day, SUM(total) as total
        FROM sales
        GROUP BY DATE(created_at)
        ORDER BY day
                   """)

    daily_sales = cursor.fetchall()

    cursor.execute("""
        SELECT p.name, SUM(si.quantity) as total_sold
        FROM sale_items si
        JOIN products p ON si.product_id = p.id
        GROUP BY p.name
                   """)
    
    product_data = cursor.fetchall()

    cursor.execute("""
    SELECT 
        HOUR(created_at) as hour,
        COUNT(*) as total
    FROM sales
    WHERE created_at IS NOT NULL
    GROUP BY hour
    ORDER BY hour
""")

    peak_hours = cursor.fetchall() or []

    

    return render_template('dashboard.html',
                           username=session['username'],
                           total_sales=total_sales,
                           product_data=product_data,
                           daily_sales=daily_sales,
                           peak_hours=peak_hours
                           )







# ---------------- POS ----------------
@app.route('/orders', methods=['GET', 'POST'])
def orders():
    if 'loggedin' not in session:
        return redirect('/')

    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    if request.method == 'POST':
        product_id = request.form['product_id']
        quantity = int(request.form['quantity'])

        # get product price
        cursor.execute("SELECT price FROM products WHERE id=%s", (product_id,))
        product = cursor.fetchone()

        price = product['price']
        subtotal = quantity * price

        # insert sale
        cursor.execute("""INSERT INTO sales (total, created_at)VALUES (%s, NOW())""", (subtotal,))
        sale_id = cursor.lastrowid

        # insert sale item
        cursor.execute("""
            INSERT INTO sale_items (sale_id, product_id, quantity, price, subtotal)
            VALUES (%s,%s,%s,%s,%s)
        """, (sale_id, product_id, quantity, price, subtotal))

        # deduct stock
        cursor.execute(
            "UPDATE products SET stock = stock - %s WHERE id=%s",
            (quantity, product_id)
        )

        mysql.connection.commit()

        # 🔴 IMPORTANT: redirect after POST
        return redirect('/orders')

    cursor.execute("SELECT * FROM products")
    products = cursor.fetchall()

    return render_template('orders.html', products=products, username=session['username'])


#--------------create orderrr---------------------------

@app.route('/submit_order', methods=['POST'])
def submit_order():

    data = request.get_json()

    customer = data['customer']
    cart = data['cart']

    cursor = mysql.connection.cursor()

    total = 0

    for item in cart:
        total += int(item['subtotal'])

    cursor.execute(
        "INSERT INTO sales (customer_name,total) VALUES (%s,%s)",
        (customer,total)
    )

    sale_id = cursor.lastrowid

    for item in cart:

        cursor.execute("""
        INSERT INTO sale_items (sale_id,product_id,quantity,price,subtotal)
        VALUES (%s,%s,%s,%s,%s)
        """,(sale_id,item['id'],item['qty'],item['price'],item['subtotal']))

        cursor.execute(
        "UPDATE products SET stock=stock-%s WHERE id=%s",
        (item['qty'],item['id'])
        )

    mysql.connection.commit()

    return {"status":"success"}



#-------------------View Orders--------------------------

@app.route('/view_orders')
def view_orders():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute("""  
        SELECT
                    
            sale_items.id AS item_id,
            sales.created_at,
            sales.customer_name AS customer_name,
            products.name AS product_name,
            sale_items.quantity,
            sale_items.subtotal
        FROM sales
        JOIN sale_items ON sales.id = sale_items.sale_id
        JOIN products ON products.id = sale_items.product_id
        ORDER BY sales.created_at DESC
    """)
    orders = cursor.fetchall()
    return render_template('view_orders.html', orders=orders)

@app.route('/done_order/<int:item_id>', methods=['POST'])
def done_order(item_id):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    # delete the sale item
    cursor.execute("DELETE FROM sale_items WHERE id = %s", (item_id,))
    mysql.connection.commit()

    return redirect('/view_orders')



# ---------------- INVENTORY ----------------
@app.route('/inventory', methods=['GET', 'POST'])
def inventory():
    if 'loggedin' not in session:
        return redirect('/')

    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    if request.method == 'POST':
        product_id = request.form['product_id']
        stock = request.form['stock']
        cursor.execute("UPDATE products SET stock=%s WHERE id=%s",
                       (stock, product_id))
        mysql.connection.commit()

    cursor.execute("SELECT * FROM products")
    products = cursor.fetchall()

    return render_template('inventory.html', products=products, username=session['username'])


# ---------------- LOGOUT ----------------
@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')

if __name__ == '__main__':
    app.run(debug=True)