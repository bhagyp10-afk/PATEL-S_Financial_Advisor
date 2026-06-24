# routes.py

from flask import Blueprint, render_template, redirect, url_for, request, session, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date
from functools import wraps
import anthropic

from models import db, User, Income, Expense

main = Blueprint('main', __name__)


# ─── Auth decorator ───────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login to continue.', 'warning')
            return redirect(url_for('main.login'))
        return f(*args, **kwargs)
    return decorated


# ─── Home ─────────────────────────────────────────────────────────────────────

@main.route('/')
def home():
    if 'user_id' in session:
        return redirect(url_for('main.dashboard'))
    return render_template('home.html')


# ─── Register ─────────────────────────────────────────────────────────────────

@main.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name     = request.form.get('name', '').strip()
        email    = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not name or not email or not password:
            flash('All fields are required.', 'danger')
            return render_template('register.html')

        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'danger')
            return render_template('register.html')

        user = User(
            name          = name,
            email         = email,
            password_hash = generate_password_hash(password)
        )
        db.session.add(user)
        db.session.commit()
        flash('Account created! Please login.', 'success')
        return redirect(url_for('main.login'))

    return render_template('register.html')


# ─── Login ────────────────────────────────────────────────────────────────────

@main.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email    = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        user = User.query.filter_by(email=email).first()

        if not user or not check_password_hash(user.password_hash, password):
            flash('Invalid email or password.', 'danger')
            return render_template('login.html')

        session['user_id'] = user.id
        session['user_name'] = user.name
        flash(f'Welcome back, {user.name}!', 'success')
        return redirect(url_for('main.dashboard'))

    return render_template('login.html')


# ─── Logout ───────────────────────────────────────────────────────────────────

@main.route('/logout')
@login_required
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('main.home'))


# ─── Dashboard ────────────────────────────────────────────────────────────────

@main.route('/dashboard')
@login_required
def dashboard():
    user_id = session['user_id']

    incomes  = Income.query.filter_by(user_id=user_id).all()
    expenses = Expense.query.filter_by(user_id=user_id).all()

    total_income  = sum(i.amount for i in incomes)
    total_expense = sum(e.amount for e in expenses)
    balance       = total_income - total_expense
    savings_rate  = round((balance / total_income * 100), 1) if total_income > 0 else 0

    # Category breakdown for charts
    categories = {}
    for e in expenses:
        categories[e.category] = categories.get(e.category, 0) + e.amount

    return render_template('dashboard.html',
        total_income  = total_income,
        total_expense = total_expense,
        balance       = balance,
        savings_rate  = savings_rate,
        categories    = categories,
        incomes       = incomes,
        expenses      = expenses
    )


# ─── Income ───────────────────────────────────────────────────────────────────

@main.route('/income', methods=['GET', 'POST'])
@login_required
def income():
    user_id = session['user_id']

    if request.method == 'POST':
        source = request.form.get('source', '').strip()
        amount = request.form.get('amount', 0)
        itype  = request.form.get('type', 'monthly')
        idate  = request.form.get('date', date.today().isoformat())

        if not source or not amount:
            flash('Source and amount are required.', 'danger')
            return redirect(url_for('main.income'))

        new_income = Income(
            user_id = user_id,
            source  = source,
            amount  = float(amount),
            type    = itype,
            date    = datetime.strptime(idate, '%Y-%m-%d').date()
        )
        db.session.add(new_income)
        db.session.commit()
        flash('Income added successfully.', 'success')
        return redirect(url_for('main.income'))

    incomes      = Income.query.filter_by(user_id=user_id).order_by(Income.date.desc()).all()
    total_income = sum(i.amount for i in incomes)
    return render_template('income.html', incomes=incomes, total_income=total_income)


@main.route('/income/delete/<int:income_id>')
@login_required
def delete_income(income_id):
    income = Income.query.filter_by(id=income_id, user_id=session['user_id']).first_or_404()
    db.session.delete(income)
    db.session.commit()
    flash('Income deleted.', 'info')
    return redirect(url_for('main.income'))


