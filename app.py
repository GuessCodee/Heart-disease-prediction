import joblib
import pandas as pd
from flask import Flask, request, jsonify, render_template, redirect, url_for, session
from flask_cors import CORS
import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import datetime

app = Flask(__name__)
CORS(app)
app.secret_key = "supersecretkey"

import os
import mysql.connector

def get_db():
    return mysql.connector.connect(
        host=os.getenv("MYSQLHOST"),
        user=os.getenv("MYSQLUSER"),
        password=os.getenv("MYSQLPASSWORD"),
        database=os.getenv("MYSQLDATABASE"),
        port=int(os.getenv("MYSQLPORT"))
    )


model = joblib.load("models/heart_model.pkl")
scaler = joblib.load("models/scaler.pkl")


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        if not username or not password:
            return render_template("register.html", error="All fields are required")

        conn = get_db()
        cur = conn.cursor()

        cur.execute("SELECT id FROM users WHERE username=%s", (username,))
        exists = cur.fetchone()

        if exists:
            cur.close()
            conn.close()
            return render_template("register.html", error="Username already exists")

        hashed = generate_password_hash(password)
        cur.execute(
            "INSERT INTO users (username, password_hash) VALUES (%s, %s)",
            (username, hashed)
        )
        conn.commit()

        cur.close()
        conn.close()

        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        conn = get_db()
        cur = conn.cursor()

        cur.execute("SELECT id, username, password_hash FROM users WHERE username=%s", (username,))
        user = cur.fetchone()

        cur.close()
        conn.close()

        if not user:
            return render_template("login.html", error="User not found")

        user_id, user_name, password_hash = user

        if not check_password_hash(password_hash, password):
            return render_template("login.html", error="Incorrect password")

        session["user_id"] = user_id
        session["username"] = user_name
        return redirect(url_for("index"))

    return render_template("login.html")


# ---------------- LOGOUT ----------------
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------- HOME PAGE ----------------
@app.route("/")
@login_required
def index():
    return render_template("index.html", username=session["username"])


# ---------------- PREDICT ----------------
@app.route("/predict", methods=["POST"])
@login_required
def predict():
    data = request.get_json()

    try:
        values = [
            int(data["age"]),
            1 if data["gender"].lower() == "male" else 0,
            float(data["height"]),
            float(data["weight"]),
            float(data["systolic_bp"]),
            float(data["diastolic_bp"]),
            ["Normal", "Above Normal", "Well Above Normal"].index(data["cholesterol"]) + 1,
            ["Normal", "Above Normal", "Well Above Normal"].index(data["gluc"]) + 1,
            1 if data["smoke"].lower() == "yes" else 0,
            1 if data["alco"].lower() == "yes" else 0,
            1 if data["active"].lower() == "yes" else 0
        ]

        scaled = scaler.transform([values])
        prediction = model.predict(scaled)[0]

        result = "⚠️ Risk of Heart Disease" if prediction == 1 else "✅ No Risk Detected"

        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO predictions
            (age, gender, height, weight, ap_hi, ap_lo, cholesterol, gluc, smoke, alco, active,
             prediction, created_at, user_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (*values, result, datetime.datetime.now(), session["user_id"]))

        conn.commit()
        cur.close()
        conn.close()

        return jsonify({"prediction": result})

    except Exception as e:
        return jsonify({"error": str(e)})


# ---------------- HISTORY ----------------
@app.route("/history")
@login_required
def history():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT * FROM predictions WHERE user_id=%s ORDER BY id DESC", (session["user_id"],))
    rows = cur.fetchall()
    columns = [desc[0] for desc in cur.description]

    records = [dict(zip(columns, row)) for row in rows]

    cur.close()
    conn.close()

    return render_template("history.html", records=records, username=session["username"])


# ---------------- HEALTH CHECK ----------------
@app.route("/ping")
def ping():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(debug=True)
