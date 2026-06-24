# =============================================================================
# SECTION 1: IMPORTS
# -----------------------------------------------------------------------------
# Flask        — core web framework for routing and request handling
# SQLAlchemy   — ORM (Object Relational Mapper) to interact with SQLite
# Flask-Login  — manages user sessions (login, logout, remember me)
# Werkzeug     — provides password hashing utilities for secure storage
# os           — used to build the absolute path for the SQLite database file
# datetime     — used to timestamp expense records
# =============================================================================

import os
from datetime import datetime

from flask import (
    Flask, render_template, redirect,
    url_for, request, flash, jsonify
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin,
    login_user, logout_user,
    login_required, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash
import json
import os
import requests


# =============================================================================
# SECTION 2: FLASK APP INITIALISATION
# -----------------------------------------------------------------------------
# Creates the Flask application instance.
# __name__ tells Flask where to find resources (templates, static files).
# =============================================================================

app = Flask(__name__)


# =============================================================================
# SECTION 3: CONFIGURATION
# -----------------------------------------------------------------------------
# SECRET_KEY   — signs session cookies; keep this secret in production
#                (load from environment variable in real deployments).
# SQLALCHEMY_DATABASE_URI
#              — points SQLAlchemy to a local SQLite file called
#                "expense_advisor.db" stored in the same directory as app.py.
# SQLALCHEMY_TRACK_MODIFICATIONS
#              — disabled to suppress a deprecation warning and save memory.
# =============================================================================

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-me-in-production")
app.config["SQLALCHEMY_DATABASE_URI"] = (
    "sqlite:///" + os.path.join(BASE_DIR, "expense_advisor.db")
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False


# =============================================================================
# SECTION 4: SQLAlchemy INITIALISATION
# -----------------------------------------------------------------------------
# db is the central SQLAlchemy object that connects Flask to the database.
# All models (tables) are defined as subclasses of db.Model.
# =============================================================================

db = SQLAlchemy(app)


# =============================================================================
# SECTION 5: FLASK-LOGIN INITIALISATION
# -----------------------------------------------------------------------------
# LoginManager handles the user session lifecycle.
# login_view   — the endpoint name Flask-Login redirects to when an
#                unauthenticated user tries to access a @login_required route.
# login_message_category — Bootstrap alert class for the flash message.
# =============================================================================

login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message_category = "warning"


# =============================================================================
# SECTION 6: DATABASE MODELS
# -----------------------------------------------------------------------------
# User    — stores registered accounts. Inherits UserMixin so Flask-Login can
#           call .is_authenticated, .is_active, .get_id() automatically.
# Expense — stores individual expense entries linked to a user via
#           a foreign key (user_id).
# =============================================================================

class User(UserMixin, db.Model):
    """Represents a registered user account."""

    __tablename__ = "users"

    id            = db.Column(db.Integer, primary_key=True)
    username      = db.Column(db.String(80),  unique=True, nullable=False)
    email         = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)

    # One user → many expenses (back_populates ties the two sides together)
    expenses = db.relationship("Expense", back_populates="owner",
                               cascade="all, delete-orphan")

    def set_password(self, password: str) -> None:
        """Hash and store the password (never store plaintext)."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Return True if the supplied password matches the stored hash."""
        return check_password_hash(self.password_hash, password)

    def __repr__(self) -> str:
        return f"<User {self.username}>"


class Expense(db.Model):
    """Represents a single expense record belonging to a user."""

    __tablename__ = "expenses"

    id          = db.Column(db.Integer, primary_key=True)
    title       = db.Column(db.String(120), nullable=False)
    amount      = db.Column(db.Float,       nullable=False)
    category    = db.Column(db.String(60),  nullable=False, default="General")
    date        = db.Column(db.DateTime,    nullable=False, default=datetime.utcnow)
    description = db.Column(db.Text,        nullable=True)

    # Foreign key linking each expense to its owner
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    owner   = db.relationship("User", back_populates="expenses")

    def __repr__(self) -> str:
        return f"<Expense {self.title} ${self.amount}>"


# =============================================================================
# SECTION 7: USER LOADER CALLBACK
# -----------------------------------------------------------------------------
# Flask-Login calls this function on every request to reload the logged-in
# user object from the session cookie. It must return the User instance
# matching the stored user id, or None if not found.
# =============================================================================

@login_manager.user_loader
def load_user(user_id: str):
    return User.query.get(int(user_id))


# =============================================================================
# SECTION 8: HOME ROUTE  ("/")
# -----------------------------------------------------------------------------
# Public landing page. If the user is already logged in they are redirected
# straight to their dashboard to avoid showing the marketing page again.
# =============================================================================

@app.route("/")
def home():
    """
    GET /
    Renders the public home / landing page.
    Redirects authenticated users directly to the dashboard.
    """
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    return render_template("home.html", title="Welcome")


# =============================================================================
# SECTION 9: REGISTER ROUTE  ("/register")
# -----------------------------------------------------------------------------
# Handles new account creation.
# GET  — displays the registration form.
# POST — validates input, checks for duplicate username/email,
#        hashes the password, saves the new User, then redirects to login.
# =============================================================================

@app.route("/register", methods=["GET", "POST"])
def register():
    """
    GET  /register  → render registration form
    POST /register  → create new user account
    """
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username  = request.form.get("username",  "").strip()
        email     = request.form.get("email",     "").strip().lower()
        password  = request.form.get("password",  "")
        password2 = request.form.get("password2", "")

        # ── Basic validation ──────────────────────────────────────────────
        if not username or not email or not password:
            flash("All fields are required.", "danger")
            return render_template("register.html", title="Register")

        if password != password2:
            flash("Passwords do not match.", "danger")
            return render_template("register.html", title="Register")

        if User.query.filter_by(username=username).first():
            flash("Username already taken.", "danger")
            return render_template("register.html", title="Register")

        if User.query.filter_by(email=email).first():
            flash("Email already registered.", "danger")
            return render_template("register.html", title="Register")

        # ── Create and persist the new user ───────────────────────────────
        new_user = User(username=username, email=email)
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()

        flash("Account created! Please log in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html", title="Register")


# =============================================================================
# SECTION 10: LOGIN ROUTE  ("/login")
# -----------------------------------------------------------------------------
# Handles user authentication.
# GET  — displays the login form.
# POST — looks up the user by email, verifies the password hash,
#        calls login_user() to start the session, then redirects to dashboard.
#        The "remember me" checkbox extends the session beyond the browser close.
# =============================================================================

@app.route("/login", methods=["GET", "POST"])
def login():
    """
    GET  /login  → render login form
    POST /login  → authenticate user and start session
    """
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email    = request.form.get("email",    "").strip().lower()
        password = request.form.get("password", "")
        remember = bool(request.form.get("remember"))

        user = User.query.filter_by(email=email).first()

        if user is None or not user.check_password(password):
            flash("Invalid email or password.", "danger")
            return render_template("login.html", title="Login")

        # Start the authenticated session
        login_user(user, remember=remember)
        flash(f"Welcome back, {user.username}!", "success")

        # Redirect to the page the user originally wanted (if any)
        next_page = request.args.get("next")
        return redirect(next_page or url_for("dashboard"))

    return render_template("login.html", title="Login")


# =============================================================================
# SECTION 11: LOGOUT ROUTE  ("/logout")
# -----------------------------------------------------------------------------
# Clears the user session and redirects to the home page.
# @login_required ensures only logged-in users can call this endpoint.
# =============================================================================

@app.route("/logout")
@login_required
def logout():
    """
    GET /logout
    Ends the current user session and redirects to home.
    """
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))


