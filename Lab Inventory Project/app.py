from flask import Flask, render_template, request, redirect, flash, url_for, session,jsonify
from datetime import datetime


import sqlite3
from datetime import datetime, timedelta

app = Flask(__name__)
app.secret_key = "secretkey123"  # Needed for flash messages

# ---------------- DASHBOARD ----------------

@app.route('/')
def home():
    if 'admin_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))



@app.route('/dashboard')
def dashboard():
    if 'admin_id' not in session:
        flash("❌ Please login first!", "error")
        return redirect(url_for('login'))
    return render_template('dashboard.html')

import os

# ----- Database configuration -----
BASE_DIR = os.path.dirname(os.path.abspath(__file__))  # current folder
DB_NAME = "Lab_Inventory.db"                           # your actual DB file
DB_PATH = os.path.join(BASE_DIR, DB_NAME)              # full path to the DB

print("Using database at:", DB_PATH)  # optional: debug which DB is being used


@app.route('/login', methods=['GET', 'POST'])
def login():
    # ----- If already logged in, go to dashboard -----
    if 'admin_id' in session:
        return redirect(url_for('dashboard'))

    if request.method == 'GET':
        return render_template('login.html')

    email = request.form['email']
    password = request.form['password']

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # ----- Create first admin if none exists -----
    cursor.execute("SELECT admin_id FROM Admins")
    if not cursor.fetchone():
        cursor.execute(
            "INSERT INTO Admins (email, password, login_status) VALUES (?, ?, 1)",
            (email, password)
        )
        conn.commit()
        admin_id = cursor.lastrowid
        session['admin_id'] = admin_id
        conn.close()
        return redirect(url_for('dashboard'))

    # ----- Validate login credentials -----
    cursor.execute("SELECT admin_id FROM Admins WHERE email=? AND password=?", (email, password))
    admin = cursor.fetchone()

    if not admin:
        flash("❌ Wrong email or password!", "error")
        conn.close()
        return redirect(url_for('login'))

    admin_id = admin[0]

    # ----- Allow login even if login_status is 1 (same admin returning) -----
    cursor.execute("UPDATE Admins SET login_status=1 WHERE admin_id=?", (admin_id,))
    conn.commit()
    conn.close()

    session['admin_id'] = admin_id
    return redirect(url_for('dashboard'))



@app.route('/logout')
def logout():
    admin_id = session.get('admin_id')
    if admin_id:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("UPDATE Admins SET login_status=0 WHERE admin_id=?", (admin_id,))
        conn.commit()
        conn.close()
    session.clear()
    return redirect(url_for('login'))  # <-- fixed


@app.route("/scan_equipment", methods=["GET"])
def scan_equipment():
    equipment_id = request.args.get("id")
    
    # If "id" is provided, act as API check
    if equipment_id:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        conn.execute("PRAGMA foreign_keys = ON")
        
        # Check equipment status
        cursor.execute("SELECT equipment_status FROM Equipment WHERE equipment_id=?", (equipment_id,))
        row = cursor.fetchone()

        if row:
            status = row[0].lower()
            if status == "available":
                # Available → Theft Alert

                # Insert a new alert record with alarm_beep = 1
                cursor.execute("""
                    INSERT INTO Alerts (equipment_id, alarm_beep)
                    VALUES (?, 1)
                """, (equipment_id,))

                conn.commit()
                conn.close()
                return jsonify({"status": "theft"})
            else:
                # Not available → Safe Departure
                conn.close()
                return jsonify({"status": "safe"})
        else:
            conn.close()
            return jsonify({"status": "error", "message": "Equipment ID not found"}), 404

    # If no "id", render the scan page
    return render_template("scan.html")



# ---------------- ADD EQUIPMENT ----------------
@app.route('/addEquipment', methods=['GET', 'POST'])
def add_equipment():
    if request.method == 'POST':
        equip_id = request.form['equip_id'].strip()
        name = request.form['name'].strip()
        status = request.form['status'].strip()
        price = request.form['price'].strip()

        if not equip_id or not name or not status or not price:
            flash("❌ All fields are required!", "error")
            return redirect(url_for('add_equipment'))

        if status not in ['available', 'not_available']:
            flash("❌ Invalid status!", "error")
            return redirect(url_for('add_equipment'))

        try:
            price = float(price)
            if price < 0:
                raise ValueError
        except ValueError:
            flash("❌ Price must be a positive number!", "error")
            return redirect(url_for('add_equipment'))

        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()

            # check duplicate equipment_id
            cursor.execute("SELECT * FROM Equipment WHERE equipment_id=?", (equip_id,))
            if cursor.fetchone():
                flash(f"❌ Equipment ID '{equip_id}' already exists!", "error")
                return redirect(url_for('add_equipment'))

            cursor.execute("""
                INSERT INTO Equipment (equipment_id, name, equipment_status, price)
                VALUES (?, ?, ?, ?)
            """, (equip_id, name, status, price))

            conn.commit()
            flash(f"✔ Equipment '{name}' added successfully!", "success")
        except Exception as e:
            flash(f"❌ Database error: {str(e)}", "error")
        finally:
            conn.close()

        return redirect(url_for('dashboard'))

    return render_template('addEquipment.html')