# ─── Expenses ─────────────────────────────────────────────────────────────────

@main.route('/expenses', methods=['GET', 'POST'])
@login_required
def expenses():
    user_id = session['user_id']

    if request.method == 'POST':
        description = request.form.get('description', '').strip()
        amount      = request.form.get('amount', 0)
        category    = request.form.get('category', 'Other')
        edate       = request.form.get('date', date.today().isoformat())

        if not description or not amount:
            flash('Description and amount are required.', 'danger')
            return redirect(url_for('main.expenses'))

        new_expense = Expense(
            user_id     = user_id,
            description = description,
            amount      = float(amount),
            category    = category,
            date        = datetime.strptime(edate, '%Y-%m-%d').date()
        )
        db.session.add(new_expense)
        db.session.commit()
        flash('Expense added successfully.', 'success')
        return redirect(url_for('main.expenses'))

    expenses      = Expense.query.filter_by(user_id=user_id).order_by(Expense.date.desc()).all()
    total_expense = sum(e.amount for e in expenses)
    return render_template('expenses.html', expenses=expenses, total_expense=total_expense)


@main.route('/expenses/delete/<int:expense_id>')
@login_required
def delete_expense(expense_id):
    expense = Expense.query.filter_by(id=expense_id, user_id=session['user_id']).first_or_404()
    db.session.delete(expense)
    db.session.commit()
    flash('Expense deleted.', 'info')
    return redirect(url_for('main.expenses'))


# ─── AI Report ────────────────────────────────────────────────────────────────

@main.route('/ai-report')
@login_required
def ai_report():
    return render_template('ai_report.html')


@main.route('/ai-report/generate', methods=['POST'])
@login_required
def generate_ai_report():
    user_id = session['user_id']

    incomes  = Income.query.filter_by(user_id=user_id).all()
    expenses = Expense.query.filter_by(user_id=user_id).all()

    total_income  = sum(i.amount for i in incomes)
    total_expense = sum(e.amount for e in expenses)
    balance       = total_income - total_expense
    savings_rate  = round((balance / total_income * 100), 1) if total_income > 0 else 0

    categories = {}
    for e in expenses:
        categories[e.category] = categories.get(e.category, 0) + e.amount

    income_list  = '\n'.join([f"- {i.source} ({i.type}): ₹{i.amount}" for i in incomes])
    expense_list = '\n'.join([f"- {e.date} | {e.description} | {e.category} | ₹{e.amount}" for e in expenses[-20:]])
    cat_summary  = '\n'.join([f"- {cat}: ₹{amt}" for cat, amt in categories.items()])

    prompt = f"""You are a professional financial advisor in India. Analyze this user's financial data and generate a detailed report.

FINANCIAL SUMMARY:
- Total Income : ₹{total_income}
- Total Expenses: ₹{total_expense}
- Net Balance  : ₹{balance}
- Savings Rate : {savings_rate}%

INCOME STREAMS:
{income_list}

SPENDING BY CATEGORY:
{cat_summary}

RECENT TRANSACTIONS (last 20):
{expense_list}

Generate a structured financial report with:
1. Overall financial health verdict (Excellent / Good / Needs Attention / Critical)
2. Top 3 wasteful spending patterns with specific rupee amounts
3. Four actionable budget optimization tips with target savings amounts
4. Investment suggestion based on current savings
5. A monthly savings goal in ₹

Be specific, friendly, and use Indian rupees throughout. Keep it under 300 words."""

    try:
        client   = anthropic.Anthropic()
        message  = client.messages.create(
            model      = "claude-opus-4-6",
            max_tokens = 1024,
            messages   = [{"role": "user", "content": prompt}]
        )
        report = message.content[0].text
        return jsonify({'success': True, 'report': report})

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500