import os, io, csv, uuid
from datetime import date
from functools import wraps

import qrcode
from flask import (Flask, render_template, request, redirect, url_for,
                   flash, session, send_file, abort)
from flask_mysqldb import MySQL
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# ---------------------------------------------------------------- ตั้งค่า
app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY", "change-this-secret-key-before-deployment"),
    MYSQL_HOST=os.getenv("MYSQL_HOST", "localhost"),
    MYSQL_USER=os.getenv("MYSQL_USER", "root"),
    MYSQL_PASSWORD=os.getenv("MYSQL_PASSWORD", ""),
    MYSQL_DB=os.getenv("MYSQL_DB", "qr_asset_system"),
    MYSQL_CURSORCLASS="DictCursor",
)
mysql = MySQL(app)

DEVICE_STATUSES = ("available", "borrowed", "repair", "retired")
REPAIR_STATUSES = ("pending", "in_progress", "completed")
DEVICE_FIELDS = ["asset_code", "name", "category_id", "brand", "model", "serial_number",
                 "location", "responsible_person", "purchase_date", "status", "notes"]


# ---------------------------------------------------------------- ฐานข้อมูล
def query(sql, params=(), one=False):
    """ดึงข้อมูล: one=True ได้ 1 แถว, ไม่เช่นนั้นได้ทุกแถว"""
    cur = mysql.connection.cursor()
    cur.execute(sql, params)
    result = cur.fetchone() if one else cur.fetchall()
    cur.close()
    return result


def execute(sql, params=()):
    """เพิ่ม/แก้ไข/ลบ — ถ้า error จะ rollback ให้เอง แล้วส่ง error ต่อ"""
    cur = mysql.connection.cursor()
    try:
        cur.execute(sql, params)
        mysql.connection.commit()
        return cur.lastrowid
    except Exception:
        mysql.connection.rollback()
        raise
    finally:
        cur.close()


def get_device(device_id):
    """ดึงอุปกรณ์ 1 ชิ้น (พร้อมชื่อประเภท) ถ้าไม่พบให้ขึ้น 404"""
    device = query("""SELECT d.*, c.name AS category_name FROM devices d
                      LEFT JOIN categories c ON c.id = d.category_id
                      WHERE d.id = %s""", (device_id,), one=True)
    return device or abort(404)


def device_form_values():
    """อ่านค่าจากฟอร์มอุปกรณ์ (ช่องว่าง = NULL)"""
    values = {k: request.form.get(k, "").strip() or None for k in DEVICE_FIELDS}
    if values["status"] not in DEVICE_STATUSES:
        values["status"] = "available"
    return values


# ---------------------------------------------------------------- สิทธิ์การใช้งาน
def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            abort(403)
        return fn(*args, **kwargs)
    return wrapper


@app.context_processor
def inject_user():
    return {"current_user": session.get("full_name"), "current_role": session.get("role")}


