from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash
import mysql.connector
from mysql.connector import Error
from functools import wraps
from datetime import datetime, date, timedelta
import hashlib
import os

app = Flask(__name__)
app.secret_key = 'sigop_secret_key_2024'

# ─── DB CONFIG ───────────────────────────────────────────────────────────────
DB_CONFIG = {
    'host': 'localhost',
    'user': 'root',
    'password': 'ArjunBadoni@12',        # change to your MySQL password
    'database': 'sigop_db'
}

def get_db():
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        return conn
    except Error as e:
        print(f"DB Error: {e}")
        return None

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

# ─── INIT DB ─────────────────────────────────────────────────────────────────
def init_db():
    try:
        conn = mysql.connector.connect(
            host=DB_CONFIG['host'],
            user=DB_CONFIG['user'],
            password=DB_CONFIG['password']
        )
        cur = conn.cursor()
        cur.execute("CREATE DATABASE IF NOT EXISTS sigop_db")
        conn.database = 'sigop_db'

        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(100) NOT NULL,
                email VARCHAR(100) UNIQUE NOT NULL,
                password VARCHAR(255) NOT NULL,
                role ENUM('admin','employee') DEFAULT 'employee',
                department VARCHAR(100) DEFAULT 'General',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS attendance (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                date DATE NOT NULL,
                status ENUM('present','absent','late','half_day') DEFAULT 'present',
                check_in TIME,
                check_out TIME,
                FOREIGN KEY (user_id) REFERENCES users(id),
                UNIQUE KEY uq_user_date (user_id, date)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS sales (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                amount DECIMAL(10,2) NOT NULL,
                description VARCHAR(255),
                sale_date DATE NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS complaints (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                title VARCHAR(200) NOT NULL,
                description TEXT NOT NULL,
                status ENUM('pending','in_review','resolved','rejected') DEFAULT 'pending',
                admin_response TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        # Seed admin
        cur.execute("SELECT id FROM users WHERE email='admin@sigop.com'")
        if not cur.fetchone():
            cur.execute("""
                INSERT INTO users (name, email, password, role, department)
                VALUES (%s, %s, %s, %s, %s)
            """, ('Super Admin', 'admin@sigop.com', hash_password('admin123'), 'admin', 'Administration'))

            conn.commit()
            print("Tables created successfully")

            cur.close()
            conn.close()

    except Exception as e:
        print("❌ ERROR:", e)


print("INIT DB CALLED")
# ─── AUTH DECORATORS ─────────────────────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        if session.get('role') != 'admin':
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated

# ─── AUTH ROUTES ─────────────────────────────────────────────────────────────
@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = hash_password(request.form['password'])
        conn = get_db()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM users WHERE email=%s AND password=%s", (email, password))
        user = cur.fetchone()
        cur.close(); conn.close()
        if user:
            session['user_id'] = user['id']
            session['name'] = user['name']
            session['role'] = user['role']
            session['email'] = user['email']
            return redirect(url_for('dashboard'))
        flash('Invalid credentials', 'error')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = hash_password(request.form['password'])
        department = request.form.get('department', 'General')
        conn = get_db()
        cur = conn.cursor()
        try:
            cur.execute("""
                INSERT INTO users (name, email, password, department)
                VALUES (%s, %s, %s, %s)
            """, (name, email, password, department))
            conn.commit()
            flash('Account created! Please login.', 'success')
            return redirect(url_for('login'))
        except Error as e:
            print("REAL ERROR:", e)
            flash('Email already exists.', 'error')
        finally:
            cur.close(); conn.close()
    return render_template('register.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ─── DASHBOARD ───────────────────────────────────────────────────────────────
@app.route('/dashboard')
@login_required
def dashboard():
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    uid = session['user_id']
    today = date.today()

    # Attendance today
    cur.execute("SELECT * FROM attendance WHERE user_id=%s AND date=%s", (uid, today))
    today_att = cur.fetchone()

    # This month attendance summary
    cur.execute("""
        SELECT 
            COUNT(*) as total,
            SUM(status='present') as present,
            SUM(status='absent') as absent,
            SUM(status='late') as late
        FROM attendance WHERE user_id=%s AND MONTH(date)=MONTH(%s) AND YEAR(date)=YEAR(%s)
    """, (uid, today, today))
    att_summary = cur.fetchone()

    # Sales this week
    week_start = today - timedelta(days=today.weekday())
    cur.execute("""
        SELECT COALESCE(SUM(amount),0) as weekly FROM sales
        WHERE user_id=%s AND sale_date >= %s
    """, (uid, week_start))
    weekly_sales = cur.fetchone()['weekly']

    # Sales this month
    cur.execute("""
        SELECT COALESCE(SUM(amount),0) as monthly FROM sales
        WHERE user_id=%s AND MONTH(sale_date)=MONTH(%s) AND YEAR(sale_date)=YEAR(%s)
    """, (uid, today, today))
    monthly_sales = cur.fetchone()['monthly']

    # My complaints
    cur.execute("SELECT COUNT(*) as cnt FROM complaints WHERE user_id=%s", (uid,))
    complaint_count = cur.fetchone()['cnt']

    # Admin extras
    admin_data = {}
    if session['role'] == 'admin':
        cur.execute("SELECT COUNT(*) as cnt FROM users WHERE role='employee'", )
        admin_data['total_employees'] = cur.fetchone()['cnt']
        cur.execute("SELECT COUNT(*) as cnt FROM complaints WHERE status='pending'")
        admin_data['pending_complaints'] = cur.fetchone()['cnt']
        cur.execute("SELECT COALESCE(SUM(amount),0) as tot FROM sales WHERE MONTH(sale_date)=MONTH(%s)", (today,))
        admin_data['total_sales'] = cur.fetchone()['tot']
        cur.execute("""
            SELECT COUNT(*) as present FROM attendance WHERE date=%s AND status='present'
        """, (today,))
        admin_data['present_today'] = cur.fetchone()['present']

    cur.close(); conn.close()
    return render_template('dashboard.html',
        today_att=today_att, att_summary=att_summary,
        weekly_sales=weekly_sales, monthly_sales=monthly_sales,
        complaint_count=complaint_count, admin_data=admin_data, today=today)

# ─── ATTENDANCE ───────────────────────────────────────────────────────────────
@app.route('/attendance', methods=['GET', 'POST'])
@login_required
def attendance():
    conn = get_db(); cur = conn.cursor(dictionary=True)
    uid = session['user_id']
    today = date.today()

    if request.method == 'POST':
        action = request.form.get('action')
        now = datetime.now().time()
        try:
            if action == 'checkin':
                status = 'late' if now.hour >= 10 else 'present'
                cur.execute("""
                    INSERT INTO attendance (user_id, date, status, check_in)
                    VALUES (%s,%s,%s,%s)
                    ON DUPLICATE KEY UPDATE check_in=%s, status=%s
                """, (uid, today, status, now, now, status))
            elif action == 'checkout':
                cur.execute("""
                    UPDATE attendance SET check_out=%s WHERE user_id=%s AND date=%s
                """, (now, uid, today))
            conn.commit()
            flash('Attendance updated!', 'success')
        except Error as e:
            flash(str(e), 'error')

    # My attendance records
    cur.execute("""
        SELECT * FROM attendance WHERE user_id=%s ORDER BY date DESC LIMIT 30
    """, (uid,))
    records = cur.fetchall()

    cur.execute("SELECT * FROM attendance WHERE user_id=%s AND date=%s", (uid, today))
    today_rec = cur.fetchone()

    cur.close(); conn.close()
    return render_template('attendance.html', records=records, today_rec=today_rec, today=today)

@app.route('/admin/attendance')
@admin_required
def admin_attendance():
    conn = get_db(); cur = conn.cursor(dictionary=True)
    selected_date = request.args.get('date', str(date.today()))
    cur.execute("""
        SELECT u.name, u.department, a.status, a.check_in, a.check_out, a.date
        FROM users u
        LEFT JOIN attendance a ON u.id=a.user_id AND a.date=%s
        WHERE u.role='employee'
        ORDER BY u.name
    """, (selected_date,))
    records = cur.fetchall()
    cur.close(); conn.close()
    return render_template('admin_attendance.html', records=records, selected_date=selected_date)

# ─── SALES ───────────────────────────────────────────────────────────────────
@app.route('/sales', methods=['GET', 'POST'])
@login_required
def sales():
    conn = get_db(); cur = conn.cursor(dictionary=True)
    uid = session['user_id']
    today = date.today()

    if request.method == 'POST':
        amount = float(request.form['amount'])
        description = request.form.get('description', '')
        sale_date = request.form.get('sale_date', str(today))
        cur.execute("""
            INSERT INTO sales (user_id, amount, description, sale_date)
            VALUES (%s,%s,%s,%s)
        """, (uid, amount, description, sale_date))
        conn.commit()
        flash('Sale recorded!', 'success')

    # Weekly
    week_start = today - timedelta(days=today.weekday())
    cur.execute("""
        SELECT * FROM sales WHERE user_id=%s AND sale_date>=%s ORDER BY sale_date DESC
    """, (uid, week_start))
    weekly = cur.fetchall()

    # Monthly
    cur.execute("""
        SELECT * FROM sales WHERE user_id=%s 
        AND MONTH(sale_date)=MONTH(%s) AND YEAR(sale_date)=YEAR(%s)
        ORDER BY sale_date DESC
    """, (uid, today, today))
    monthly = cur.fetchall()

    # Chart data (last 7 days)
    labels, values = [], []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        cur.execute("SELECT COALESCE(SUM(amount),0) as tot FROM sales WHERE user_id=%s AND sale_date=%s", (uid, d))
        row = cur.fetchone()
        labels.append(d.strftime('%a'))
        values.append(float(row['tot']))

    cur.close(); conn.close()
    return render_template('sales.html', weekly=weekly, monthly=monthly,
                           labels=labels, values=values, today=today)

@app.route('/admin/sales')
@admin_required
def admin_sales():
    conn = get_db(); cur = conn.cursor(dictionary=True)
    today = date.today()
    week_start = today - timedelta(days=today.weekday())

    cur.execute("""
        SELECT u.name, u.department,
            COALESCE(SUM(CASE WHEN s.sale_date>=%s THEN s.amount END),0) as weekly,
            COALESCE(SUM(CASE WHEN MONTH(s.sale_date)=MONTH(%s) THEN s.amount END),0) as monthly,
            COUNT(s.id) as total_sales
        FROM users u
        LEFT JOIN sales s ON u.id=s.user_id
        WHERE u.role='employee'
        GROUP BY u.id, u.name, u.department
        ORDER BY monthly DESC
    """, (week_start, today))
    employees = cur.fetchall()

    cur.close(); conn.close()
    return render_template('admin_sales.html', employees=employees)

# ─── COMPLAINTS ───────────────────────────────────────────────────────────────
@app.route('/complaints', methods=['GET', 'POST'])
@login_required
def complaints():
    conn = get_db(); cur = conn.cursor(dictionary=True)
    uid = session['user_id']

    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        cur.execute("""
            INSERT INTO complaints (user_id, title, description)
            VALUES (%s,%s,%s)
        """, (uid, title, description))
        conn.commit()
        flash('Complaint submitted!', 'success')

    cur.execute("""
        SELECT * FROM complaints WHERE user_id=%s ORDER BY created_at DESC
    """, (uid,))
    my_complaints = cur.fetchall()
    cur.close(); conn.close()
    return render_template('complaints.html', complaints=my_complaints)

@app.route('/admin/complaints', methods=['GET', 'POST'])
@admin_required
def admin_complaints():
    conn = get_db(); cur = conn.cursor(dictionary=True)

    if request.method == 'POST':
        cid = request.form['complaint_id']
        status = request.form['status']
        response = request.form.get('response', '')
        cur.execute("""
            UPDATE complaints SET status=%s, admin_response=%s WHERE id=%s
        """, (status, response, cid))
        conn.commit()
        flash('Complaint updated!', 'success')

    cur.execute("""
        SELECT c.*, u.name as employee_name, u.department
        FROM complaints c JOIN users u ON c.user_id=u.id
        ORDER BY c.created_at DESC
    """)
    all_complaints = cur.fetchall()
    cur.close(); conn.close()
    return render_template('admin_complaints.html', complaints=all_complaints)

# ─── ADMIN EMPLOYEE PERFORMANCE ──────────────────────────────────────────────
@app.route('/admin/performance')
@admin_required
def admin_performance():
    conn = get_db(); cur = conn.cursor(dictionary=True)
    today = date.today()
    week_start = today - timedelta(days=today.weekday())

    cur.execute("""
        SELECT u.id, u.name, u.email, u.department,
            COALESCE(SUM(CASE WHEN s.sale_date>=%s THEN s.amount END),0) as weekly_sales,
            COALESCE(SUM(CASE WHEN MONTH(s.sale_date)=MONTH(%s) THEN s.amount END),0) as monthly_sales,
            COUNT(DISTINCT s.id) as total_sales_count,
            (SELECT COUNT(*) FROM attendance a WHERE a.user_id=u.id AND MONTH(a.date)=MONTH(%s) AND a.status='present') as present_days,
            (SELECT COUNT(*) FROM attendance a WHERE a.user_id=u.id AND MONTH(a.date)=MONTH(%s) AND a.status='absent') as absent_days,
            (SELECT COUNT(*) FROM attendance a WHERE a.user_id=u.id AND MONTH(a.date)=MONTH(%s) AND a.status='late') as late_days,
            (SELECT COUNT(*) FROM complaints c WHERE c.user_id=u.id) as complaints
        FROM users u
        LEFT JOIN sales s ON u.id=s.user_id
        WHERE u.role='employee'
        GROUP BY u.id, u.name, u.email, u.department
        ORDER BY monthly_sales DESC
    """, (week_start, today, today, today, today))
    employees = cur.fetchall()
    cur.close(); conn.close()
    return render_template('admin_performance.html', employees=employees)

# ─── API: Chart data for admin ────────────────────────────────────────────────
@app.route('/api/sales_chart')
@admin_required
def api_sales_chart():
    conn = get_db(); cur = conn.cursor(dictionary=True)
    today = date.today()
    labels, values = [], []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        cur.execute("SELECT COALESCE(SUM(amount),0) as tot FROM sales WHERE sale_date=%s", (d,))
        row = cur.fetchone()
        labels.append(d.strftime('%a %d'))
        values.append(float(row['tot']))
    cur.close(); conn.close()
    return jsonify({'labels': labels, 'values': values})

if __name__ == '__main__':
    init_db()
    app.run(debug=True)