# =============================================================================
# SECTION 12: DASHBOARD ROUTE  ("/dashboard")
# -----------------------------------------------------------------------------
# The main authenticated view.
# @login_required protects this route — unauthenticated visitors are sent to
# the login page automatically by Flask-Login.
#
# Computes a basic summary for the current user:
#   • total_spent   — sum of all expense amounts
#   • by_category   — spending grouped by category (for a pie / bar chart)
#   • recent        — last 5 expenses for a quick-view table
# =============================================================================

@app.route("/dashboard")
@login_required
def dashboard():
    """
    GET /dashboard
    Renders the personal finance dashboard for the logged-in user.
    Passes expense summary data to the template for visualisation.
    """
    expenses = (
        Expense.query
        .filter_by(user_id=current_user.id)
        .order_by(Expense.date.desc())
        .all()
    )

    # ── Aggregate metrics ─────────────────────────────────────────────────
    total_spent = sum(e.amount for e in expenses)

    by_category: dict[str, float] = {}
    for expense in expenses:
        by_category[expense.category] = (
            by_category.get(expense.category, 0.0) + expense.amount
        )

    recent_expenses = expenses[:5]

    return render_template(
        "dashboard.html",
        title         = "Dashboard",
        expenses      = expenses,
        total_spent   = total_spent,
        by_category   = by_category,
        recent        = recent_expenses,
    )


