from functools import wraps
from flask import redirect, url_for, flash, session
from app.models import User

def login_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            flash("You must log in first.", "warning")
            return redirect(url_for('auth.login'))
        return func(*args, **kwargs)
    return wrapper


def admin_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        user_id = session.get('user_id')
        if not user_id:
            flash("Please log in first.", "warning")
            return redirect(url_for('auth.login'))

        user = User.query.get(user_id)
        if not user or user.role != 'admin':
            flash("You do not have permission to access this page.", "danger")
            return redirect(url_for('auth.login'))

        return func(*args, **kwargs)
    return wrapper
