from flask import Flask, render_template, request, redirect, url_for, session, jsonify
import sqlite3
import os
import re
from PyPDF2 import PdfReader
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "placement_secret_key"

UPLOAD_FOLDER = "static/uploads"
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

# ---------------- DATABASE ---------------- #

def get_db():
    conn = sqlite3.connect("placement.db", timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS student(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        email TEXT UNIQUE,
        department TEXT,
        cgpa REAL,
        password TEXT,
        resume TEXT
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS company(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        email TEXT UNIQUE,
        password TEXT
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS job(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        company_id INTEGER,
        title TEXT,
        department TEXT,
        min_cgpa REAL
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS application(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER,
        job_id INTEGER
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS admin(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE,
        password TEXT
    )
    """)

    cur.execute("SELECT * FROM admin WHERE username='admin'")
    if not cur.fetchone():
        cur.execute("INSERT INTO admin(username,password) VALUES('admin','admin123')")

    conn.commit()
    conn.close()

init_db()

# ---------------- HOME ---------------- #

@app.route("/")
def home():
    return render_template("index.html")

# ---------------- STUDENT REGISTER ---------------- #

# ---------------- STUDENT REGISTER ---------------- #

@app.route("/student_register", methods=["GET", "POST"])
def student_register():
    if request.method == "POST":

        try:
            name = request.form.get("name")
            email = request.form.get("email")
            dept = request.form.get("department")
            cgpa = request.form.get("cgpa")
            password = request.form.get("password")

            pattern = r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[@$!%*?&]).{6,}$'

            if not re.match(pattern, password):
                return jsonify({
                    "status": "error",
                    "message": "Password must contain Capital, Small, Number and Special character!"
                })

            hashed_password = generate_password_hash(password)
            resume = request.files.get("resume")

            # ---------------- VALIDATION ---------------- #

            if not name or not email or not dept or not cgpa or not password:
                return jsonify({"status": "error", "message": "All fields required!"})

            if not resume or resume.filename == "":
                return jsonify({"status": "error", "message": "Please upload resume!"})

            if not resume.filename.lower().endswith(".pdf"):
                return jsonify({"status": "error", "message": "Only PDF resume allowed!"})

            # ---------------- RESUME NAME CHECK ---------------- #

            try:
                reader = PdfReader(resume)
                text = ""

                for page in reader.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text += page_text

                if name.lower() not in text.lower():
                    return jsonify({
                        "status": "error",
                        "message": "Resume does not contain your name!"
                    })
                
                # Email check
                if email.lower() not in text.lower():
                    return jsonify({
                        "status": "error",
                        "message": "Resume does not contain your email ID!"
                    })
            except Exception:
                return jsonify({
                    "status": "error",
                    "message": "Error reading PDF!"
                })

            # ---------------- SAVE FILE ---------------- #

            resume.seek(0)
            filename = secure_filename(resume.filename)
            save_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
            resume.save(save_path)

            # ---------------- INSERT DATABASE ---------------- #

            conn = get_db()
            cur = conn.cursor()

            cur.execute("""
                INSERT INTO student(name,email,department,cgpa,password,resume)
                VALUES(?,?,?,?,?,?)
            """, (name, email, dept, cgpa, hashed_password, filename))

            conn.commit()
            conn.close()

            return jsonify({"status": "success"})

        except sqlite3.IntegrityError:
            return jsonify({
                "status": "error",
                "message": "Email already registered!"
            })

        except Exception:
            return jsonify({
                "status": "error",
                "message": "Server Error!"
            })

    return render_template("student_register.html")
# ---------------- STUDENT LOGIN ---------------- #

@app.route("/student_login", methods=["GET","POST"])
def student_login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT * FROM student WHERE email=?", (email,))
        student = cur.fetchone()

        if student and check_password_hash(student["password"], password):
            session["student_id"] = student["id"]
            return jsonify({"status":"success"})
        else:
            return jsonify({"status":"error"})
            conn.close()

        if student:
            session["student_id"] = student["id"]
            return jsonify({"status":"success"})
        else:
            return jsonify({"status":"error"})

    return render_template("student_login.html")

# ---------------- STUDENT DASHBOARD ---------------- #

@app.route("/student_dashboard")
def student_dashboard():
    if "student_id" not in session:
        return redirect(url_for("student_login"))

    sid = session["student_id"]

    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT * FROM student WHERE id=?", (sid,))
    student = cur.fetchone()

    cur.execute("""
    SELECT job.id,
       job.title,
       job.department,
       job.min_cgpa,
       company.name AS company_name,
       company.email AS company_email
    FROM job
    JOIN company ON job.company_id = company.id
    WHERE job.department=? AND job.min_cgpa<=?
    """,(student["department"],student["cgpa"]))

    eligible_jobs = cur.fetchall()

    cur.execute("SELECT job_id FROM application WHERE student_id=?", (sid,))
    applied = cur.fetchall()
    applied_jobs = [row["job_id"] for row in applied]

    conn.close()

    return render_template("student_dashboard.html",
                           student=student,
                           eligible_jobs=eligible_jobs,
                           applied_jobs=applied_jobs)
@app.route("/delete_student/<int:student_id>")
def delete_student(student_id):

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    conn = get_db()
    cur = conn.cursor()

    # delete applications first
    cur.execute("DELETE FROM application WHERE student_id=?", (student_id,))

    # delete student
    cur.execute("DELETE FROM student WHERE id=?", (student_id,))

    conn.commit()

    # reset ID sequence
    cur.execute("DELETE FROM sqlite_sequence WHERE name='student'")

    conn.commit()
    conn.close()

    return redirect(url_for("admin_dashboard"))

@app.route("/delete_company/<int:company_id>")
def delete_company(company_id):

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    conn = get_db()
    cur = conn.cursor()

    # delete company jobs
    cur.execute("DELETE FROM job WHERE company_id=?", (company_id,))

    # delete company
    cur.execute("DELETE FROM company WHERE id=?", (company_id,))

    conn.commit()

    # reset id
    cur.execute("DELETE FROM sqlite_sequence WHERE name='company'")

    conn.commit()
    conn.close()

    return redirect(url_for("admin_dashboard"))

@app.route("/apply/<int:job_id>")
def apply(job_id):
    if "student_id" not in session:
        return redirect(url_for("student_login"))

    sid = session["student_id"]

    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT * FROM application WHERE student_id=? AND job_id=?",
                (sid,job_id))
    if not cur.fetchone():
        cur.execute("INSERT INTO application(student_id,job_id) VALUES(?,?)",
                    (sid,job_id))
        conn.commit()

    conn.close()
    return redirect(url_for("student_dashboard"))


# ---------------- COMPANY REGISTER ---------------#
@app.route("/company_register", methods=["GET", "POST"])
def company_register():

    if request.method == "POST":

        name = request.form["name"]
        email = request.form["email"]
        password = request.form["password"]

        # PASSWORD VALIDATION
        pattern = r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[@$!%*?&]).{6,}$'

        if not re.match(pattern, password):
            return jsonify({
                "status": "error",
                "message": "Password must contain Capital, Small, Number and Special Character!"
            })

        try:
            conn = get_db()
            cur = conn.cursor()

            cur.execute(
                "INSERT INTO company(name,email,password) VALUES(?,?,?)",
                (name, email, password)
            )

            conn.commit()
            conn.close()

            return jsonify({"status": "success"})

        except:
            return jsonify({"status": "error"})

    # ✅ THIS LINE IS MUST (GET request)
    return render_template("company_register.html")
# ---------------- COMPANY LOGIN ---------------- #
@app.route("/company_login", methods=["GET", "POST"])
def company_login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM company WHERE email=? AND password=?",
            (email, password)
        )
        company = cur.fetchone()
        conn.close()

        if company:
            session["company_id"] = company["id"]
            return jsonify({"status": "success"})
        else:
            return jsonify({"status": "error"})

    return render_template("company_login.html")
# ---------------- COMPANY DASHBOARD ---------------- #

@app.route("/company_dashboard", methods=["GET","POST"])
def company_dashboard():
    if "company_id" not in session:
        return redirect(url_for("company_login"))

    cid = session["company_id"]

    conn = get_db()
    cur = conn.cursor()

    # POST JOB
    if request.method == "POST":
        title = request.form["title"]
        department = request.form["department"]
        min_cgpa = request.form["cgpa"]

        cur.execute("""
        INSERT INTO job(company_id,title,department,min_cgpa)
        VALUES(?,?,?,?)
        """,(cid,title,department,min_cgpa))
        conn.commit()

    # Company Jobs
    cur.execute("SELECT * FROM job WHERE company_id=?", (cid,))
    jobs = cur.fetchall()

    # Applied Students
    cur.execute("""
    SELECT student.name AS student_name,
           student.email AS student_email,
           student.resume AS resume,
           job.title AS job_title
    FROM application
    JOIN student ON application.student_id = student.id
    JOIN job ON application.job_id = job.id
    WHERE job.company_id = ?
    """, (cid,))
    applications = cur.fetchall()
    conn.close()

    return render_template("company_dashboard.html",
                           jobs=jobs,
                           applications=applications)

# ---------------- ADMIN ---------------- #

@app.route("/admin_login", methods=["GET","POST"])
def admin_login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT * FROM admin WHERE username=? AND password=?",
                    (username,password))
        admin = cur.fetchone()
        conn.close()

        if admin:
            session["admin_id"] = admin["id"]
            return jsonify({"status":"success"})
        else:
            return jsonify({"status":"error"})

    return render_template("admin_login.html")

@app.route("/admin_dashboard")
def admin_dashboard():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    conn = get_db()
    cur = conn.cursor()

    # Students
    cur.execute("SELECT * FROM student")
    students = cur.fetchall()

    # Companies
    cur.execute("SELECT * FROM company")
    companies = cur.fetchall()

    # Jobs (Posted Jobs)
    cur.execute("""
    SELECT job.id,
       job.title,
       job.department,
       job.min_cgpa,
       company.name AS company_name
    FROM job
    JOIN company ON job.company_id = company.id
    """)

    jobs = cur.fetchall()

    # Applications (Applied Students)
    cur.execute("""
    SELECT student.name,
           student.email,
           job.title,
           company.name
    FROM application
    JOIN student ON application.student_id = student.id
    JOIN job ON application.job_id = job.id
    JOIN company ON job.company_id = company.id
    """)

    applications = cur.fetchall()

    conn.close()

    return render_template(
        "admin_dashboard.html",
        students=students,
        companies=companies,
        applications=applications,
        jobs=jobs
    )
# ---------------- LOGOUT ---------------- #

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

# ---------------- RUN ---------------- #

if __name__ == "__main__":
    app.run(debug=True)