def gemini_response_text(result: dict) -> str:
    """Extract the text payload from Gemini's JSON response."""
    if not isinstance(result, dict):
        return str(result)

    if "candidates" in result and isinstance(result["candidates"], list):
        candidate = result["candidates"][0]
        if isinstance(candidate, dict) and "content" in candidate:
            contents = candidate["content"]
            if isinstance(contents, list) and contents:
                text_item = contents[0]
                return text_item.get("text", "") if isinstance(text_item, dict) else str(text_item)
        return str(candidate)

    if "output" in result and isinstance(result["output"], list):
        output_item = result["output"][0]
        if isinstance(output_item, dict) and "content" in output_item:
            content_piece = output_item["content"][0]
            return content_piece.get("text", "") if isinstance(content_piece, dict) else str(content_piece)

    return json.dumps(result)


def call_gemini(prompt: str, api_key: str) -> str:
    """Send a prompt to Gemini 2.5 Flash and return the assistant text."""
    endpoint = "https://gemini.googleapis.com/v1/models/gemini-2.5-flash:generateText"
    payload = {
        "prompt": {"text": prompt},
        "temperature": 0.3,
        "topP": 0.9,
        "maxOutputTokens": 512
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    response = requests.post(endpoint, json=payload, headers=headers, timeout=30)
    response.raise_for_status()
    return gemini_response_text(response.json())


def build_expense_prompt(expenses: list[Expense]) -> str:
    """Build a structured prompt from SQLite expense entries."""
    lines = [
        f"- {expense.category}: ${expense.amount:.2f} on {expense.date.strftime('%Y-%m-%d')} ({expense.title})"
        for expense in expenses
    ]
    summary = (
        f"User has {len(expenses)} expense records. "
        f"Total spend is ${sum(e.amount for e in expenses):.2f}. "
        f"Expense categories include {', '.join(sorted({e.category for e in expenses}))}."
    )
    return (
        "You are a precise finance analyst. Analyze the user's expense records and return a JSON object with these keys: "
        "Spending Analysis, Saving Tips, Budget Suggestions, Financial Score. "
        "The Financial Score should be a number between 0 and 100. "
        "Do not include any HTML. "
        "Respond only with valid JSON. "
        f"Expense summary: {summary}\nRecords:\n" + "\n".join(lines)
    )


@app.route("/generate-report", methods=["GET", "POST"])
@login_required
def generate_report():
    """API endpoint that generates a Gemini-backed financial report from SQLite expenses."""
    api_key = os.environ.get("GEMINI_API_KEY") or request.headers.get("X-Gemini-Key")
    if not api_key:
        return jsonify({"error": "Gemini API key is required via GEMINI_API_KEY or X-Gemini-Key header."}), 401

    expenses = Expense.query.filter_by(user_id=current_user.id).order_by(Expense.date.asc()).all()
    if not expenses:
        return jsonify({"error": "No expense records found for the current user."}), 404

    prompt = build_expense_prompt(expenses)
    try:
        raw_text = call_gemini(prompt, api_key)
        parsed = None
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError:
            # Attempt to extract JSON object from text if model returned surrounding text.
            start = raw_text.find("{")
            end = raw_text.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    parsed = json.loads(raw_text[start:end+1])
                except json.JSONDecodeError:
                    parsed = None

        if isinstance(parsed, dict):
            return jsonify({
                "spending_analysis": parsed.get("Spending Analysis") or parsed.get("spending_analysis") or parsed.get("analysis") or "",
                "saving_tips": parsed.get("Saving Tips") or parsed.get("saving_tips") or parsed.get("tips") or "",
                "budget_suggestions": parsed.get("Budget Suggestions") or parsed.get("budget_suggestions") or parsed.get("suggestions") or "",
                "financial_score": parsed.get("Financial Score") or parsed.get("financial_score") or parsed.get("score") or ""
            })

        return jsonify({
            "spending_analysis": raw_text,
            "saving_tips": "",
            "budget_suggestions": "",
            "financial_score": "",
            "raw_response": raw_text
        })
    except requests.RequestException as exc:
        return jsonify({"error": "Gemini API request failed.", "details": str(exc)}), 502


# =============================================================================
# SECTION 13: DATABASE CREATION & APP ENTRY POINT
# -----------------------------------------------------------------------------
# db.create_all() creates all tables defined by the models above if they do
# not already exist. This runs inside an application context so SQLAlchemy
# can resolve the db connection.
#
# Running  `python app.py`  starts Flask's built-in development server.
# debug=True enables auto-reload on code changes and shows detailed error pages.
# ⚠  Never run debug=True in production.
# =============================================================================

with app.app_context():
    db.create_all()

if __name__ == "__main__":
    app.run(debug=True)