# ---------------------------------------------------------------- เข้าสู่ระบบ
@app.route("/setup", methods=["GET", "POST"])
def setup():
    """สร้าง Admin คนแรก (ใช้ได้ครั้งเดียว ตอนยังไม่มีผู้ใช้)"""
    if query("SELECT COUNT(*) AS n FROM users", one=True)["n"]:
        return "มีบัญชีผู้ใช้แล้ว กรุณาเข้าสู่ระบบที่ /login", 403
    if request.method == "POST":
        f = request.form
        username, full_name = f.get("username", "").strip(), f.get("full_name", "").strip()
        password = f.get("password", "")
        if not username or not full_name or len(password) < 8:
            flash("กรอกข้อมูลให้ครบ และรหัสผ่านต้องมีอย่างน้อย 8 ตัวอักษร", "danger")
        else:
            execute("INSERT INTO users(username,password_hash,full_name,role) VALUES(%s,%s,%s,'admin')",
                    (username, generate_password_hash(password), full_name))
            flash("สร้างบัญชีผู้ดูแลระบบแล้ว กรุณาเข้าสู่ระบบ", "success")
            return redirect(url_for("login"))
    return render_template("setup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = query("SELECT * FROM users WHERE username=%s",
                     (request.form.get("username", "").strip(),), one=True)
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session.update(user_id=user["id"], full_name=user["full_name"], role=user["role"])
            return redirect(request.args.get("next") or url_for("dashboard"))
        flash("ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง", "danger")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    """สมัครสมาชิกสำหรับเจ้าหน้าที่ (สิทธิ์ staff เท่านั้น)"""
    if request.method == "POST":
        f = request.form
        username = f.get("username", "").strip()
        full_name = f.get("full_name", "").strip()
        password = f.get("password", "")
        if not username or not full_name or len(password) < 8:
            flash("กรอกข้อมูลให้ครบ และรหัสผ่านต้องมีอย่างน้อย 8 ตัวอักษร", "danger")
        else:
            try:
                execute("INSERT INTO users(username,password_hash,full_name,role) VALUES (%s,%s,%s,'staff')",
                        (username, generate_password_hash(password), full_name))
                flash("สมัครสมาชิกสำเร็จ กรุณาเข้าสู่ระบบ", "success")
                return redirect(url_for("login"))
            except Exception:
                flash("สมัครไม่สำเร็จ: ชื่อผู้ใช้นี้มีคนใช้แล้ว", "danger")
    return render_template("register.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------- ภาพรวม
@app.route("/")
@login_required
def dashboard():
    counts = {r["status"]: r["n"] for r in
              query("SELECT status, COUNT(*) AS n FROM devices GROUP BY status")}
    stats = {"total": sum(counts.values()),
             "available": counts.get("available", 0),
             "borrowed": counts.get("borrowed", 0),
             "repair": counts.get("repair", 0)}
    recent = query("SELECT asset_code, name, status, location FROM devices "
                   "ORDER BY created_at DESC LIMIT 6")
    return render_template("dashboard.html", stats=stats, recent=recent)


# ---------------------------------------------------------------- อุปกรณ์
@app.route("/devices")
@login_required
def devices():
    keyword = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()

    sql = """SELECT d.*, c.name AS category_name FROM devices d
             LEFT JOIN categories c ON c.id = d.category_id WHERE 1=1"""
    params = []
    if keyword:
        sql += " AND (d.asset_code LIKE %s OR d.name LIKE %s OR d.serial_number LIKE %s OR d.location LIKE %s)"
        params += [f"%{keyword}%"] * 4
    if status in DEVICE_STATUSES:
        sql += " AND d.status = %s"
        params.append(status)
    rows = query(sql + " ORDER BY d.id DESC", params)
    return render_template("devices.html", devices=rows, q=keyword, selected_status=status)


@app.route("/devices/new", methods=["GET", "POST"])
@login_required
def add_device():
    if request.method == "POST":
        v = device_form_values()
        if not v["asset_code"] or not v["name"]:
            flash("กรุณากรอกรหัสครุภัณฑ์และชื่ออุปกรณ์", "danger")
        else:
            try:
                device_id = execute(
                    f"INSERT INTO devices ({','.join(DEVICE_FIELDS)},qr_token) "
                    f"VALUES ({','.join(['%s'] * (len(DEVICE_FIELDS) + 1))})",
                    [v[k] for k in DEVICE_FIELDS] + [str(uuid.uuid4())])
                flash("เพิ่มอุปกรณ์เรียบร้อยแล้ว", "success")
                return redirect(url_for("device_detail", device_id=device_id))
            except Exception:
                flash("บันทึกไม่สำเร็จ: รหัสครุภัณฑ์อาจซ้ำ หรือข้อมูลไม่ถูกต้อง", "danger")
    return render_template("device_form.html", device=None, page_title="เพิ่มอุปกรณ์",
                           categories=query("SELECT * FROM categories ORDER BY name"))


@app.route("/devices/<int:device_id>/edit", methods=["GET", "POST"])
@login_required
def edit_device(device_id):
    device = get_device(device_id)
    if request.method == "POST":
        v = device_form_values()
        if not v["asset_code"] or not v["name"]:
            flash("กรุณากรอกรหัสครุภัณฑ์และชื่ออุปกรณ์", "danger")
        else:
            try:
                set_clause = ",".join(f"{k}=%s" for k in DEVICE_FIELDS)
                execute(f"UPDATE devices SET {set_clause} WHERE id=%s",
                        [v[k] for k in DEVICE_FIELDS] + [device_id])
                flash("แก้ไขข้อมูลแล้ว", "success")
                return redirect(url_for("device_detail", device_id=device_id))
            except Exception:
                flash("แก้ไขไม่สำเร็จ กรุณาตรวจสอบรหัสครุภัณฑ์", "danger")
    return render_template("device_form.html", device=device, page_title="แก้ไขอุปกรณ์",
                           categories=query("SELECT * FROM categories ORDER BY name"))


@app.post("/devices/<int:device_id>/delete")
@login_required
@admin_required
def delete_device(device_id):
    on_loan = query("SELECT COUNT(*) AS n FROM borrow_records WHERE device_id=%s AND return_date IS NULL",
                    (device_id,), one=True)["n"]
    if on_loan:
        flash("ลบไม่ได้: อุปกรณ์ยังถูกยืมอยู่", "danger")
    else:
        try:
            execute("DELETE FROM devices WHERE id=%s", (device_id,))
            flash("ลบอุปกรณ์แล้ว", "success")
        except Exception:
            flash("ลบไม่ได้: อุปกรณ์นี้มีประวัติยืมหรือซ่อมอยู่", "danger")
    return redirect(url_for("devices"))


@app.route("/devices/<int:device_id>")
@login_required
def device_detail(device_id):
    return render_template(
        "device_detail.html",
        device=get_device(device_id),
        borrows=query("SELECT * FROM borrow_records WHERE device_id=%s ORDER BY id DESC", (device_id,)),
        repairs=query("SELECT * FROM repair_records WHERE device_id=%s ORDER BY id DESC", (device_id,)))


# ---------------------------------------------------------------- QR Code
@app.route("/scan/<token>")
def scan(token):
    """หน้าที่เปิดเมื่อสแกน QR (ไม่ต้องล็อกอิน)"""
    device = query("""SELECT d.*, c.name AS category_name FROM devices d
                      LEFT JOIN categories c ON c.id = d.category_id
                      WHERE d.qr_token = %s""", (token,), one=True)
    if not device:
        abort(404)
    return render_template("scan.html", device=device)


@app.route("/devices/<int:device_id>/qr")
@login_required
def qr_image(device_id):
    device = get_device(device_id)
    image = qrcode.make(url_for("scan", token=device["qr_token"], _external=True))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    buffer.seek(0)
    return send_file(buffer, mimetype="image/png",
                     download_name=f"{secure_filename(device['asset_code'])}.png")


# ---------------------------------------------------------------- ยืม-คืน
@app.route("/borrow")
@login_required
def borrow_list():
    records = query("""SELECT b.*, d.asset_code, d.name FROM borrow_records b
                       JOIN devices d ON d.id = b.device_id ORDER BY b.id DESC""")
    available = query("SELECT id, asset_code, name FROM devices WHERE status='available' ORDER BY asset_code")
    return render_template("borrow.html", records=records, available=available)


@app.post("/borrow/new")
@login_required
def borrow_new():
    f = request.form
    device = query("SELECT status FROM devices WHERE id=%s", (f.get("device_id"),), one=True)
    if not device or device["status"] != "available":
        flash("อุปกรณ์นี้ไม่พร้อมให้ยืม", "danger")
    elif not f.get("borrower_name", "").strip():
        flash("กรุณาระบุชื่อผู้ยืม", "danger")
    else:
        try:
            execute("""INSERT INTO borrow_records
                       (device_id,borrower_name,borrower_contact,borrow_date,due_date,note,created_by)
                       VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                    (f["device_id"], f["borrower_name"].strip(), f.get("borrower_contact"),
                     f.get("borrow_date") or date.today(), f.get("due_date") or None,
                     f.get("note"), session["user_id"]))
            execute("UPDATE devices SET status='borrowed' WHERE id=%s", (f["device_id"],))
            flash("บันทึกการยืมแล้ว", "success")
        except Exception:
            flash("บันทึกการยืมไม่สำเร็จ", "danger")
    return redirect(url_for("borrow_list"))


@app.post("/borrow/<int:record_id>/return")
@login_required
def borrow_return(record_id):
    record = query("SELECT * FROM borrow_records WHERE id=%s", (record_id,), one=True)
    if record and not record["return_date"]:
        execute("UPDATE borrow_records SET return_date=%s WHERE id=%s", (date.today(), record_id))
        execute("UPDATE devices SET status='available' WHERE id=%s", (record["device_id"],))
        flash("บันทึกการคืนแล้ว", "success")
    return redirect(url_for("borrow_list"))


# ---------------------------------------------------------------- แจ้งซ่อม
@app.route("/repairs")
@login_required
def repairs():
    records = query("""SELECT r.*, d.asset_code, d.name FROM repair_records r
                       JOIN devices d ON d.id = r.device_id ORDER BY r.id DESC""")
    device_rows = query("SELECT id, asset_code, name FROM devices WHERE status!='retired' ORDER BY asset_code")
    return render_template("repairs.html", records=records, devices=device_rows)


@app.post("/repairs/new")
@login_required
def repair_new():
    f = request.form
    device = query("SELECT id FROM devices WHERE id=%s", (f.get("device_id"),), one=True)
    if not device or not f.get("problem", "").strip():
        flash("กรุณาเลือกอุปกรณ์และระบุอาการเสีย", "danger")
    else:
        execute("""INSERT INTO repair_records(device_id,problem,reported_date,status,created_by)
                   VALUES (%s,%s,%s,'pending',%s)""",
                (device["id"], f["problem"].strip(), f.get("reported_date") or date.today(), session["user_id"]))
        execute("UPDATE devices SET status='repair' WHERE id=%s", (device["id"],))
        flash("บันทึกแจ้งซ่อมแล้ว", "success")
    return redirect(url_for("repairs"))


@app.post("/repairs/<int:repair_id>/update")
@login_required
def repair_update(repair_id):
    repair = query("SELECT device_id FROM repair_records WHERE id=%s", (repair_id,), one=True)
    if not repair:
        abort(404)
    f = request.form
    status = f.get("status", "pending")
    if status not in REPAIR_STATUSES:
        abort(400)
    done = status == "completed"
    execute("UPDATE repair_records SET status=%s, repair_detail=%s, cost=%s, completed_date=%s WHERE id=%s",
            (status, f.get("repair_detail"), f.get("cost") or 0, date.today() if done else None, repair_id))
    if done:
        execute("UPDATE devices SET status='available' WHERE id=%s AND status='repair'", (repair["device_id"],))
    flash("อัปเดตงานซ่อมแล้ว", "success")
    return redirect(url_for("repairs"))


# ---------------------------------------------------------------- รายงาน
def report_rows():
    """ข้อมูลรายงาน ใช้ร่วมกันทั้งหน้าเว็บ, CSV และ PDF"""
    return query("""SELECT d.asset_code, d.name, COALESCE(c.name,'-') AS category_name, d.brand,
                           d.model, d.serial_number, d.location, d.status
                    FROM devices d LEFT JOIN categories c ON c.id = d.category_id
                    ORDER BY d.asset_code""")


@app.route("/reports")
@login_required
def reports():
    return render_template("reports.html", devices=report_rows())


@app.route("/reports/csv")
@login_required
def report_csv():
    columns = ["asset_code", "name", "category_name", "brand", "model", "serial_number", "location", "status"]
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(["รหัส", "ชื่ออุปกรณ์", "ประเภท", "ยี่ห้อ", "รุ่น", "Serial Number", "สถานที่", "สถานะ"])
    for row in report_rows():
        writer.writerow([row[c] for c in columns])
    data = io.BytesIO(("\ufeff" + text.getvalue()).encode("utf-8"))  # BOM ให้ Excel อ่านภาษาไทยได้
    return send_file(data, mimetype="text/csv", as_attachment=True, download_name="asset_report.csv")


@app.route("/reports/pdf")
@login_required
def report_pdf():
    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=landscape(A4))
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(40, 550, "IT ASSET INVENTORY REPORT")
    pdf.setFont("Helvetica", 9)

    # (หัวตาราง, คอลัมน์, ตำแหน่ง x, ความยาวสูงสุด)
    columns = [("Asset Code", "asset_code", 40, 20), ("Device Name", "name", 150, 38),
               ("Location", "location", 400, 38), ("Status", "status", 650, 15)]
    y = 515
    for title, _, x, _ in columns:
        pdf.drawString(x, y, title)
    y -= 18
    for row in report_rows():
        if y < 40:
            pdf.showPage()
            y = 550
        for _, key, x, limit in columns:
            pdf.drawString(x, y, str(row[key] or "")[:limit])
        y -= 16
    pdf.save()
    output.seek(0)
    return send_file(output, mimetype="application/pdf", as_attachment=True, download_name="asset_report.pdf")


# ---------------------------------------------------------------- จัดการผู้ใช้ (Admin)
@app.route("/users", methods=["GET", "POST"])
@login_required
@admin_required
def users():
    if request.method == "POST":
        f = request.form
        role = f.get("role") if f.get("role") in ("admin", "staff") else "staff"
        username = f.get("username", "").strip()
        full_name = f.get("full_name", "").strip()
        password = f.get("password", "")
        if not username or not full_name or len(password) < 8:
            flash("กรอกข้อมูลให้ครบ และรหัสผ่านต้องมีอย่างน้อย 8 ตัวอักษร", "danger")
        else:
            try:
                execute("INSERT INTO users(username,password_hash,full_name,role) VALUES (%s,%s,%s,%s)",
                        (username, generate_password_hash(password), full_name, role))
                flash("เพิ่มผู้ใช้แล้ว", "success")
            except Exception:
                flash("เพิ่มไม่ได้: ชื่อผู้ใช้อาจซ้ำ", "danger")
    return render_template("users.html",
                           users=query("SELECT id,username,full_name,role,created_at FROM users ORDER BY id"))


# ---------------------------------------------------------------- หน้า error
@app.errorhandler(403)
def forbidden(e):
    return render_template("error.html", code=403, message="คุณไม่มีสิทธิ์เข้าถึงหน้านี้"), 403


@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", code=404, message="ไม่พบข้อมูลที่ต้องการ"), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
