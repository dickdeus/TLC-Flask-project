from flask import Flask
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFProtect
from .extensions import db, login_manager
from .models import User, Program
from .routes.auth import auth_bp
from .routes.super_admin import super_admin_bp
from .routes.admin import admin_bp
from .routes.lecturer import lecturer_bp
from .routes.student import student_bp
from .routes.dashboard import dashboard_bp
from .routes.program import program_bp
from .routes.subject import subject_bp
from .routes.payment import payment_bp
from app.utils.helpers import format_currency
from sqlalchemy.exc import OperationalError, ProgrammingError
from werkzeug.security import generate_password_hash
import sys
from .models import User, Program, Student  # add Student
from .routes.expenses import expenses_bp
from datetime import datetime


def create_app():
    app = Flask(__name__)
    
    @app.context_processor

    def inject_datetime():
        return dict(datetime=datetime)

    app.config.from_object('config.Config')

    # Initialize CSRF protection after config is loaded
    csrf = CSRFProtect(app)

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'

    # Initialize migrations
    migrate = Migrate(app, db)

    app.jinja_env.filters['format_currency'] = format_currency

    # Safely create default Super Admin account
    with app.app_context():
        try:
            # if not User.query.filter_by(role='super_admin').first():
            #     super_admin = User(
            #         username='superadmin',
            #         email='superadmin@tlc.ac.tz',
            #         password_hash=generate_password_hash('Admin@123'),
            #         role='super_admin',
            #     )
            #     db.session.add(super_admin)
            #     db.session.commit()
                print("✅ Default Super Admin created! (username: superadmin, password: Admin@123)")
        except (OperationalError, ProgrammingError):
            print("⚠️ Database tables not ready yet. Run migrations first.")

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    # Fixed indentation here
    def generate_student_id():
        last_student = Student.query.order_by(Student.id.desc()).first()
        next_number = (last_student.id + 1) if last_student else 1
        return f"S{next_number:04d}"  # e.g., S0001, S0002, ...

    @app.context_processor
    def inject_programs():
        try:
            programs = Program.query.all()
        except:
            programs = []
        return dict(programs=programs)

    # Register Blueprints
    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(super_admin_bp, url_prefix='/super_admin')
    app.register_blueprint(admin_bp, url_prefix='/admin')
    app.register_blueprint(lecturer_bp, url_prefix='/lecturer')
    app.register_blueprint(student_bp, url_prefix='/student')
    app.register_blueprint(program_bp, url_prefix='/program')
    app.register_blueprint(subject_bp)
    app.register_blueprint(payment_bp, url_prefix='/payment')
    app.register_blueprint(expenses_bp, url_prefix='/expenses')

    @app.after_request
    def add_no_cache_headers(response):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
        return response


    return app
