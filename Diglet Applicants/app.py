import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = 'gramseva_secure_secret_key'  # Required for session handling
DB_NAME = 'gram.db'

# Helper function to establish database connection with timeout to prevent locking
def get_db_connection():
    conn = sqlite3.connect(DB_NAME, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

# Initialize SQLite Database inside 'gram.db'
def init_db():
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        
        # Users Table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                mobile_number TEXT NOT NULL UNIQUE,
                ward_zone TEXT NOT NULL,
                password TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Complaints Table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS complaints (
                complaint_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                issue_type TEXT NOT NULL,
                ward_zone TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT DEFAULT 'Pending',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )
        ''')

        # Admin Table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS admin (
                admin_id TEXT PRIMARY KEY,
                password TEXT NOT NULL
            )
        ''')

        # Insert Default Single Admin Credentials
        cursor.execute('''
            INSERT OR IGNORE INTO admin (admin_id, password) 
            VALUES ('admin@gramseva.gov', 'admin123')
        ''')
        
        conn.commit()
    finally:
        conn.close()

# Initialize tables on startup
init_db()

# Route: Index / Auth Page
@app.route('/')
def index():
    return render_template('index.html')

# Route: User Registration
@app.route('/register', methods=['POST'])
def register():
    full_name = request.form['full_name']
    mobile_number = request.form['mobile_number']
    ward_zone = request.form['ward_zone']
    password = request.form['password']
    
    hashed_password = generate_password_hash(password)

    conn = get_db_connection()
    try:
        conn.execute(
            'INSERT INTO users (full_name, mobile_number, ward_zone, password) VALUES (?, ?, ?, ?)',
            (full_name, mobile_number, ward_zone, hashed_password)
        )
        conn.commit()
        flash('Registration successful! Please login with your credentials.', 'success')
    except sqlite3.IntegrityError:
        flash('Mobile number already registered. Please login!', 'danger')
    except sqlite3.OperationalError:
        flash('Database was busy. Please try registering again.', 'danger')
    finally:
        conn.close()

    return redirect(url_for('index'))

# Route: User Login Action
@app.route('/login', methods=['POST'])
def login():
    mobile_number = request.form['mobile_number']
    password = request.form['password']

    conn = get_db_connection()
    try:
        user = conn.execute('SELECT * FROM users WHERE mobile_number = ?', (mobile_number,)).fetchone()
    finally:
        conn.close()

    if user:
        stored_password = user['password']
        is_valid = False
        
        try:
            is_valid = check_password_hash(stored_password, password)
        except ValueError:
            is_valid = (stored_password == password)

        if is_valid:
            session['user_id'] = user['user_id']
            session['user_name'] = user['full_name']
            flash('Welcome to GramSeva Portal!', 'success')
            return redirect(url_for('dashboard'))

    flash('Invalid mobile number or password.', 'danger')
    return redirect(url_for('index'))

# Route: Admin Login Action
@app.route('/admin_login', methods=['POST'])
def admin_login():
    admin_id = request.form['admin_id']
    password = request.form['password']

    conn = get_db_connection()
    try:
        admin_user = conn.execute('SELECT * FROM admin WHERE admin_id = ?', (admin_id,)).fetchone()
    finally:
        conn.close()

    if admin_user and admin_user['password'] == password:
        session['admin_logged_in'] = True
        session['admin_id'] = admin_user['admin_id']
        flash('Welcome Admin! Panchayat Control Panel active.', 'success')
        return redirect(url_for('admin_dashboard'))
    else:
        flash('Invalid Admin Credentials!', 'danger')
        return redirect(url_for('index'))

# Route: Admin Dashboard
@app.route('/admin_dashboard')
def admin_dashboard():
    if not session.get('admin_logged_in'):
        flash('Unauthorized access! Please login as Admin.', 'danger')
        return redirect(url_for('index'))

    conn = get_db_connection()
    try:
        # Fetch all complaints with reporting user details
        all_complaints = conn.execute('''
            SELECT complaints.*, users.full_name, users.mobile_number 
            FROM complaints 
            JOIN users ON complaints.user_id = users.user_id 
            ORDER BY complaints.created_at DESC
        ''').fetchall()
    finally:
        conn.close()

    return render_template('admin_dashboard.html', complaints=all_complaints)

# Route: Toggle Complaint Status (Completed / Pending)
@app.route('/toggle_complaint_status/<int:complaint_id>', methods=['POST'])
def toggle_complaint_status(complaint_id):
    if not session.get('admin_logged_in'):
        flash('Unauthorized action!', 'danger')
        return redirect(url_for('index'))

    conn = get_db_connection()
    try:
        current_status = conn.execute(
            'SELECT status FROM complaints WHERE complaint_id = ?', (complaint_id,)
        ).fetchone()

        if current_status:
            new_status = 'Completed' if current_status['status'] != 'Completed' else 'Pending'
            conn.execute(
                'UPDATE complaints SET status = ? WHERE complaint_id = ?', 
                (new_status, complaint_id)
            )
            conn.commit()
            flash(f'Complaint #{complaint_id} status updated to {new_status}!', 'success')
    finally:
        conn.close()

    return redirect(url_for('admin_dashboard'))

# Route: User Dashboard
@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        flash('Please login to access the dashboard.', 'warning')
        return redirect(url_for('index'))

    user_id = session['user_id']
    conn = get_db_connection()
    try:
        user = conn.execute('SELECT * FROM users WHERE user_id = ?', (user_id,)).fetchone()
        user_complaints = conn.execute(
            'SELECT * FROM complaints WHERE user_id = ? ORDER BY created_at DESC', 
            (user_id,)
        ).fetchall()
    finally:
        conn.close()

    return render_template('dashboard.html', user=user, complaints=user_complaints)

# Route: Submit Complaint Action
@app.route('/submit_complaint', methods=['POST'])
def submit_complaint():
    if 'user_id' not in session:
        return redirect(url_for('index'))

    issue_type = request.form['issue_type']
    ward_zone = request.form['ward_zone']
    description = request.form['description']
    user_id = session['user_id']

    conn = get_db_connection()
    try:
        conn.execute(
            'INSERT INTO complaints (user_id, issue_type, ward_zone, description) VALUES (?, ?, ?, ?)',
            (user_id, issue_type, ward_zone, description)
        )
        conn.commit()
        flash('Complaint reported successfully to Gram Panchayat!', 'success')
    except sqlite3.OperationalError:
        flash('Database was busy, please try submitting again.', 'danger')
    finally:
        conn.close()

    return redirect(url_for('dashboard'))

# Route: Logout
@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully.', 'info')
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(debug=True)