# .................borrowEquipment.................
@app.route('/borrowEquipment', methods=['GET','POST'])
def borrow_equipment():
    if request.method == 'POST':
        user_id = request.form['user_id'].strip()
        borrower_name = request.form['username'].strip()
        equipment_id = request.form['equipment_id'].strip()
        borrow_date = request.form['borrow_date'].strip() or datetime.now().strftime("%Y-%m-%d")
        due_date = request.form['due_date'].strip()
        borrow_status = request.form['status'].strip() or "Borrowed"

        # ---------------------------------------------
        # Convert dates
        # ---------------------------------------------
        try:
            borrow_dt = datetime.strptime(borrow_date, "%Y-%m-%d")
            due_dt = datetime.strptime(due_date, "%Y-%m-%d")
        except:
            flash("❌ Invalid date format.", "error")
            return redirect(url_for('borrow_equipment'))

        # ---------------------------------------------
        # ✔ Minimum 7-day rule
        # ---------------------------------------------
        if due_dt < borrow_dt + timedelta(days=7):
            flash("❌ Due date must be at least 7 days after borrow date.", "error")
            return redirect(url_for('borrow_equipment'))

        conn = sqlite3.connect(DB_PATH)
        conn.execute("PRAGMA foreign_keys = ON")
        cursor = conn.cursor()

        # ---------------------------------------------
        # ✔ Add user if NOT exists (with full limit = 3)
        # ---------------------------------------------
        cursor.execute("""
            INSERT OR IGNORE INTO Users (user_id, name, borrow_limit)
            VALUES (?, ?, 3)
        """, (user_id, borrower_name))

        # ---------------------------------------------
        # ✔ Fetch user's current borrow limit
        # ---------------------------------------------
        cursor.execute("SELECT borrow_limit FROM Users WHERE user_id=?", (user_id,))
        user_limit = cursor.fetchone()[0]

        # ---------------------------------------------
        # ❌ Stop if user has no borrow limit left
        # ---------------------------------------------
        if user_limit <= 0:
            flash("❌ Borrow limit reached! User cannot borrow more items.", "error")
            conn.close()
            return redirect(url_for('borrow_equipment'))

        # ---------------------------------------------
        # ✔ Check if equipment exists & is available
        # ---------------------------------------------
        cursor.execute("SELECT equipment_status FROM Equipment WHERE equipment_id=?", (equipment_id,))
        eq = cursor.fetchone()

        if not eq:
            flash("❌ Equipment not found!", "error")
            conn.close()
            return redirect(url_for('borrow_equipment'))

        equipment_status = eq[0]

        if equipment_status.lower() != "available":
            flash("❌ Equipment is NOT AVAILABLE!", "error")
            conn.close()
            return redirect(url_for('borrow_equipment'))

        # ---------------------------------------------
        # ✔ Insert Borrow Record
        # ---------------------------------------------
        cursor.execute("""
            INSERT INTO BorrowRecords
            (user_id, equipment_id, borrow_date, due_date, borrow_status, return_condition)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, equipment_id, borrow_date, due_date, borrow_status, None))

        # ---------------------------------------------
        # ✔ Mark equipment unavailable
        # ---------------------------------------------
        cursor.execute("""
            UPDATE Equipment
            SET equipment_status='not available'
            WHERE equipment_id=?
        """, (equipment_id,))

        # ---------------------------------------------
        # ✔ Decrease user's borrow limit by 1
        # ---------------------------------------------
        cursor.execute("""
            UPDATE Users
            SET borrow_limit = borrow_limit - 1
            WHERE user_id=?
        """, (user_id,))

        conn.commit()
        conn.close()

        flash("✔ Borrow record saved! Borrow limit updated.", "success")
        return redirect(url_for('dashboard'))

    return render_template('borrowEquipment.html')


# ---------------- RETURN RECORD UPDATE ----------------
@app.route('/returnRecordUpdate', methods=['GET', 'POST'])
def return_record_update():
    if request.method == 'POST':
        user_id = request.form.get('user_id', '').strip()
        equipment_id = request.form.get('eq_id', '').strip()
        return_date_input = request.form.get('return_date', '').strip()
        return_condition = request.form.get('return_condition', '').strip().lower()  # good/bad/lost
        status = request.form.get('status', '').strip().lower()  # return/overdue

        if not user_id or not equipment_id or not return_date_input or not return_condition or not status:
            flash("❌ All fields are required.", "error")
            return redirect(url_for('return_record_update'))

        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            conn.execute("PRAGMA foreign_keys = ON")

            # Fetch active borrow record
            cursor.execute("""
                SELECT borrow_id, due_date FROM BorrowRecords
                WHERE user_id=? AND equipment_id=? AND borrow_status='Borrowed'
            """, (user_id, equipment_id))
            record = cursor.fetchone()

            if not record:
                flash("❌ No active borrow record found for this user and equipment.", "error")
                return redirect(url_for('return_record_update'))

            borrow_id, due_date_str = record

            # Convert return_date and due_date to datetime objects
            return_date = datetime.strptime(return_date_input, "%Y-%m-%d")
            due_date = datetime.strptime(due_date_str[:10], "%Y-%m-%d")  # safe slice

            # Update BorrowRecords with return info
            cursor.execute("""
                UPDATE BorrowRecords
                SET return_date=?, borrow_status='Returned', return_condition=?
                WHERE borrow_id=?
            """, (return_date_input, return_condition, borrow_id))

            # Update Equipment status to available
            cursor.execute("UPDATE Equipment SET equipment_status='available' WHERE equipment_id=?", (equipment_id,))

            # Increase user's borrow limit by 1
            cursor.execute("""
                UPDATE Users
                SET borrow_limit = borrow_limit + 1
                WHERE user_id=?
            """, (user_id,))

            # Fetch equipment price
            cursor.execute("SELECT price FROM Equipment WHERE equipment_id=?", (equipment_id,))
            price_row = cursor.fetchone()
            price = price_row[0] if price_row else 0

            # Calculate fine
            fine_amount = 0

            # Late return: 10% of price
            if return_date > due_date:
                fine_amount += 0.10 * price

            # Damaged or lost: 50% of price
            if return_condition in ["bad", "damaged", "lost"]:
                fine_amount += 0.50 * price

            # Insert fine if applicable and not already present
            if fine_amount > 0:
                cursor.execute("SELECT 1 FROM Fines WHERE borrow_id=?", (borrow_id,))
                if not cursor.fetchone():
                    cursor.execute("""
                        INSERT INTO Fines (borrow_id, user_id, equipment_id, fine_amount, fine_status)
                        VALUES (?, ?, ?, ?, 'unpaid')
                    """, (borrow_id, user_id, equipment_id, fine_amount))

            conn.commit()
            flash("✔ Return recorded successfully! Borrow limit updated and fines applied if needed.", "success")

        except Exception as e:
            flash(f"❌ Database error: {str(e)}", "error")
        finally:
            conn.close()

        return redirect(url_for('dashboard'))

    # GET request renders the return form
    return render_template('returnRecordUpdate.html')


# ---------------- DELETE EQUIPMENT ----------------
@app.route('/deleteEquipment', methods=['GET', 'POST'])
def delete_equipment():
    if request.method == 'POST':
        equipment_id = request.form['equip_id'].strip()  # Get equipment ID from form

        if not equipment_id:
            flash("❌ Equipment ID is required.", "error")
            return redirect(url_for('delete_equipment'))

        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()

            # Check if equipment exists
            cursor.execute("SELECT equipment_status FROM Equipment WHERE equipment_id=?", (equipment_id,))
            row = cursor.fetchone()
            if not row:
                flash(f"❌ Equipment ID '{equipment_id}' not found.", "error")
                return redirect(url_for('delete_equipment'))

            status = row[0]

            # Prevent deletion if equipment is currently borrowed
            if status == 'not available':
                flash(f"❌ Cannot delete. Equipment '{equipment_id}' is currently borrowed.", "error")
                return redirect(url_for('delete_equipment'))

            # Delete the equipment
            cursor.execute("DELETE FROM Equipment WHERE equipment_id=?", (equipment_id,))
            conn.commit()
            flash(f"✔ Equipment '{equipment_id}' deleted successfully!", "success")

        except Exception as e:
            flash(f"❌ Database error: {str(e)}", "error")

        finally:
            conn.close()

        return redirect(url_for('dashboard'))

    # GET request renders the delete equipment page
    return render_template('deleteEquipment.html')

@app.route('/generate_report', methods=['GET', 'POST'])
def generate_report():
    report_data = None
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    if start_date and end_date:
        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()

            # Query to get usage count for each equipment between the dates
            cursor.execute("""
                SELECT e.equipment_id, e.name, COUNT(b.borrow_id) as times_borrowed
                FROM Equipment e
                LEFT JOIN BorrowRecords b
                    ON e.equipment_id = b.equipment_id
                    AND DATE(b.borrow_date) BETWEEN DATE(?) AND DATE(?)
                GROUP BY e.equipment_id
                ORDER BY times_borrowed DESC
            """, (start_date, end_date))

            report_data = cursor.fetchall()
        except Exception as e:
            flash(f"❌ Error generating report: {str(e)}", "error")
        finally:
            conn.close()

    return render_template('generateReport.html', report_data=report_data)



# ---------------- RUN APP ----------------
if __name__ == '__main__':
    app.run(debug=True)



