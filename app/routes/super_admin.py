from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash
from app.extensions import db
from app.models import (
    User, Admin, Lecturer, Student, LecturerSubject,
    Subject, Program, Enrollment, Result, Payment, Invoice,
    StudentRoom, Room, Hostel, ProgramSubject, FeeItem, Department, LecturerProgram,
    EducationLevel, YearOfStudy, PaymentMethod, Semester, EducationLevel, YearOfStudy
)
from decimal import Decimal
from app.utils.decorators import admin_required
from app.models import Program
from sqlalchemy import func, extract, or_
from sqlalchemy.sql import exists
from sqlalchemy.orm import joinedload
from datetime import datetime, date, timedelta
from app.models import (
    RelationshipType,
    PaymentAccount,
    AccommodationStatus,
    SettingAmount,
    StudentStatus
)

super_admin_bp = Blueprint('super_admin', __name__, template_folder='../templates/super_admin')

# --- Access Control Decorator ---
def super_admin_required(f):
    from functools import wraps
    from flask import abort
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'super_admin':
            abort(403)
        return f(*args, **kwargs)
    return decorated_function

# --- Dashboard Redirect ---
# Remove the old dashboard route and redirect to unified dashboard
@super_admin_bp.route('/dashboard')
@login_required
@super_admin_required
def dashboard():
    # Redirect to the unified dashboard
    return redirect(url_for('dashboard.dashboard'))

# --- Create New User ---
@super_admin_bp.route('/create_user', methods=['GET', 'POST'])
@login_required
@super_admin_required
def create_user():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        role = request.form['role']
        full_name = request.form.get('full_name')
        
        if User.query.filter((User.username == username) | (User.email == email)).first():
            flash("Username or Email already exists!", "danger")
            return redirect(url_for('super_admin.create_user'))
        
        new_user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
            role=role
        )
        db.session.add(new_user)
        db.session.commit()
        
        # Create specific profile based on role
        if role == 'admin':
            db.session.add(Admin(user_id=new_user.user_id, full_name=full_name))
        elif role == 'lecturer':
            db.session.add(Lecturer(user_id=new_user.user_id, full_name=full_name))
        elif role == 'student':
            db.session.add(Student(user_id=new_user.user_id, full_name=full_name))
        
        db.session.commit()
        flash(f"{role.capitalize()} account created successfully!", "success")
        return redirect(url_for('dashboard.dashboard'))  # Redirect to unified dashboard
    
    return render_template('create_user.html')

# --- Edit User ---
@super_admin_bp.route('/edit_user/<int:user_id>', methods=['GET', 'POST'])
@login_required
@super_admin_required
def edit_user(user_id):
    user = User.query.get_or_404(user_id)
    
    if request.method == 'POST':
        user.username = request.form['username']
        user.email = request.form['email']
        user.role = request.form['role']
        
        # Update password if provided
        new_password = request.form.get('password')
        if new_password:
            user.password_hash = generate_password_hash(new_password)
        
        db.session.commit()
        flash(f"User {user.username} updated successfully!", "success")
        return redirect(url_for('dashboard.dashboard'))
    
    return render_template('edit_user.html', user=user)

# --- User List (Admin & Super Admin only) ---
@super_admin_bp.route('/users')
@login_required
@super_admin_required
def user_list():
    users = User.query.filter(
        User.role.in_(['admin', 'super_admin'])
    ).order_by(User.user_id.desc()).all()

    return render_template('super_admin/user_list.html', users=users)

# --- Delete User (LINK BASED) ---
@super_admin_bp.route('/delete_user/<int:user_id>')
@login_required
@super_admin_required
def delete_user(user_id):
    user = User.query.get_or_404(user_id)

    # Prevent deleting yourself
    if user.user_id == current_user.user_id:
        flash("You cannot delete your own account!", "danger")
        return redirect(url_for('super_admin.user_list'))

    # Prevent deleting last super admin
    if user.role == 'super_admin':
        super_admin_count = User.query.filter_by(role='super_admin').count()
        if super_admin_count <= 1:
            flash("You cannot delete the last Super Admin!", "danger")
            return redirect(url_for('super_admin.user_list'))

    db.session.delete(user)
    db.session.commit()

    flash("User deleted successfully!", "success")
    return redirect(url_for('super_admin.user_list'))

# ==================== STUDENT MANAGEMENT ====================
@super_admin_bp.route('/students')
@login_required
@admin_required
def students():
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '')
    selected_program = request.args.get('program', '')
    selected_year = request.args.get('year', '')

    # EXISTS enrollment logic
    enrollment_exists = db.session.query(Enrollment.enrollment_id).filter(
        Enrollment.student_id == Student.id
    ).exists()

    # IMPORTANT: add_columns creates a TUPLE (student, is_enrolled)
    query = Student.query.add_columns(
        enrollment_exists.label('is_enrolled')
    )

    # Search filter
    if search:
        query = query.outerjoin(User, Student.user_id == User.user_id).filter(
            db.or_(
                Student.full_name.ilike(f'%{search}%'),
                Student.student_id.ilike(f'%{search}%'),
                Student.email.ilike(f'%{search}%'),
                User.email.ilike(f'%{search}%'),
                User.username.ilike(f'%{search}%')
            )
        )

    if selected_program:
        query = query.filter(Student.program_id == int(selected_program))

    if selected_year:
        query = query.filter(Student.year_of_study == int(selected_year))

    students = query.paginate(page=page, per_page=20, error_out=False)
    students_not_paginated = query.all()
    programs = Program.query.all()

    return render_template(
        'admin/students.html',
        students=students,
        students_not_paginated=students_not_paginated,
        programs=programs,
        search=search,
        selected_program=selected_program,
        selected_year=selected_year
    )

@super_admin_bp.route('/students/<string:student_id>')
@login_required
@admin_required
def student_detail(student_id):
    """View detailed student information"""
    student = Student.query.filter_by(student_id=student_id).first_or_404()
    
    # Get enrollments
    enrollments = Enrollment.query.options(joinedload(Enrollment.subject))\
                              .filter_by(student_id=student.id).all()
    
    # Get results
    results = Result.query.filter_by(student_id=student.id).join(Subject).all()
    comments = request.form.get('comments', '').strip()
    
    # Get payments
    payments = Payment.query.filter_by(student_id=student.id).order_by(
        Payment.payment_date.desc()
    ).all()
    
    # Get invoices
    invoices = Invoice.query.filter_by(student_id=student.id).all()
    
    
    # Calculate totals
    total_paid = sum(float(p.amount) for p in payments) if payments else 0.0
    total_balance = sum(float(inv.balance) for inv in invoices) if invoices else 0.0
    
    program_subjects = Subject.query.filter_by(program_id=student.program_id).all()

    # ✅ FIXED: Get room assignment using student.student_id (enrollment ID)
    room_assignment = StudentRoom.query.filter(
        StudentRoom.student_id == student.student_id,  # Use enrollment ID, not database ID
        or_(
            StudentRoom.check_out_date == None,
            StudentRoom.check_out_date == ''
        )
    ).first()
    
    # Get available rooms
    available_rooms = Room.query.filter(
        Room.occupants < Room.capacity
    ).join(Hostel).order_by(Hostel.hostel_name, Room.room_number).all()
    
    return render_template('admin/student_detail.html',
                         student=student,
                         available_rooms=available_rooms,
                         enrollments=enrollments,
                         results=results,
                         program_subjects=program_subjects, 
                         payments=payments,
                         invoices=invoices,
                         total_paid=format_currency(total_paid),
                         total_balance=format_currency(total_balance),
                         room_assignment=room_assignment)   

@super_admin_bp.route('/students/add', methods=['GET', 'POST'])
@login_required
def add_student():
    check_and_complete_students()
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        full_name = request.form.get('full_name')
        
        program_id = request.form.get('program_id')
        year_of_study = request.form.get('year_of_study')
        phone = request.form.get('phone')
        address = request.form.get('address')
        gender = request.form.get('gender')
        dob = request.form.get('dob')
        admission_date = request.form.get('admission_date')
        status = request.form.get('status', 'active')
        page = request.args.get('page', 1, type=int)
        
        # New fields
        place_of_birth = request.form.get('place_of_birth')
        nationality = request.form.get('nationality')
        level_of_education = request.form.get('level_of_education')
        
        # Parent/Guardian Information
        parent_name = request.form.get('parent_name')
        parent_phone = request.form.get('parent_phone')
        parent_relationship = request.form.get('parent_relationship')
        accommodation_status = request.form.get('accommodation_status')
        
        # Validation
        if User.query.filter_by(username=username).first():
            flash('Username already exists!', 'danger')
            programs = Program.query.all()
            relationships = RelationshipType.query.all()  # Get relationship types
            return render_template('admin/add_student.html', programs=programs, relationships=relationships, student=None)
        
        if User.query.filter_by(email=email).first():
            flash('Email already exists!', 'danger')
            programs = Program.query.all()
            relationships = RelationshipType.query.all()
            return render_template('admin/add_student.html', programs=programs, relationships=relationships, student=None)
        
        if Student.query.filter_by(email=email).first():
            flash('Student email already exists!', 'danger')
            programs = Program.query.all()
            relationships = RelationshipType.query.all()
            return render_template('admin/add_student.html', programs=programs, relationships=relationships, student=None)
        
        if not password:
            flash('Password is required!', 'danger')
            programs = Program.query.all()
            relationships = RelationshipType.query.all()
            return render_template('admin/add_student.html', programs=programs, relationships=relationships, student=None)

        try:
            # Create user account
            user = User(
                username=username,
                email=email,
                password_hash=generate_password_hash(password),
                role='student',
                is_active=True
            )

            db.session.add(user)
            db.session.flush()
            
            # Create student profile (student_id will be auto-generated by __init__)
            student = Student(
                user_id=user.user_id,
                full_name=full_name,
                email=email,
                phone=phone,
                address=address,
                gender=gender,
                dob=datetime.strptime(dob, '%Y-%m-%d').date() if dob else None,
                place_of_birth=place_of_birth,
                nationality=nationality,
                level_of_education=level_of_education,
                parent_name=parent_name,
                parent_phone=parent_phone,
                parent_relationship=parent_relationship,
                program_id=int(program_id) if program_id else None,
                year_of_study=int(year_of_study) if year_of_study else None,
                admission_date=datetime.strptime(admission_date, '%Y-%m-%d').date() if admission_date else datetime.now().date(),
                status=status,
                accommodation_status=int(accommodation_status) if accommodation_status else None,   # NEW
                balance=0.00
            )
            db.session.add(student)
            db.session.commit()
            
            flash(f'Student {full_name} added successfully! Student ID: {student.student_id}', 'success')
            return redirect(url_for('super_admin.students'))
        
        except Exception as e:
            db.session.rollback()
            flash(f'Error adding student: {str(e)}', 'danger')
            import traceback
            print(traceback.format_exc())
    
    # Fetch programs and relationships for the dropdown
    programs = Program.query.all()
    relationships = RelationshipType.query.all()  # Get relationship types from settings
    statuses = StudentStatus.query.order_by(StudentStatus.status_name).all()
    accommodations = AccommodationStatus.query.order_by(AccommodationStatus.status_name).all()
    education_levels = EducationLevel.query.order_by(EducationLevel.level_name).all()
    years = YearOfStudy.query.order_by(YearOfStudy.year_number).all()
    
    return render_template('admin/add_student.html', 
                        programs=programs, 
                        relationships=relationships, 
                        student=None, statuses=statuses, 
                        accommodations=accommodations,
                        education_levels=education_levels, 
                        years=years)

# Replace the GET section at the bottom of edit_student route in super_admin.py
# Also fix the missing level_of_education assignment in POST

@super_admin_bp.route('/students/<string:student_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_student(student_id):
    """Edit student information"""
    student = Student.query.filter_by(student_id=student_id).first_or_404()

    if request.method == 'POST':
        # Basic Information
        student.full_name = request.form.get('full_name')
        student.email = request.form.get('email')
        student.phone = request.form.get('phone')
        student.address = request.form.get('address')
        student.gender = request.form.get('gender')

        # Date of Birth
        dob = request.form.get('dob')
        if dob:
            student.dob = datetime.strptime(dob, '%Y-%m-%d').date()

        # New Fields
        student.place_of_birth = request.form.get('place_of_birth')
        student.nationality = request.form.get('nationality')
        student.level_of_education = request.form.get('level_of_education')  # FIX: was missing assignment

        # Accommodation
        accommodation_status = request.form.get('accommodation_status')
        student.accommodation_status = int(accommodation_status) if accommodation_status else None

        # Parent/Guardian Information
        student.parent_name = request.form.get('parent_name')
        student.parent_phone = request.form.get('parent_phone')
        student.parent_relationship = request.form.get('parent_relationship')

        # Academic Information
        program_id = request.form.get('program_id')
        if program_id:
            student.program_id = int(program_id)

        year_of_study = request.form.get('year_of_study')
        student.year_of_study = int(year_of_study) if year_of_study else None

        admission_date = request.form.get('admission_date')
        if admission_date:
            student.admission_date = datetime.strptime(admission_date, '%Y-%m-%d').date()

        status = request.form.get('status')
        if status:
            student.status = status

        # Update user account information if exists
        if student.user:
            username = request.form.get('username')
            user_email = request.form.get('user_email')
            password = request.form.get('password')

            if username:
                existing_user = User.query.filter(
                    User.username == username,
                    User.user_id != student.user_id
                ).first()
                if existing_user:
                    flash('Username already taken by another user!', 'danger')
                    return redirect(url_for('super_admin.edit_student', student_id=student_id))
                student.user.username = username

            if user_email:
                existing_user = User.query.filter(
                    User.email == user_email,
                    User.user_id != student.user_id
                ).first()
                if existing_user:
                    flash('Email already taken by another user!', 'danger')
                    return redirect(url_for('super_admin.edit_student', student_id=student_id))
                student.user.email = user_email

            if password:
                student.user.password_hash = generate_password_hash(password)

        try:
            db.session.commit()
            flash('Student information updated successfully!', 'success')
            return redirect(url_for('super_admin.student_detail', student_id=student_id))
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating student: {str(e)}', 'danger')
            import traceback
            print(traceback.format_exc())

    # GET request - pass ALL dropdown data (same as add_student)
    programs = Program.query.all()
    relationships = RelationshipType.query.all()
    statuses = StudentStatus.query.order_by(StudentStatus.status_name).all()
    accommodations = AccommodationStatus.query.order_by(AccommodationStatus.status_name).all()
    education_levels = EducationLevel.query.order_by(EducationLevel.level_name).all()
    years = YearOfStudy.query.order_by(YearOfStudy.year_number).all()

    return render_template('admin/edit_student.html',
                           student=student,
                           programs=programs,
                           relationships=relationships,
                           statuses=statuses,
                           accommodations=accommodations,
                           education_levels=education_levels,
                           years=years)

@super_admin_bp.route('/students/<string:student_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_student(student_id):
    """Delete student"""
    student = Student.query.filter_by(student_id=student_id).first_or_404()
    
    try:
        # Store student name for flash message
        student_name = student.full_name
        
        # Delete associated user if exists
        if student.user:
            user = student.user
            db.session.delete(user)
        
        db.session.delete(student)
        db.session.commit()
        flash(f'Student {student_name} deleted successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting student: {str(e)}', 'danger')
    
    return redirect(url_for('super_admin.students'))

@super_admin_bp.route('/students/<string:student_id>/toggle-status', methods=['POST'])
@login_required
@admin_required
def toggle_student_status(student_id):
    """Toggle student account with invoice adjustments"""
    from app.routes.payment import get_student_financial_summary, calculate_hostel_fee, calculate_academic_fee
    from app.models import StudentStatusHistory, Invoice
    from decimal import Decimal
    
    student = Student.query.filter_by(student_id=student_id).first_or_404()
    
    if not student.user:
        flash('This student has no user account to toggle.', 'warning')
        return redirect(url_for('super_admin.students'))
    
    old_status = student.user.is_active
    new_status = not old_status
    
    try:
        # Get current financial summary
        summary = get_student_financial_summary(student)
        
        # Toggle the account status
        student.user.is_active = new_status
        
        if not new_status:  # DEACTIVATING
            # Calculate what fees they SHOULD owe up to now
            current_academic_fee = calculate_academic_fee(student)
            current_hostel_fee = calculate_hostel_fee(student)
            total_should_owe = current_academic_fee + current_hostel_fee
            
            # Get what they've been invoiced
            total_invoiced = db.session.query(func.sum(Invoice.total_amount)).filter(
                Invoice.student_id == student.id
            ).scalar() or Decimal('0.00')
            
            # If they've been invoiced MORE than they should owe (for future periods)
            adjustment_amount = total_invoiced - total_should_owe
            
            if adjustment_amount > 0:
                # Create a credit note invoice
                credit_invoice = Invoice(
                    student_id=student.id,
                    invoice_type='other',
                    description=f'Credit adjustment - Account deactivated on {datetime.now().strftime("%Y-%m-%d")}',
                    total_amount=-adjustment_amount,  # Negative amount = credit
                    paid_amount=Decimal('0.00'),
                    balance=-adjustment_amount,
                    issue_date=datetime.now().date(),
                    status='completed'
                )
                db.session.add(credit_invoice)
                
                # Update student balance
                if student.balance:
                    student.balance = float(student.balance) - float(adjustment_amount)
                
                flash(f'Credit adjustment of TZS {adjustment_amount:,.2f} applied for unused period.', 'info')
            
            # Update student status
            student.status = 'inactive'
            
            # Record status change
            status_change = StudentStatusHistory(
                student_id=student.student_id,
                previous_status='active',
                new_status='inactive',
                reason_category='account_deactivated',
                reason_details='Account deactivated by administrator',
                effective_date=datetime.now().date(),
                final_balance_at_withdrawal=summary['overall']['balance'] - float(adjustment_amount) if adjustment_amount > 0 else summary['overall']['balance'],
                changed_by_admin_id=current_user.user_id,
                notes=f'Credit adjustment: TZS {adjustment_amount:,.2f}' if adjustment_amount > 0 else None
            )
            db.session.add(status_change)
            
            db.session.commit()
            
            flash('Student account deactivated successfully!', 'success')
            flash(f'Final balance: TZS {(summary["overall"]["balance"] - float(adjustment_amount) if adjustment_amount > 0 else summary["overall"]["balance"]):,.2f}', 'info')
            
        else:  # REACTIVATING
            student.status = 'active'
            
            status_change = StudentStatusHistory(
                student_id=student.student_id,
                previous_status='inactive',
                new_status='active',
                reason_category='account_reactivated',
                reason_details='Account reactivated by administrator',
                effective_date=datetime.now().date(),
                changed_by_admin_id=current_user.user_id
            )
            db.session.add(status_change)
            
            db.session.commit()
            
            flash('Student account activated successfully!', 'success')
            
    except Exception as e:
        db.session.rollback()
        flash(f'Error toggling status: {str(e)}', 'danger')
        import traceback
        print(traceback.format_exc())
    
    return redirect(url_for('super_admin.students'))

@super_admin_bp.route('/fix-student-statuses')
@login_required
@super_admin_required
def fix_student_statuses():
    """One-time fix to set all students with null/unknown status to active"""
    valid_statuses = ['active', 'on_break', 'withdrawn', 'completed', 'inactive']
    
    students = Student.query.all()
    fixed = 0
    
    for student in students:
        if not student.status or student.status not in valid_statuses:
            student.status = 'active'
            fixed += 1
    
    db.session.commit()
    flash(f'Fixed {fixed} student(s) status to active.', 'success')
    return redirect(url_for('super_admin.students'))

@super_admin_bp.route('/run-completion-check')
@login_required
@super_admin_required
def run_completion_check():
    """Manually trigger completion check - can also be run as a scheduled task"""
    count = check_and_complete_students()
    flash(f'{count} student(s) marked as completed.', 'success')
    return redirect(url_for('super_admin.students'))

def check_and_complete_students():
    from app.models import Student, Program
    from datetime import date, timedelta
    
    today = date.today()
    completed_count = 0
    
    active_students = Student.query.filter(
        Student.status == 'active',
        Student.admission_date != None,
        Student.program_id != None
    ).all()
    
    for student in active_students:
        program = Program.query.get(student.program_id)
        
        if not program:
            continue
        
        duration_years = program.duration_years or 0
        duration_months = program.duration_months or 0
        
        if not duration_years and not duration_months:
            continue
        
        # Calculate total days (365 days per year, 30 days per month)
        total_days = (duration_years * 365) + (duration_months * 30)
        
        # Calculate expected completion date
        expected_end = student.admission_date + timedelta(days=total_days)
        
        if today >= expected_end:
            student.status = 'completed'
            completed_count += 1
    
    if completed_count > 0:
        db.session.commit()
    
    return completed_count

@super_admin_bp.route('/students/<string:student_id>/deactivate', methods=['GET', 'POST'])
@login_required
@admin_required
def deactivate_student_account(student_id):
    """Deactivate student account with adjustment options"""
    from app.routes.payment import get_student_financial_summary
    
    student = Student.query.filter_by(student_id=student_id).first_or_404()
    
    if not student.user:
        flash('This student has no user account.', 'warning')
        return redirect(url_for('super_admin.student_detail', student_id=student_id))
    
    if request.method == 'POST':
        adjustment_type = request.form.get('adjustment_type')  # 'none', 'prorate', 'full_credit'
        reason = request.form.get('reason')
        
        try:
            summary = get_student_financial_summary(student)
            adjustment_amount = Decimal('0.00')
            
            if adjustment_type == 'prorate':
                # Calculate pro-rated adjustment based on time remaining
                # This is complex - calculate based on days/months remaining
                from app.routes.payment import calculate_hostel_fee, calculate_academic_fee
                
                # Calculate what they should owe up to today
                student.status = 'inactive'  # Temporarily set to get current calculation
                current_owed = calculate_hostel_fee(student) + calculate_academic_fee(student)
                student.status = 'active'  # Reset
                
                # Calculate total invoiced
                total_invoiced = db.session.query(func.sum(Invoice.total_amount)).filter(
                    Invoice.student_id == student.id
                ).scalar() or Decimal('0.00')
                
                adjustment_amount = max(Decimal('0.00'), total_invoiced - current_owed)
                
            elif adjustment_type == 'full_credit':
                # Credit full outstanding balance
                adjustment_amount = max(Decimal('0.00'), summary['overall']['balance'])
            
            # Apply adjustment
            if adjustment_amount > 0:
                credit_invoice = Invoice(
                    student_id=student.id,
                    invoice_type='other',
                    description=f'Adjustment on deactivation - {reason}',
                    total_amount=-adjustment_amount,
                    paid_amount=Decimal('0.00'),
                    balance=-adjustment_amount,
                    issue_date=datetime.now().date(),
                    status='completed'
                )
                db.session.add(credit_invoice)
                
                if student.balance:
                    student.balance = float(student.balance) - float(adjustment_amount)
            
            # Deactivate account
            student.user.is_active = False
            student.status = 'inactive'
            
            # Record in history
            status_change = StudentStatusHistory(
                student_id=student.student_id,
                previous_status='active',
                new_status='inactive',
                reason_category='account_deactivated',
                reason_details=reason,
                effective_date=datetime.now().date(),
                final_balance_at_withdrawal=summary['overall']['balance'] - float(adjustment_amount),
                changed_by_admin_id=current_user.user_id,
                notes=f'Adjustment: TZS {adjustment_amount:,.2f} ({adjustment_type})'
            )
            db.session.add(status_change)
            
            db.session.commit()
            
            flash('Student account deactivated successfully!', 'success')
            if adjustment_amount > 0:
                flash(f'Adjustment applied: TZS {adjustment_amount:,.2f}', 'info')
            
            return redirect(url_for('super_admin.student_detail', student_id=student_id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
            import traceback
            print(traceback.format_exc())
    
    # GET - show deactivation form
    summary = get_student_financial_summary(student)
    
    return render_template('admin/deactivate_account.html',
                         student=student,
                         summary=summary)

#==================== PROGRAM ENROLLMENT MANAGEMENT ====================
@super_admin_bp.route('/program-enrollments')
@login_required
@admin_required
def program_enrollments():
    """List all program enrollments"""
    page = request.args.get('page', 1, type=int)
    status = request.args.get('status', '')
    program_id = request.args.get('program', type=int)
    
    # Get unique student-program combinations
    query = db.session.query(
        Student.student_id,
        Student.id.label('student_pk'),
        Student.full_name,
        Program.id.label('program_id'),
        Program.program_name,
        func.min(Enrollment.enrollment_date).label('enrollment_date'),
        func.count(Enrollment.subject_id).label('subject_count')
    ).join(
        Enrollment, Student.id == Enrollment.student_id
    ).join(
        Subject, Enrollment.subject_id == Subject.id
    ).join(
        Program, Student.program_id == Program.id
    ).group_by(
        Student.id, 
        Student.student_id,
        Student.full_name, 
        Program.id,
        Program.program_name
    )
    
    if status:
        query = query.filter(Enrollment.status == status)
    
    if program_id:
        query = query.filter(Program.id == program_id)
    
    # Get all results first
    all_results = query.all()
    
    # Manual pagination
    total = len(all_results)
    per_page = 20
    start = (page - 1) * per_page
    end = start + per_page
    items = all_results[start:end]
    
    # Create a simple pagination object
    class SimplePagination:
        def __init__(self, items, page, per_page, total):
            self.items = items
            self.page = page
            self.per_page = per_page
            self.total = total
            self.pages = (total + per_page - 1) // per_page
            self.has_prev = page > 1
            self.has_next = page < self.pages
            self.prev_num = page - 1 if self.has_prev else None
            self.next_num = page + 1 if self.has_next else None
            
        def iter_pages(self, left_edge=1, right_edge=1, left_current=1, right_current=2):
            last = 0
            for num in range(1, self.pages + 1):
                if num <= left_edge or \
                   (num > self.page - left_current - 1 and num < self.page + right_current) or \
                   num > self.pages - right_edge:
                    if last + 1 != num:
                        yield None
                    yield num
                    last = num
    
    enrollments = SimplePagination(items, page, per_page, total)
    programs = Program.query.all()
    

    return render_template('admin/program_enrollments.html'
    ,
                         enrollments=enrollments,
                         programs=programs,
                         selected_status=status,
                         selected_program=program_id)

# ==================== SIMPLIFIED ADMIN/SUPER ADMIN TEACHING ASSIGNMENTS ====================

@super_admin_bp.route('/my-teaching')
@login_required
def my_teaching_assignments():
    """View current user's teaching assignments (for Admin/Super Admin who also teach)"""
    
    # Check if current user has a lecturer profile
    lecturer = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    if not lecturer:
        # No lecturer profile yet
        flash('You do not have a lecturer profile. Create one to start teaching.', 'info')
        return redirect(url_for('super_admin.create_teaching_profile'))
    
    # Get the program this lecturer teaches
    program = Program.query.get(lecturer.program_id) if lecturer.program_id else None
    
    if not program:
        flash('No program assigned to your teaching profile.', 'warning')
        return redirect(url_for('super_admin.edit_teaching_profile'))
    
    # Get ALL subjects in this program from ProgramSubject
    program_subjects = ProgramSubject.query.filter_by(
        program_id=program.id
    ).all()
    
    subject_ids = [ps.subject_id for ps in program_subjects]
    
    # Get subject details with enrollment counts
    assigned_subjects = []
    for ps in program_subjects:
        subject = Subject.query.get(ps.subject_id)
        if subject:
            # Count students enrolled in this subject
            enrollment_count = Enrollment.query.filter_by(
                subject_id=subject.id,
                status='enrolled'
            ).count()
            
            assigned_subjects.append({
                'subject': subject,
                'program_subject': ps,  # Include year/semester info
                'enrollment_count': enrollment_count
            })
    
    # Get ALL students enrolled in this program
    students = Student.query.filter_by(
        program_id=program.id,
        status='active'
    ).order_by(Student.full_name).all()
    
    # Get recent results entered by this lecturer
    recent_results = Result.query.filter_by(
        lecturer_id=lecturer.lecturer_id
    ).order_by(Result.exam_date.desc()).limit(10).all()
    
    # Statistics
    total_students = len(students)
    total_subjects = len(assigned_subjects)
    total_results = Result.query.filter_by(lecturer_id=lecturer.lecturer_id).count()
    
    return render_template('super_admin/my_teaching.html',
                         lecturer=lecturer,
                         program=program,
                         assigned_subjects=assigned_subjects,
                         students=students,
                         recent_results=recent_results,
                         total_students=total_students,
                         total_subjects=total_subjects,
                         total_results=total_results)

@super_admin_bp.route('/create-teaching-profile', methods=['GET', 'POST'])
@login_required
def create_teaching_profile():
    existing_lecturer = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    if existing_lecturer:
        flash('You already have a teaching profile!', 'info')
        return redirect(url_for('super_admin.my_teaching_assignments'))
    
    if request.method == 'POST':
        full_name = request.form.get('full_name')
        phone = request.form.get('phone')
        qualification = request.form.get('qualification')
        department = request.form.get('department')
        department_id = int(department) if department else None
        office = request.form.get('office')
        program_id = request.form.get('program_id')
        
        if not program_id:
            flash('Please select a program to teach!', 'danger')
            return redirect(url_for('super_admin.create_teaching_profile'))
        
        try:
            lecturer = Lecturer(
                user_id=current_user.user_id,
                full_name=full_name or current_user.username,
                phone=phone,
                qualification=qualification,
                department=department_id,  # use department_id not department
                office=office,
                program_id=int(program_id)
            )
            db.session.add(lecturer)
            db.session.commit()
            
            program = Program.query.get(int(program_id))
            subject_count = ProgramSubject.query.filter_by(program_id=int(program_id)).count()
            student_count = Student.query.filter_by(program_id=int(program_id), status='active').count()
            
            flash(f'Teaching profile created for {program.program_name}!', 'success')
            flash(f'You now have access to {subject_count} subject(s) and {student_count} student(s).', 'info')
            return redirect(url_for('super_admin.my_teaching_assignments'))
        
        except Exception as e:
            db.session.rollback()
            flash(f'Error creating teaching profile: {str(e)}', 'danger')
            import traceback
            traceback.print_exc()
    
    # GET request — no department_id needed here
    programs = Program.query.all()
    departments = Department.query.order_by(Department.name.asc()).all()
    
    return render_template('super_admin/create_teaching_profile.html',
                         programs=programs,
                         departments=departments)  # removed department=department_id


@super_admin_bp.route('/edit-teaching-profile', methods=['GET', 'POST'])
@login_required
def edit_teaching_profile():
    """Edit current user's teaching profile"""
    
    lecturer = Lecturer.query.filter_by(user_id=current_user.user_id).first_or_404()
    
    if request.method == 'POST':
        full_name = request.form.get('full_name')
        phone = request.form.get('phone')
        qualification = request.form.get('qualification')
        department = request.form.get('department')          # get from form
        department_id = int(department) if department else None  # convert to int
        office = request.form.get('office')
        program_id = request.form.get('program_id')
        
        if not program_id:
            flash('Please select a program!', 'danger')
            return redirect(url_for('super_admin.edit_teaching_profile'))
        
        try:
            lecturer.full_name = full_name
            lecturer.phone = phone
            lecturer.qualification = qualification
            lecturer.department_id = department_id  # use department_id field
            lecturer.office = office
            lecturer.program_id = int(program_id)
            
            db.session.commit()
            
            # Get program details
            program = Program.query.get(int(program_id))
            subject_count = ProgramSubject.query.filter_by(program_id=int(program_id)).count()
            student_count = Student.query.filter_by(program_id=int(program_id), status='active').count()
            
            flash(f'Teaching profile updated for {program.program_name}!', 'success')
            flash(f'You now have access to {subject_count} subject(s) and {student_count} student(s).', 'info')
            return redirect(url_for('super_admin.my_teaching_assignments'))
        
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating profile: {str(e)}', 'danger')
            import traceback
            traceback.print_exc()
    
    # GET request
    programs = Program.query.all()
    departments = Department.query.order_by(Department.name.asc()).all()
    
    return render_template('super_admin/create_teaching_profile.html',
                         lecturer=lecturer,
                         programs=programs,
                         departments=departments)


@super_admin_bp.route('/my-teaching/subject/<int:subject_id>/students')
@login_required
def my_teaching_subject_students(subject_id):
    """View all students in a specific subject with their results"""
    
    lecturer = Lecturer.query.filter_by(user_id=current_user.user_id).first_or_404()
    subject = Subject.query.get_or_404(subject_id)
    
    # Verify this subject belongs to the lecturer's program
    program_subject = ProgramSubject.query.filter_by(
        program_id=lecturer.program_id,
        subject_id=subject_id
    ).first()
    
    if not program_subject:
        flash('This subject does not belong to your program.', 'danger')
        return redirect(url_for('super_admin.my_teaching_assignments'))
    
    # Get ALL students from the program (not just enrolled in this subject)
    students = Student.query.filter_by(
        program_id=lecturer.program_id,
        status='active'
    ).order_by(Student.full_name).all()
    
    # Get results for each student
    student_data = []
    for student in students:
        # Check if student is enrolled in this subject
        enrollment = Enrollment.query.filter_by(
            student_id=student.id,
            subject_id=subject_id
        ).first()
        
        # Get result if exists
        result = Result.query.filter_by(
            student_id=student.id,
            subject_id=subject_id,
            lecturer_id=lecturer.lecturer_id
        ).first()
        
        student_data.append({
            'student': student,
            'enrollment': enrollment,
            'result': result
        })
    
    return render_template('super_admin/teaching_subject_students.html',
                         subject=subject,
                         program_subject=program_subject,
                         student_data=student_data,
                         lecturer=lecturer)


@super_admin_bp.route('/my-teaching/add-result', methods=['GET', 'POST'])
@login_required
def teaching_add_result():
    """Add or update individual student result with comments"""
    
    lecturer = Lecturer.query.filter_by(user_id=current_user.user_id).first_or_404()
    
    if request.method == 'POST':
        student_id = request.form.get('student_id', type=int)
        subject_id = request.form.get('subject_id', type=int)
        marks = request.form.get('marks', type=float)
        exam_date_str = request.form.get('exam_date')
        comments = request.form.get('comments', '').strip()
        
        # Validate marks
        if marks is None or marks < 0 or marks > 100:
            flash('Marks must be between 0 and 100.', 'danger')
            return redirect(url_for('super_admin.teaching_add_result'))
        
        # Parse exam date
        try:
            exam_date = datetime.strptime(exam_date_str, '%Y-%m-%d').date()
        except ValueError:
            flash('Invalid date format.', 'danger')
            return redirect(url_for('super_admin.teaching_add_result'))
        
        # Verify student belongs to lecturer's program
        student = Student.query.filter_by(
            id=student_id,
            program_id=lecturer.program_id
        ).first()
        
        if not student:
            flash('Student not found in your program.', 'danger')
            return redirect(url_for('super_admin.teaching_add_result'))
        
        # Verify subject belongs to lecturer's program
        program_subject = ProgramSubject.query.filter_by(
            program_id=lecturer.program_id,
            subject_id=subject_id
        ).first()
        
        if not program_subject:
            flash('Subject not found in your program.', 'danger')
            return redirect(url_for('super_admin.teaching_add_result'))
        
        try:
            # Check if result already exists
            existing_result = Result.query.filter_by(
                student_id=student_id,
                subject_id=subject_id,
                lecturer_id=lecturer.lecturer_id
            ).first()
            
            # Calculate grade
            grade = calculate_grade(marks)
            
            if existing_result:
                # Update existing result
                existing_result.score = marks
                existing_result.grade = grade
                existing_result.exam_date = exam_date
                # Add comments field if it exists in your Result model
                # existing_result.comments = comments
                flash('Result updated successfully!', 'success')
            else:
                # Create new result
                result = Result(
                    student_id=student_id,
                    subject_id=subject_id,
                    lecturer_id=lecturer.lecturer_id,
                    score=marks,
                    grade=grade,
                    exam_date=exam_date
                    # comments=comments  # Add if field exists
                )
                db.session.add(result)
                flash('Result added successfully!', 'success')
            
            db.session.commit()
            
            # Redirect back to subject students page
            return redirect(url_for('super_admin.my_teaching_subject_students', subject_id=subject_id))
        
        except Exception as e:
            db.session.rollback()
            flash(f'Error saving result: {str(e)}', 'danger')
            import traceback
            traceback.print_exc()
    
    # GET request - show form
    # Get pre-selected student and subject from query params
    student_id = request.args.get('student_id', type=int)
    subject_id = request.args.get('subject_id', type=int)
    
    # Get all subjects in lecturer's program
    program_subjects = ProgramSubject.query.filter_by(
        program_id=lecturer.program_id
    ).all()
    subject_ids = [ps.subject_id for ps in program_subjects]
    subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    
    # Get all students in lecturer's program
    students = Student.query.filter_by(
        program_id=lecturer.program_id,
        status='active'
    ).order_by(Student.full_name).all()
    
    # Get existing result if editing
    existing_result = None
    if student_id and subject_id:
        existing_result = Result.query.filter_by(
            student_id=student_id,
            subject_id=subject_id,
            lecturer_id=lecturer.lecturer_id
        ).first()
    
    return render_template('super_admin/teaching_add_result.html',
                         subjects=subjects,
                         students=students,
                         lecturer=lecturer,
                         selected_student_id=student_id,
                         selected_subject_id=subject_id,
                         existing_result=existing_result)

@super_admin_bp.route('/my-teaching/edit-result/<int:result_id>', methods=['GET', 'POST'])
@login_required
def teaching_edit_result(result_id):
    """Edit an existing student result"""
    
    lecturer = Lecturer.query.filter_by(user_id=current_user.user_id).first_or_404()
    result = Result.query.filter_by(
        result_id=result_id,
        lecturer_id=lecturer.lecturer_id
    ).first_or_404()
    
    student = Student.query.get_or_404(result.student_id)
    subject = Subject.query.get_or_404(result.subject_id)
    
    if request.method == 'POST':
        marks = request.form.get('marks', type=float)
        exam_date_str = request.form.get('exam_date')
        comments = request.form.get('comments', '').strip()
        
        # Validate marks
        if marks is None or marks < 0 or marks > 100:
            flash('Marks must be between 0 and 100.', 'danger')
            return redirect(url_for('super_admin.teaching_edit_result', result_id=result_id))
        
        # Parse exam date
        try:
            exam_date = datetime.strptime(exam_date_str, '%Y-%m-%d').date()
        except ValueError:
            flash('Invalid date format.', 'danger')
            return redirect(url_for('super_admin.teaching_edit_result', result_id=result_id))
        
        try:
            result.score = marks
            result.grade = calculate_grade(marks)
            result.exam_date = exam_date
            # result.comments = comments  # Uncomment if field exists
            
            db.session.commit()
            flash('Result updated successfully!', 'success')
            return redirect(url_for('super_admin.my_teaching_subject_students', subject_id=result.subject_id))
        
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating result: {str(e)}', 'danger')
            import traceback
            traceback.print_exc()
    
    return render_template('super_admin/teaching_edit_result.html',
                           result=result,
                           student=student,
                           subject=subject,
                           lecturer=lecturer)

@super_admin_bp.route('/my-teaching/bulk-results/<int:subject_id>', methods=['GET', 'POST'])
@login_required
def teaching_bulk_add_results(subject_id):
    """Bulk add/update results for all students in a subject"""
    
    lecturer = Lecturer.query.filter_by(user_id=current_user.user_id).first_or_404()
    subject = Subject.query.get_or_404(subject_id)
    today = datetime.now().strftime('%Y-%m-%d')
    # Verify subject belongs to lecturer's program
    program_subject = ProgramSubject.query.filter_by(
        program_id=lecturer.program_id,
        subject_id=subject_id
    ).first()
    
    if not program_subject:
        flash('This subject does not belong to your program.', 'danger')
        return redirect(url_for('super_admin.my_teaching_assignments'))
    
    if request.method == 'POST':
        exam_date_str = request.form.get('exam_date')
        
        try:
            exam_date = datetime.strptime(exam_date_str, '%Y-%m-%d').date()
        except ValueError:
            flash('Invalid date format.', 'danger')
            return redirect(url_for('super_admin.teaching_bulk_add_results', subject_id=subject_id))
        
        success_count = 0
        error_count = 0
        
        # Get all form data
        form_data = request.form.to_dict()
        
        # Process each student's marks
        for key, value in form_data.items():
            if key.startswith('marks_'):
                student_id = int(key.replace('marks_', ''))
                comments_key = f'comments_{student_id}'
                comments = form_data.get(comments_key, '').strip()
                
                if value and value.strip():
                    try:
                        marks = float(value)
                        
                        if marks < 0 or marks > 100:
                            error_count += 1
                            continue
                        
                        grade = calculate_grade(marks)
                        
                        # Check if result exists
                        existing_result = Result.query.filter_by(
                            student_id=student_id,
                            subject_id=subject_id,
                            lecturer_id=lecturer.lecturer_id
                        ).first()
                        
                        if existing_result:
                            existing_result.score = marks
                            existing_result.grade = grade
                            existing_result.exam_date = exam_date
                            existing_result.comments = comments
                        else:
                            result = Result(
                                student_id=student_id,
                                subject_id=subject_id,
                                lecturer_id=lecturer.lecturer_id,
                                score=marks,
                                grade=grade,
                                exam_date=exam_date,
                                comments=comments
                            )
                            db.session.add(result)
                        
                        success_count += 1
                    except (ValueError, TypeError):
                        error_count += 1
                        continue
        
        db.session.commit()
        
        if success_count > 0:
            flash(f'Successfully saved {success_count} result(s)!', 'success')
        if error_count > 0:
            flash(f'{error_count} result(s) had errors and were skipped.', 'warning')
        
        return redirect(url_for('super_admin.my_teaching_subject_students', subject_id=subject_id))
    
    # GET request
    # Get ALL students from the program
    students = Student.query.filter_by(
        program_id=lecturer.program_id,
        status='active'
    ).order_by(Student.full_name).all()
    
    # Get existing results
    existing_results = {}
    for student in students:
        result = Result.query.filter_by(
            student_id=student.id,
            subject_id=subject_id,
            lecturer_id=lecturer.lecturer_id
        ).first()
        if result:
            existing_results[student.id] = result
    
    return render_template('super_admin/teaching_bulk_add_results.html',
                         subject=subject,
                         program_subject=program_subject,
                         students=students,
                         existing_results=existing_results,
                         lecturer=lecturer,
                         today=today)


# Helper function for grade calculation
def calculate_grade(marks):
    """Calculate letter grade from marks"""
    if marks >= 80:
        return 'A'
    elif marks >= 70:
        return 'B'
    elif marks >= 60:
        return 'C'
    elif marks >= 50:
        return 'D'
    elif marks >= 40:
        return 'E'
    else:
        return 'F'

@super_admin_bp.route('/program-enrollments/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add_program_enrollment():
    """Enroll student in a program (enrolls in all program subjects)"""

    if request.method == 'POST':
        student_id = request.form.get('student_id')
        program_id = request.form.get('program_id')

        if not student_id or not program_id:
            flash('Please select both student and program.', 'danger')
            return redirect(url_for('super_admin.add_program_enrollment'))

        student = Student.query.get(student_id)
        program = Program.query.get(program_id)

        if not student:
            flash('Student not found.', 'danger')
            return redirect(url_for('super_admin.add_program_enrollment'))

        if not program:
            flash('Program not found.', 'danger')
            return redirect(url_for('super_admin.add_program_enrollment'))

        # Get subjects linked to the program
        program_subjects = ProgramSubject.query.filter_by(program_id=program.id).all()

        if not program_subjects:
            flash(
                f'No subjects found for program {program.program_name}. '
                'Please add subjects before enrolling students.',
                'warning'
            )
            return redirect(url_for('super_admin.add_program_enrollment'))

        enrolled_count = 0
        already_enrolled_count = 0

        for ps in program_subjects:
            exists = Enrollment.query.filter_by(
                student_id=student.id,
                subject_id=ps.subject_id
            ).first()

            if exists:
                already_enrolled_count += 1
                continue

            enrollment = Enrollment(
                student_id=student.id,
                subject_id=ps.subject_id,
                enrollment_date=date.today(),
                status='enrolled'
            )
            db.session.add(enrollment)
            enrolled_count += 1

        try:
            db.session.commit()

            if enrolled_count:
                flash(
                    f'{student.full_name} enrolled in {program.program_name} '
                    f'({enrolled_count} subjects).',
                    'success'
                )

            if already_enrolled_count:
                flash(
                    f'{already_enrolled_count} subject(s) were already enrolled.',
                    'info'
                )

        except Exception as e:
            db.session.rollback()
            flash(f'Enrollment failed: {str(e)}', 'danger')

        return redirect(url_for('super_admin.program_enrollments'))

    # GET REQUEST
    students = Student.query.join(User).filter(User.is_active == True).all()
    programs = Program.query.all()

    return render_template(
        'admin/add_enrollment.html',
        students=students,
        programs=programs
    )

# FIXED: Only ONE route definition for this endpoint
@super_admin_bp.route('/api/program-subject-count/<int:program_id>')
@login_required
@admin_required
def program_subject_count(program_id):
    """API endpoint to get number of subjects in a program"""
    try:
        # Check if program exists
        program = Program.query.get(program_id)
        
        if not program:
            return jsonify({"error": "Program not found", "count": 0}), 200
        
        # Count subjects in this program
        count = ProgramSubject.query.filter_by(program_id=program_id).count()
        
        return jsonify({"count": count, "success": True}), 200
        
    except Exception as e:
        # Log the error for debugging
        print(f"Error in program_subject_count: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e), "count": 0}), 200

@super_admin_bp.route('/program-enrollments/<int:student_id>/<int:program_id>/view')
@login_required
@admin_required
def view_program_enrollment_details(student_id, program_id):
    """View all subjects in a program enrollment"""
    student = Student.query.get_or_404(student_id)
    program = Program.query.get_or_404(program_id)
    
    # Get all enrollments for this student in this program
    enrollments = db.session.query(Enrollment, Subject).join(
        Subject, Enrollment.subject_id == Subject.id
    ).join(
        ProgramSubject, Subject.id == ProgramSubject.subject_id
    ).filter(
        Enrollment.student_id == student_id,
        ProgramSubject.program_id == program_id
    ).all()
    
    return render_template('admin/program_enrollment_details.html',
                         student=student,
                         program=program,
                         enrollments=enrollments)

@super_admin_bp.route('/program-enrollments/<int:student_id>/<int:program_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_program_enrollment(student_id, program_id):
    """Delete all enrollments for a student in a program"""
    student = Student.query.get_or_404(student_id)
    program = Program.query.get_or_404(program_id)
    
    try:
        # Get all subject IDs for this program
        program_subject_ids = [ps.subject_id for ps in ProgramSubject.query.filter_by(program_id=program_id).all()]
        
        # Delete all enrollments for these subjects
        deleted_count = Enrollment.query.filter(
            Enrollment.student_id == student_id,
            Enrollment.subject_id.in_(program_subject_ids)
        ).delete(synchronize_session=False)
        
        db.session.commit()
        
        flash(f'Removed {student.full_name} from {program.program_name} ({deleted_count} subjects removed).', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error removing enrollment: {str(e)}', 'danger')
    
    return redirect(url_for('super_admin.program_enrollments'))

# ==================== SUPER ADMIN PAYMENT DASHBOARD ====================

@super_admin_bp.route('/payments/dashboard')
@login_required
@admin_required
def payments_dashboard():
    """Super Admin Payment Dashboard - Overview of all financial activities"""
    
    # Date range filters
    from_date = request.args.get('from_date')
    to_date = request.args.get('to_date')
    period = request.args.get('period', 'all')  # all, today, week, month, year
    
    # Build date filter
    date_filter = []
    today = datetime.now().date()
    
    if period == 'today':
        date_filter.append(Payment.payment_date >= today)
    elif period == 'week':
        week_ago = today - timedelta(days=7)
        date_filter.append(Payment.payment_date >= week_ago)
    elif period == 'month':
        month_ago = today - timedelta(days=30)
        date_filter.append(Payment.payment_date >= month_ago)
    elif period == 'year':
        year_ago = today - timedelta(days=365)
        date_filter.append(Payment.payment_date >= year_ago)
    elif from_date and to_date:
        date_filter.append(Payment.payment_date >= datetime.strptime(from_date, '%Y-%m-%d'))
        date_filter.append(Payment.payment_date <= datetime.strptime(to_date, '%Y-%m-%d'))
    
    # ========== FINANCIAL SUMMARY ==========
    
    # All invoices
    all_invoices = Invoice.query.all()
    
    # Academic Fees
    academic_invoices = [inv for inv in all_invoices if inv.invoice_type == 'academic']
    academic_total = sum(inv.total_amount for inv in academic_invoices)
    academic_paid = sum(inv.paid_amount for inv in academic_invoices)
    academic_balance = sum(inv.balance for inv in academic_invoices)
    
    # Hostel Fees
    hostel_invoices = [inv for inv in all_invoices if inv.invoice_type == 'hostel']
    hostel_total = sum(inv.total_amount for inv in hostel_invoices)
    hostel_paid = sum(inv.paid_amount for inv in hostel_invoices)
    hostel_balance = sum(inv.balance for inv in hostel_invoices)
    
    # Other Fees
    other_invoices = [inv for inv in all_invoices if inv.invoice_type == 'other']
    other_total = sum(inv.total_amount for inv in other_invoices)
    other_paid = sum(inv.paid_amount for inv in other_invoices)
    other_balance = sum(inv.balance for inv in other_invoices)
    
    # Overall Summary
    overall_total = academic_total + hostel_total + other_total
    overall_paid = academic_paid + hostel_paid + other_paid
    overall_balance = academic_balance + hostel_balance + other_balance
    
    summary = {
        'academic': {
            'total': academic_total,
            'paid': academic_paid,
            'balance': academic_balance,
            'count': len(academic_invoices)
        },
        'hostel': {
            'total': hostel_total,
            'paid': hostel_paid,
            'balance': hostel_balance,
            'count': len(hostel_invoices)
        },
        'other': {
            'total': other_total,
            'paid': other_paid,
            'balance': other_balance,
            'count': len(other_invoices)
        },
        'overall': {
            'total': overall_total,
            'paid': overall_paid,
            'balance': overall_balance,
            'count': len(all_invoices)
        }
    }
    
    # ========== PAYMENT STATISTICS ==========
    
    # Payments query with filters
    payments_query = Payment.query
    if date_filter:
        for f in date_filter:
            payments_query = payments_query.filter(f)
    
    all_payments = payments_query.all()
    
    # Payment totals by period
    total_payments_amount = sum(p.amount for p in all_payments if p.status == 'completed')
    payment_count = len(all_payments)
    
    # Payment by method
    payment_methods = db.session.query(
        Payment.payment_method,
        func.count(Payment.payment_id).label('count'),
        func.sum(Payment.amount).label('total')
    ).filter(*date_filter).group_by(Payment.payment_method).all()
    
    # Payment by status
    payment_status = db.session.query(
        Payment.status,
        func.count(Payment.payment_id).label('count'),
        func.sum(Payment.amount).label('total')
    ).filter(*date_filter).group_by(Payment.status).all()
    
    # ========== INVOICE STATISTICS ==========
    
    # Invoice status breakdown
    unpaid_invoices = [inv for inv in all_invoices if inv.status == 'unpaid']
    partial_invoices = [inv for inv in all_invoices if inv.status == 'partial']
    paid_invoices = [inv for inv in all_invoices if inv.status == 'paid']
    
    invoice_stats = {
        'unpaid': {
            'count': len(unpaid_invoices),
            'amount': sum(inv.total_amount for inv in unpaid_invoices)
        },
        'partial': {
            'count': len(partial_invoices),
            'amount': sum(inv.balance for inv in partial_invoices)
        },
        'paid': {
            'count': len(paid_invoices),
            'amount': sum(inv.total_amount for inv in paid_invoices)
        }
    }
    
    # ========== RECENT ACTIVITIES ==========
    
    # Recent payments (last 10)
    recent_payments = Payment.query.order_by(
        Payment.payment_date.desc()
    ).limit(10).all()
    
    # Recent invoices (last 10)
    recent_invoices = Invoice.query.order_by(
        Invoice.issue_date.desc()
    ).limit(10).all()
    
    # ========== STUDENT STATISTICS ==========
    
    # Students with outstanding balance
    students_with_balance = Student.query.filter(Student.balance > 0).count()
    total_students = Student.query.count()
    students_paid_full = total_students - students_with_balance
    
    # Top debtors (students with highest balance)
    top_debtors = Student.query.filter(Student.balance > 0).order_by(
        Student.balance.desc()
    ).limit(10).all()
    
    # ========== COLLECTION RATE ==========
    
    collection_rate = (overall_paid / overall_total * 100) if overall_total > 0 else 0
    
    # Monthly collection (last 6 months)
    six_months_ago = today - timedelta(days=180)

    monthly_collections = db.session.query(
        func.date_format(Payment.payment_date, "%Y-%m").label('month'),
        func.sum(Payment.amount).label('total')
    ).filter(
        Payment.payment_date >= six_months_ago,
        Payment.status == 'completed'
    ).group_by(
        func.date_format(Payment.payment_date, "%Y-%m")
    ).order_by(
        func.date_format(Payment.payment_date, "%Y-%m")
    ).all()

    
    return render_template(
        'payments/super_admin_dashboard.html',
        summary=summary,
        invoice_stats=invoice_stats,
        payment_methods=payment_methods,
        payment_status=payment_status,
        recent_payments=recent_payments,
        recent_invoices=recent_invoices,
        top_debtors=top_debtors,
        total_payments_amount=total_payments_amount,
        payment_count=payment_count,
        students_with_balance=students_with_balance,
        students_paid_full=students_paid_full,
        total_students=total_students,
        collection_rate=collection_rate,
        monthly_collections=monthly_collections,
        period=period,
        from_date=from_date,
        to_date=to_date
    )

# ========================================
# FILE: app/routes/super_admin.py
# Super admin payment route
# ========================================



# ==================== REPORTS ====================

@super_admin_bp.route('/reports')
@login_required
@admin_required
def reports():
    """Generate various reports"""
    # Student statistics
    total_students = Student.query.count()
    active_students = Student.query.join(User).filter(User.is_active == True).count()

    # Program enrollment
    program_stats = db.session.query(
        Program.program_name,
        func.count(Student.student_id).label('count')
    ).outerjoin(Student).group_by(Program.program_name).all()

    # Payment statistics
    current_month = datetime.now().month
    current_year = datetime.now().year

    monthly_revenue = db.session.query(func.sum(Payment.amount)).filter(
        extract('month', Payment.payment_date) == current_month,
        extract('year', Payment.payment_date) == current_year
    ).scalar() or 0

    yearly_revenue = db.session.query(func.sum(Payment.amount)).filter(
        extract('year', Payment.payment_date) == current_year
    ).scalar() or 0

    # Outstanding balances
    outstanding_balance = db.session.query(func.sum(Invoice.balance)).filter(
        Invoice.status != 'paid'
    ).scalar() or 0

    # Currency formatter
    def format_currency(amount):
        return f"TZS {amount:,.2f}"

    return render_template(
        'admin/reports.html',
        datetime=datetime,
        total_students=total_students,
        active_students=active_students,
        program_stats=program_stats,
        monthly_revenue=format_currency(monthly_revenue),
        yearly_revenue=format_currency(yearly_revenue),
        outstanding_balance=format_currency(outstanding_balance)
    )

# ==================== SETTINGS ====================

@super_admin_bp.route('/settings')
@login_required
@admin_required
def settings():
    """Admin settings page"""
    
    # Get all settings data
    relationships = RelationshipType.query.order_by(RelationshipType.name).all()
    accounts = PaymentAccount.query.order_by(PaymentAccount.account_name).all()
    accommodations = AccommodationStatus.query.order_by(AccommodationStatus.status_name).all()
    statuses = StudentStatus.query.order_by(StudentStatus.status_name).all()
    other_fees = FeeItem.query.all()
    all_amounts = SettingAmount.query.all()

    # Safely get departments - check if table exists
    try:
        departments = Department.query.order_by(Department.name.asc()).all()
    except Exception as e:
        print(f"Department query error: {e}")
        departments = []

    education_levels = EducationLevel.query.order_by(EducationLevel.level_name).all()
    years = YearOfStudy.query.order_by(YearOfStudy.year_number).all()
    payment_methods = PaymentMethod.query.order_by(PaymentMethod.method_name).all()
    semesters = Semester.query.order_by(Semester.semester_number).all()
    
    # Safely get expense categories - check if table exists
    try:
        expense_categories = ExpenseCategory.query.order_by(ExpenseCategory.category_name.asc()).all()
    except Exception as e:
        print(f"ExpenseCategory query error: {e}")
        expense_categories = []

    return render_template(
        'settings/settings.html',
        other_fees=other_fees,
        relationships=relationships,
        accounts=accounts,
        accommodations=accommodations,
        statuses=statuses,
        all_amounts=all_amounts,
        departments=departments,
        education_levels=education_levels,
        years=years,
        payment_methods=payment_methods,
        semesters=semesters
    )


@super_admin_bp.route('/profile', methods=['GET', 'POST'])
@login_required
@admin_required
def profile():
    """View and edit admin profile"""
    admin_info = Admin.query.filter_by(user_id=current_user.user_id).first()
    
    if request.method == 'POST':
        admin_info.full_name = request.form.get('full_name')
        admin_info.office = request.form.get('office')
        current_user.email = request.form.get('email')
        
        # Update password if provided
        new_password = request.form.get('new_password')
        if new_password:
            current_user.password_hash = hash_password(new_password)
        
        try:
            db.session.commit()
            flash('Profile updated successfully!', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating profile: {str(e)}', 'danger')
        
        return redirect(url_for('admin.profile'))
    
    return render_template('admin/profile.html', admin_info=admin_info)

# Relationship Types
@super_admin_bp.route('/settings/relationships')
@login_required
@admin_required
def relationship_settings():
    relationships = RelationshipType.query.order_by(RelationshipType.name).all()
    return render_template('settings/relationship_settings.html', relationships=relationships)


@super_admin_bp.route('/settings/relationships/add', methods=['POST'])
@login_required
@admin_required
def add_relationship():
    name = request.form.get('name').strip()

    if not name:
        flash("Relationship name is required", "danger")
        return redirect(url_for('super_admin.relationship_settings'))

    r = RelationshipType(name=name)
    db.session.add(r)
    db.session.commit()

    flash("Relationship added successfully!", "success")
    return redirect(url_for('super_admin.relationship_settings'))

@super_admin_bp.route('/settings/relationships/delete/<int:id>')
@login_required
@admin_required
def delete_relationship(id):
    r = RelationshipType.query.get_or_404(id)
    db.session.delete(r)
    db.session.commit()

    flash("Relationship deleted!", "success")
    return redirect(url_for('super_admin.relationship_settings'))


@super_admin_bp.route('/settings/payment-accounts')
@login_required
@admin_required
def payment_accounts():
    accounts = PaymentAccount.query.order_by(PaymentAccount.account_name).all()
    return render_template('settings/payment_accounts.html', accounts=accounts)


@super_admin_bp.route('/settings/payment-accounts/add', methods=['POST'])
@login_required
@admin_required
def add_payment_account():
    name = request.form.get('account_name')
    number = request.form.get('account_number')
    provider = request.form.get('provider')

    if not name or not number or not provider:
        flash("All fields are required!", "danger")
        return redirect(url_for('super_admin.payment_accounts'))

    acc = PaymentAccount(
        account_name=name,
        account_number=number,
        provider=provider
    )
    db.session.add(acc)
    db.session.commit()

    flash("Payment account added!", "success")
    return redirect(url_for('super_admin.payment_accounts'))


@super_admin_bp.route('/settings/payment-accounts/delete/<int:id>')
@login_required
@admin_required
def delete_payment_account(id):
    acc = PaymentAccount.query.get_or_404(id)
    db.session.delete(acc)
    db.session.commit()

    flash("Payment account deleted!", "success")
    return redirect(url_for('super_admin.payment_accounts'))

@super_admin_bp.route('/settings/accommodation')
@login_required
@admin_required
def accommodation_settings():
    accommodations = AccommodationStatus.query.order_by(AccommodationStatus.status_name).all()
    return render_template('settings/accommodation_settings.html', accommodations=accommodations)


@super_admin_bp.route('/settings/accommodation/add', methods=['POST'])
@login_required
@admin_required
def add_accommodation():
    name = request.form.get('name')

    if not name:
        flash("Accommodation name is required!", "danger")
        return redirect(url_for('super_admin.accommodation_settings'))

    # Check if exists
    existing = AccommodationStatus.query.filter_by(status_name=name).first()
    if existing:
        flash("Accommodation type already exists!", "warning")
        return redirect(url_for('super_admin.accommodation_settings'))

    # Save
    a = AccommodationStatus(status_name=name)
    db.session.add(a)
    db.session.commit()

    flash("Accommodation type added!", "success")
    return redirect(url_for('super_admin.accommodation_settings'))


@super_admin_bp.route('/settings/accommodation/delete/<int:id>')
@login_required
@admin_required
def delete_accommodation(id):
    a = AccommodationStatus.query.get_or_404(id)
    db.session.delete(a)
    db.session.commit()

    flash("Accommodation type deleted!", "success")
    return redirect(url_for('super_admin.accommodation_settings'))

@super_admin_bp.route('/settings/student-status')
@login_required
@admin_required
def student_status_settings():
    statuses = StudentStatus.query.order_by(StudentStatus.status_name).all()
    return render_template('settings/student_status_settings.html', statuses=statuses)


@super_admin_bp.route('/settings/student-status/add', methods=['POST'])
@login_required
@admin_required
def add_student_status():
    name = request.form.get('name')

    if not name:
        flash("Status name is required!", "danger")
        return redirect(url_for('super_admin.student_status_settings'))

    # Correct field and correct variable
    s = StudentStatus(status_name=name)
    db.session.add(s)
    db.session.commit()

    flash("Student status added!", "success")
    return redirect(url_for('super_admin.student_status_settings'))

@super_admin_bp.route('/settings/student-status/delete/<int:id>')
@login_required
@admin_required
def delete_student_status(id):
    s = StudentStatus.query.get_or_404(id)
    db.session.delete(s)
    db.session.commit()

    flash("Student status deleted!", "success")
    return redirect(url_for('super_admin.student_status_settings'))


@super_admin_bp.route('/amount', methods=['GET', 'POST'])
@login_required
@admin_required
def manage_amount():
    # Get the first SettingAmount record (default)
    setting = SettingAmount.query.first()

    if request.method == 'POST':
        amount = request.form.get('amount')
        if not amount:
            flash('Please enter a valid amount.', 'danger')
            return redirect(url_for('super_admin.manage_amount'))

        try:
            if setting:
                setting.amount = float(amount)  # update existing
            else:
                setting = SettingAmount(amount=float(amount))  # create if none
                db.session.add(setting)
            db.session.commit()
            flash('Default amount updated successfully!', 'success')
            return redirect(url_for('super_admin.manage_amount'))
        except ValueError:
            flash('Invalid amount format.', 'danger')
            return redirect(url_for('super_admin.manage_amount'))

    return render_template('settings/manage_amount.html', setting=setting)

@super_admin_bp.route('/add-amount', methods=['GET', 'POST'])
@login_required
@admin_required
def add_amount():
    if request.method == 'POST':
        amount = request.form.get('amount')
        description = request.form.get('description')

        if not amount or not description:
            flash('Amount and description are required', 'danger')
            return redirect(url_for('super_admin.add_amount'))

        # Check for duplicate description first
        # existing = SettingAmount.query.filter_by(description=description).first()
        # if existing:
        #     flash('Description already exists. Use edit instead.', 'warning')
        #     return redirect(url_for('super_admin.add_amount'))

        try:
            new_amount = SettingAmount(
                amount=Decimal(amount),
                description=description
            )
            db.session.add(new_amount)
            db.session.commit()

            flash('Amount added successfully', 'success')
            return redirect(url_for('super_admin.add_amount'))

        except Exception as e:
            db.session.rollback()
            flash(f'Error: {e}', 'danger')

    all_amounts = SettingAmount.query.order_by(SettingAmount.id.desc()).all()

    return render_template(
        'settings/add_amount.html',
        all_amounts=all_amounts
    )

@super_admin_bp.route('/edit-amount/<int:amount_id>', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_amount(amount_id):
    amount_obj = SettingAmount.query.get_or_404(amount_id)

    if request.method == 'POST':
        amount = request.form.get('amount')
        description = request.form.get('description')

        if not amount or not description:
            flash('All fields are required', 'danger')
            return redirect(url_for('super_admin.edit_amount', amount_id=amount_id))

        # # 🔐 prevent duplicate description
        # duplicate = SettingAmount.query.filter(
        #     SettingAmount.description == description,
        #     SettingAmount.id != amount_id
        # ).first()

        # if duplicate:
        #     flash('Description already exists', 'danger')
        #     return redirect(url_for('super_admin.edit_amount', amount_id=amount_id))

        try:
            amount_obj.amount = Decimal(amount)
            amount_obj.description = description
            db.session.commit()

            flash('Amount updated successfully', 'success')
            return redirect(url_for('super_admin.add_amount'))

        except Exception as e:
            db.session.rollback()
            flash(f'Error: {e}', 'danger')

    return render_template('settings/edit_amount.html', amount=amount_obj)

@super_admin_bp.route('/delete-amount/<int:amount_id>')
@login_required
@admin_required
def delete_amount(amount_id):
    amount = SettingAmount.query.get_or_404(amount_id)

    try:
        db.session.delete(amount)
        db.session.commit()
        flash('Amount deleted successfully', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Cannot delete this amount. It may be in use.', 'danger')

    return redirect(url_for('super_admin.add_amount'))

@super_admin_bp.route('/settings/education-levels')
@login_required
@admin_required
def education_levels():
    """View all education levels"""
    levels = EducationLevel.query.order_by(EducationLevel.level_name).all()
    return render_template('admin/education_levels.html', levels=levels)


@super_admin_bp.route('/settings/education-level/add', methods=['POST'])
@login_required
@admin_required
def add_education_level():
    """Add new education level"""
    name = request.form.get('name', '').strip()
    description = request.form.get('description', '').strip()
    
    if not name:
        flash('Education level name is required.', 'danger')
        return redirect(url_for('super_admin.settings'))
    
    # Check if already exists
    existing = EducationLevel.query.filter_by(level_name=name).first()
    if existing:
        flash(f'Education level "{name}" already exists.', 'warning')
        return redirect(url_for('super_admin.settings'))
    
    # Create new education level
    level = EducationLevel(level_name=name, description=description)
    db.session.add(level)
    db.session.commit()
    
    flash(f'Education level "{name}" added successfully!', 'success')
    return redirect(url_for('super_admin.settings'))


@super_admin_bp.route('/settings/education-level/delete/<int:id>')
@login_required
@admin_required
def delete_education_level(id):
    """Delete education level"""
    level = EducationLevel.query.get_or_404(id)
    name = level.level_name
    
    db.session.delete(level)
    db.session.commit()
    
    flash(f'Education level "{name}" deleted successfully!', 'success')
    return redirect(url_for('super_admin.settings'))


# ============================================================
# YEAR OF STUDY ROUTES
# ============================================================

@super_admin_bp.route('/settings/years-of-study')
@login_required
@admin_required
def years_of_study():
    """View all years of study"""
    years = YearOfStudy.query.order_by(YearOfStudy.year_number).all()
    return render_template('admin/years_of_study.html', years=years)


@super_admin_bp.route('/settings/year-of-study/add', methods=['POST'])
@login_required
@admin_required
def add_year_of_study():
    """Add new year of study"""
    name = request.form.get('name', '').strip()
    number = request.form.get('number', type=int)
    description = request.form.get('description', '').strip()
    
    if not name or not number:
        flash('Year name and number are required.', 'danger')
        return redirect(url_for('super_admin.settings'))
    
    # Check if already exists
    existing = YearOfStudy.query.filter_by(year_name=name).first()
    if existing:
        flash(f'Year "{name}" already exists.', 'warning')
        return redirect(url_for('super_admin.settings'))
    
    # Create new year
    year = YearOfStudy(year_name=name, year_number=number, description=description)
    db.session.add(year)
    db.session.commit()
    
    flash(f'Year "{name}" added successfully!', 'success')
    return redirect(url_for('super_admin.settings'))


@super_admin_bp.route('/settings/year-of-study/delete/<int:id>')
@login_required
@admin_required
def delete_year_of_study(id):
    """Delete year of study"""
    year = YearOfStudy.query.get_or_404(id)
    name = year.year_name
    
    db.session.delete(year)
    db.session.commit()
    
    flash(f'Year "{name}" deleted successfully!', 'success')
    return redirect(url_for('super_admin.settings'))


# ============================================================
# PAYMENT METHOD ROUTES
# ============================================================

@super_admin_bp.route('/settings/payment-methods')
@login_required
@admin_required
def payment_methods():
    """View all payment methods"""
    methods = PaymentMethod.query.order_by(PaymentMethod.method_name).all()
    return render_template('admin/payment_methods.html', methods=methods)


@super_admin_bp.route('/settings/payment-method/add', methods=['POST'])
@login_required
@admin_required
def add_payment_method():
    """Add new payment method"""
    name = request.form.get('name', '').strip()
    description = request.form.get('description', '').strip()
    
    if not name:
        flash('Payment method name is required.', 'danger')
        return redirect(url_for('super_admin.settings'))
    
    # Check if already exists
    existing = PaymentMethod.query.filter_by(method_name=name).first()
    if existing:
        flash(f'Payment method "{name}" already exists.', 'warning')
        return redirect(url_for('super_admin.settings'))
    
    # Create new payment method
    method = PaymentMethod(method_name=name, description=description)
    db.session.add(method)
    db.session.commit()
    
    flash(f'Payment method "{name}" added successfully!', 'success')
    return redirect(url_for('super_admin.settings'))


@super_admin_bp.route('/settings/payment-method/delete/<int:id>')
@login_required
@admin_required
def delete_payment_method(id):
    """Delete payment method"""
    method = PaymentMethod.query.get_or_404(id)
    name = method.method_name
    
    db.session.delete(method)
    db.session.commit()
    
    flash(f'Payment method "{name}" deleted successfully!', 'success')
    return redirect(url_for('super_admin.settings'))


@super_admin_bp.route('/settings/payment-method/toggle/<int:id>')
@login_required
@admin_required
def toggle_payment_method(id):
    """Toggle payment method active status"""
    method = PaymentMethod.query.get_or_404(id)
    method.is_active = not method.is_active
    db.session.commit()
    
    status = "activated" if method.is_active else "deactivated"
    flash(f'Payment method "{method.method_name}" {status}!', 'success')
    return redirect(url_for('super_admin.settings'))


# ============================================================
# SEMESTER ROUTES
# ============================================================

@super_admin_bp.route('/settings/semesters')
@login_required
@admin_required
def semesters():
    """View all semesters"""
    semesters = Semester.query.order_by(Semester.semester_number).all()
    return render_template('admin/semesters.html', semesters=semesters)


@super_admin_bp.route('/settings/semester/add', methods=['POST'])
@login_required
@admin_required
def add_semester():
    """Add new semester"""
    name = request.form.get('name', '').strip()
    number = request.form.get('number', type=int)
    description = request.form.get('description', '').strip()
    
    if not name or not number:
        flash('Semester name and number are required.', 'danger')
        return redirect(url_for('super_admin.settings'))
    
    # Check if already exists
    existing = Semester.query.filter_by(semester_name=name).first()
    if existing:
        flash(f'Semester "{name}" already exists.', 'warning')
        return redirect(url_for('super_admin.settings'))
    
    # Create new semester
    semester = Semester(semester_name=name, semester_number=number, description=description)
    db.session.add(semester)
    db.session.commit()
    
    flash(f'Semester "{name}" added successfully!', 'success')
    return redirect(url_for('super_admin.settings'))


@super_admin_bp.route('/settings/semester/delete/<int:id>')
@login_required
@admin_required
def delete_semester(id):
    """Delete semester"""
    semester = Semester.query.get_or_404(id)
    name = semester.semester_name
    
    db.session.delete(semester)
    db.session.commit()
    
    flash(f'Semester "{name}" deleted successfully!', 'success')
    return redirect(url_for('super_admin.settings'))


# ==================== API ENDPOINTS ====================

@super_admin_bp.route('/api/students/search')
@login_required
@admin_required
def api_search_students():
    """API endpoint to search students (for AJAX)"""
    query = request.args.get('q', '')
    students = Student.query.join(User).filter(
        (Student.full_name.like(f'%{query}%')) |
        (Student.reg_number.like(f'%{query}%'))
    ).limit(10).all()
    
    return jsonify([{
        'id': s.student_id,
        'name': s.full_name,
        'reg_number': s.reg_number,
        'program': s.program.program_name if s.program else 'N/A'
    } for s in students])

@super_admin_bp.route('/api/dashboard-stats')
@login_required
@admin_required
def api_dashboard_stats():
    """API endpoint for dashboard statistics"""
    stats = {
        'students': Student.query.count(),
        'lecturers': Lecturer.query.count(),
        'programs': Program.query.count(),
        'courses': Subject.query.count(),
        'pending_invoices': Invoice.query.filter(Invoice.status != 'paid').count()
    }
    return jsonify(stats)

# ==================== LECTURER MANAGEMENT ====================

@super_admin_bp.route('/lecturers')
@login_required
@super_admin_required
def lecturers():
    """List all lecturers with filters"""
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '')
    department = request.args.get('department', '')
    program = request.args.get('program', '')
    status = request.args.get('status', '')
    
    # USE outerjoin so lecturers WITHOUT a user account still appear
    query = Lecturer.query.outerjoin(User)
    
    # Apply filters
    if search:
        query = query.filter(
            (Lecturer.full_name.like(f'%{search}%')) |
            (Lecturer.office.like(f'%{search}%')) |
            (User.email.like(f'%{search}%'))
        )
    
    if department:
        query = query.filter(Lecturer.department_id == department)
    
    if program:
        query = query.filter(Lecturer.program_id == program)
    
    if status == 'active':
        query = query.filter(User.is_active == True)
    elif status == 'inactive':
        query = query.filter(User.is_active == False)
    
    lecturers_paginated = query.paginate(page=page, per_page=20, error_out=False)
    
    # Pre-compute subject and student counts per lecturer (based on their program)
    lecturer_counts = {}
    for lecturer in lecturers_paginated.items:
        if lecturer.program_id:
            subject_count = ProgramSubject.query.filter_by(program_id=lecturer.program_id).count()
            student_count = Student.query.filter_by(
                program_id=lecturer.program_id,
                status='active'
            ).count()
        else:
            subject_count = 0
            student_count = 0
        
        lecturer_counts[lecturer.lecturer_id] = {
            'subjects': subject_count,
            'students': student_count
        }
    
    # Get statistics
    total_lecturers = Lecturer.query.count()
    active_lecturers = Lecturer.query.join(User).filter(User.is_active == True).count()
    
    # Total unique subjects across all programs that have lecturers
    total_subjects = db.session.query(ProgramSubject.subject_id).join(
        Lecturer, Lecturer.program_id == ProgramSubject.program_id
    ).distinct().count()
    
    # Total active students across all programs that have lecturers
    total_students = db.session.query(Student.id).join(
        Lecturer, Lecturer.program_id == Student.program_id
    ).filter(Student.status == 'active').distinct().count()
    
    # Get unique departments from ALL lecturers (not just those with users)
    departments = Department.query.order_by(Department.name.asc()).all()
    
    # Get all programs for filter
    programs = Program.query.all()
    
    return render_template('super_admin/lecturers.html',
                         lecturers=lecturers_paginated,
                         search=search,
                         selected_department=department,
                         selected_program=program,
                         status=status,
                         departments=departments,
                         programs=programs,
                         lecturer_counts=lecturer_counts,
                         total_lecturers=total_lecturers,
                         active_lecturers=active_lecturers,
                         total_subjects=total_subjects,
                         total_students=total_students)

@super_admin_bp.route('/lecturers/<int:lecturer_id>')
@login_required
@super_admin_required
def lecturer_detail(lecturer_id):
    """View detailed lecturer information"""
    lecturer = Lecturer.query.get_or_404(lecturer_id)

    if lecturer.program_id:
        # Get subjects from ProgramSubject (not LecturerSubject)
        program_subjects = ProgramSubject.query.filter_by(
            program_id=lecturer.program_id
        ).all()

        subject_ids = [ps.subject_id for ps in program_subjects]

        # Get full Subject objects with enrollment counts
        assigned_subjects = []
        for ps in program_subjects:
            subject = Subject.query.get(ps.subject_id)
            if subject:
                assigned_subjects.append(ps)  # keep as ProgramSubject so template works

        # Get all active students in the lecturer's program
        students_in_program = Student.query.filter_by(
            program_id=lecturer.program_id,
            status='active'
        ).order_by(Student.full_name).all()

        # Build enrollment-like objects for the template
        # (template expects enrollment.student, enrollment.subject, etc.)
        # Instead pass students directly and adjust template accordingly
        students = students_in_program

        total_students = len(students)
    else:
        assigned_subjects = []
        students = []
        total_students = 0

    # Get recent results entered by this lecturer
    recent_results = Result.query.filter_by(
        lecturer_id=lecturer_id
    ).order_by(Result.exam_date.desc()).limit(10).all()

    total_results = Result.query.filter_by(lecturer_id=lecturer_id).count()

    return render_template('super_admin/lecturer_detail.html',
                           lecturer=lecturer,
                           assigned_subjects=assigned_subjects,
                           students=students,
                           recent_results=recent_results,
                           total_students=total_students,
                           total_results=total_results)

@super_admin_bp.route('/lecturers/add', methods=['GET', 'POST'])
@login_required
@super_admin_required
def add_lecturer():
    """Add new lecturer"""
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        full_name = request.form.get('full_name')
        phone = request.form.get('phone')
        qualification = request.form.get('qualification')
        office = request.form.get('office')
        program_id = request.form.get('program_id')
        department_id = request.form.get('department_id')

        # Validation
        if User.query.filter_by(username=username).first():
            flash('Username already exists!', 'danger')
            return redirect(url_for('super_admin.add_lecturer'))

        if User.query.filter_by(email=email).first():
            flash('Email already exists!', 'danger')
            return redirect(url_for('super_admin.add_lecturer'))

        if not program_id:
            flash('Please select a program!', 'danger')
            return redirect(url_for('super_admin.add_lecturer'))

        try:
            user = User(
                username=username,
                email=email,
                password_hash=generate_password_hash(password),
                role='lecturer',
                is_active=True
            )
            db.session.add(user)
            db.session.flush()

            lecturer = Lecturer(
                user_id=user.user_id,
                full_name=full_name,
                phone=phone,
                qualification=qualification,
                department_id=int(department_id) if department_id else None,
                office=office,
                program_id=int(program_id)
            )
            db.session.add(lecturer)
            db.session.flush()

            # Assign all subjects from selected program
            program_subjects = Subject.query.filter_by(program_id=int(program_id)).all()
            for subject in program_subjects:
                db.session.add(LecturerSubject(
                    lecturer_id=lecturer.lecturer_id,
                    subject_id=subject.subject_id
                ))

            db.session.commit()
            flash(f'Lecturer {full_name} added successfully with {len(program_subjects)} subject(s) assigned!', 'success')
            return redirect(url_for('super_admin.lecturers'))

        except Exception as e:
            db.session.rollback()
            flash(f'Error adding lecturer: {str(e)}', 'danger')
            import traceback
            traceback.print_exc()

    programs = Program.query.all()
    departments = Department.query.order_by(Department.name.asc()).all()
    return render_template('super_admin/add_lecturer.html',
                           programs=programs,
                           departments=departments)


@super_admin_bp.route('/lecturers/<int:lecturer_id>/edit', methods=['GET', 'POST'])
@login_required
@super_admin_required
def edit_lecturer(lecturer_id):
    """Edit lecturer information"""
    lecturer = Lecturer.query.get_or_404(lecturer_id)

    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        full_name = request.form.get('full_name')
        phone = request.form.get('phone')
        qualification = request.form.get('qualification')
        office = request.form.get('office')
        program_id = request.form.get('program_id')
        department_id = request.form.get('department_id')

        existing = User.query.filter(
            User.email == email,
            User.user_id != lecturer.user_id
        ).first()
        if existing:
            flash('Email already taken by another user!', 'danger')
            return redirect(url_for('super_admin.edit_lecturer', lecturer_id=lecturer_id))

        if not program_id:
            flash('Please select a program!', 'danger')
            return redirect(url_for('super_admin.edit_lecturer', lecturer_id=lecturer_id))

        try:
            lecturer.user.email = email
            if password:
                lecturer.user.password_hash = generate_password_hash(password)

            lecturer.full_name = full_name
            lecturer.phone = phone
            lecturer.qualification = qualification
            lecturer.department_id = int(department_id) if department_id else None
            lecturer.office = office
            lecturer.program_id = int(program_id)

            # Reassign subjects from updated program
            LecturerSubject.query.filter_by(lecturer_id=lecturer_id).delete()
            program_subjects = Subject.query.filter_by(program_id=int(program_id)).all()
            for subject in program_subjects:
                db.session.add(LecturerSubject(
                    lecturer_id=lecturer_id,
                    subject_id=subject.subject_id
                ))

            db.session.commit()
            flash(f'Lecturer updated successfully! {len(program_subjects)} subject(s) assigned.', 'success')
            return redirect(url_for('super_admin.lecturer_detail', lecturer_id=lecturer_id))

        except Exception as e:
            db.session.rollback()
            flash(f'Error updating lecturer: {str(e)}', 'danger')
            import traceback
            traceback.print_exc()

    programs = Program.query.all()
    departments = Department.query.order_by(Department.name.asc()).all()
    assigned_subjects = LecturerSubject.query.filter_by(lecturer_id=lecturer_id).all()

    return render_template('super_admin/add_lecturer.html',
                           lecturer=lecturer,
                           programs=programs,
                           departments=departments,
                           assigned_subjects=assigned_subjects)

# Optional: Add AJAX endpoint to get subjects by program
@super_admin_bp.route('/api/subjects-by-program/<int:program_id>')
@login_required
@super_admin_required
def get_subjects_by_program(program_id):
    """API endpoint to get subjects for a specific program"""
    subjects = Subject.query.filter_by(program_id=program_id).all()
    return jsonify([{
        'subject_id': s.subject_id,
        'subject_name': s.subject_name,
        'subject_code': s.subject_code
    } for s in subjects])

@super_admin_bp.route('/lecturers/<int:lecturer_id>/delete')
@login_required
@super_admin_required
def delete_lecturer(lecturer_id):
    """Delete lecturer"""
    lecturer = Lecturer.query.get_or_404(lecturer_id)

    try:
        lecturer_name = lecturer.full_name

        # 1. Delete lecturer-program assignments FIRST
        LecturerProgram.query.filter_by(lecturer_id=lecturer_id).delete()

        # 2. Delete lecturer-subject assignments
        LecturerSubject.query.filter_by(lecturer_id=lecturer_id).delete()

        # 3. Delete lecturer profile
        user_id = lecturer.user_id
        db.session.delete(lecturer)

        # 4. Delete user account
        user = User.query.get(user_id)
        if user:
            db.session.delete(user)

        db.session.commit()
        flash(f'Lecturer {lecturer_name} deleted successfully!', 'success')

    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting lecturer: {str(e)}', 'danger')

    return redirect(url_for('super_admin.lecturers'))

@super_admin_bp.route('/lecturers/<int:lecturer_id>/toggle-status', methods=['POST'])
@login_required
@super_admin_required
def toggle_lecturer_status(lecturer_id):
    """Activate or deactivate lecturer account"""
    lecturer = Lecturer.query.get_or_404(lecturer_id)
    
    try:
        lecturer.user.is_active = not lecturer.user.is_active
        db.session.commit()
        
        status = 'activated' if lecturer.user.is_active else 'deactivated'
        flash(f'Lecturer account {status} successfully!', 'success')
    
    except Exception as e:
        db.session.rollback()
        flash(f'Error updating status: {str(e)}', 'danger')
    
    return redirect(url_for('super_admin.lecturer_detail', lecturer_id=lecturer_id))

def format_currency(amount):
    """Format a numeric amount into readable currency string."""
    try:
        return f"{float(amount):,.2f} TZS"
    except (TypeError, ValueError):
        return "0.00 TZS"

# Add these routes to your super_admin.py file

from app.models import Hostel, Room, StudentRoom, Student, User
from sqlalchemy import func

# ==================== HOSTEL MANAGEMENT ====================

@super_admin_bp.route('/hostels')
@login_required
@super_admin_required
def hostels():
    """List all hostels with statistics"""
    page = request.args.get('page', 1, type=int)
    hostels = Hostel.query.paginate(page=page, per_page=20, error_out=False)
    
    # Calculate statistics
    total_hostels = Hostel.query.count()
    total_rooms = Room.query.count()
    total_capacity = db.session.query(func.sum(Room.capacity)).scalar() or 0
    total_occupants = db.session.query(func.sum(Room.occupants)).scalar() or 0
    
    return render_template('hostel/hostels.html',
                         hostels=hostels,
                         total_hostels=total_hostels,
                         total_rooms=total_rooms,
                         total_capacity=total_capacity,
                         total_occupants=total_occupants)

@super_admin_bp.route('/hostels/add', methods=['GET', 'POST'])
@login_required
@super_admin_required
def add_hostel():
    """Add new hostel with selectable monthly fee"""
    
    # Fetch default hostel fee from settings
    setting = SettingAmount.query.first()
    default_amount = setting.amount if setting else 30000  # fallback
    
    if request.method == 'POST':
        hostel_name = request.form.get('hostel_name')
        capacity = int(request.form.get('capacity'))
        location = request.form.get('location')
        description = request.form.get('description')
        monthly_fee = request.form.get('monthly_fee', default_amount)

        # Check if hostel name already exists
        if Hostel.query.filter_by(hostel_name=hostel_name).first():
            flash('Hostel name already exists!', 'danger')
            return redirect(url_for('super_admin.add_hostel'))

        try:
            hostel = Hostel(
                hostel_name=hostel_name,
                capacity=capacity,
                available_rooms=capacity,
                location=location,
                description=description,
                monthly_fee=Decimal(str(monthly_fee))  # Save selected fee
            )
            db.session.add(hostel)
            db.session.commit()
            flash(f'Hostel "{hostel_name}" added successfully!', 'success')
            return redirect(url_for('super_admin.hostels'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error adding hostel: {str(e)}', 'danger')

    return render_template('super_admin/add_hostel.html', hostel=None, default_amount=default_amount)

@super_admin_bp.route('/hostels/<int:hostel_id>')
@login_required
@super_admin_required
def hostel_detail(hostel_id):
    """View detailed hostel information"""
    hostel = Hostel.query.get_or_404(hostel_id)
    
    # Get all rooms in this hostel
    rooms = Room.query.filter_by(hostel_id=hostel_id).all()
    
    # Get occupied rooms
    occupied_rooms = Room.query.filter_by(hostel_id=hostel_id).filter(Room.occupants > 0).all()
    
    # Get active student-room assignments (students currently staying)
    room_ids = [room.room_id for room in rooms]
    assignments = []
    if room_ids:
        assignments = (
            StudentRoom.query
            .filter(StudentRoom.room_id.in_(room_ids), StudentRoom.check_out_date == None)
            .join(Student)
            .join(Room)
            .add_columns(
                Student.full_name,
                Room.room_number,
                StudentRoom.check_in_date
            )
            .all()
        )
    
    # Calculate number of days stayed for each assignment
    for assignment in assignments:
        check_in = assignment.check_in_date
        # {{ assignment.days_stayed }}

    # Calculate statistics
    total_rooms = len(rooms)
    total_capacity = sum(room.capacity for room in rooms)
    total_occupants = sum(room.occupants for room in rooms)
    occupancy_rate = (total_occupants / total_capacity * 100) if total_capacity > 0 else 0
    assignments = StudentRoom.query.all()
    
    return render_template(
        'super_admin/hostel_detail.html',
        hostel=hostel,
        rooms=rooms,
        assignments=assignments,
        total_rooms=total_rooms,
        total_capacity=total_capacity,
        total_occupants=total_occupants,
        occupancy_rate=round(occupancy_rate, 2)
    )

@super_admin_bp.route('/hostels/<int:hostel_id>/edit', methods=['GET', 'POST'])
@login_required
@super_admin_required
def edit_hostel(hostel_id):
    """Edit hostel information"""
    hostel = Hostel.query.get_or_404(hostel_id)

    # Get default monthly fee from settings
    setting = SettingAmount.query.first()
    default_amount = setting.amount if setting else 30000

    if request.method == 'POST':
        hostel.hostel_name = request.form.get('hostel_name')
        new_capacity = int(request.form.get('capacity'))
        hostel.location = request.form.get('location')
        hostel.description = request.form.get('description')

        # NEW: monthly fee
        monthly_fee = request.form.get('monthly_fee', default_amount)
        hostel.monthly_fee = Decimal(str(monthly_fee))

        # Update available rooms based on capacity change
        capacity_diff = new_capacity - hostel.capacity
        hostel.capacity = new_capacity
        hostel.available_rooms += capacity_diff

        if hostel.available_rooms < 0:
            hostel.available_rooms = 0

        try:
            db.session.commit()
            flash('Hostel updated successfully!', 'success')
            return redirect(url_for('super_admin.hostel_detail', hostel_id=hostel.hostel_id))
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating hostel: {str(e)}', 'danger')

    return render_template(
        'super_admin/add_hostel.html',
        hostel=hostel,
        default_amount=default_amount
    )


@super_admin_bp.route('/hostels/<int:hostel_id>/delete')
@login_required
@super_admin_required
def delete_hostel(hostel_id):
    """Delete hostel"""
    hostel = Hostel.query.get_or_404(hostel_id)
    
    # Check if hostel has rooms
    rooms_count = Room.query.filter_by(hostel_id=hostel_id).count()
    if rooms_count > 0:
        flash('Cannot delete hostel with existing rooms! Please delete all rooms first.', 'danger')
        return redirect(url_for('super_admin.hostel_detail', hostel_id=hostel_id))
    
    try:
        hostel_name = hostel.hostel_name
        db.session.delete(hostel)
        db.session.commit()
        flash(f'Hostel "{hostel_name}" deleted successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting hostel: {str(e)}', 'danger')
    
    return redirect(url_for('super_admin.hostels'))

# ==================== ROOM MANAGEMENT ====================

@super_admin_bp.route('/hostels/<int:hostel_id>/rooms')
@login_required
@super_admin_required
def hostel_rooms(hostel_id):
    """List all rooms in a hostel"""
    hostel = Hostel.query.get_or_404(hostel_id)
    page = request.args.get('page', 1, type=int)
    
    rooms = Room.query.filter_by(hostel_id=hostel_id).paginate(
        page=page, per_page=20, error_out=False
    )
    
    return render_template('super_admin/hostel_rooms.html',
                         hostel=hostel,
                         rooms=rooms)

@super_admin_bp.route('/hostels/<int:hostel_id>/rooms/add', methods=['GET', 'POST'])
@login_required
@super_admin_required
def add_room(hostel_id):
    """Add new room to hostel"""
    hostel = Hostel.query.get_or_404(hostel_id)
    
    if request.method == 'POST':
        room_number = request.form.get('room_number')
        capacity = int(request.form.get('capacity'))
        room_type = request.form.get('room_type')
        floor = request.form.get('floor')
        
        # Check if room number exists in this hostel
        existing = Room.query.filter_by(
            hostel_id=hostel_id,
            room_number=room_number
        ).first()
        
        if existing:
            flash('Room number already exists in this hostel!', 'danger')
            return redirect(url_for('super_admin.add_room', hostel_id=hostel_id))
        
        try:
            room = Room(
                hostel_id=hostel_id,
                room_number=room_number,
                capacity=capacity,
                occupants=0,
                room_type=room_type,
                floor=floor
            )
            db.session.add(room)
            db.session.commit()
            
            flash(f'Room {room_number} added successfully!', 'success')
            return redirect(url_for('super_admin.hostel_rooms', hostel_id=hostel_id))
        except Exception as e:
            db.session.rollback()
            flash(f'Error adding room: {str(e)}', 'danger')
    
    return render_template('super_admin/add_room.html', hostel=hostel, room=None)

@super_admin_bp.route('/rooms/<int:room_id>/edit', methods=['GET', 'POST'])
@login_required
@super_admin_required
def edit_room(room_id):
    """Edit room information"""
    room = Room.query.get_or_404(room_id)
    hostel = Hostel.query.get(room.hostel_id)
    
    if request.method == 'POST':
        room.room_number = request.form.get('room_number')
        new_capacity = int(request.form.get('capacity'))
        room.room_type = request.form.get('room_type')
        room.floor = request.form.get('floor')
        
        # Check if new capacity is less than current occupants
        if new_capacity < room.occupants:
            flash(f'Capacity cannot be less than current occupants ({room.occupants})!', 'danger')
            return redirect(url_for('super_admin.edit_room', room_id=room_id))
        
        room.capacity = new_capacity
        
        try:
            db.session.commit()
            flash('Room updated successfully!', 'success')
            return redirect(url_for('super_admin.hostel_rooms', hostel_id=room.hostel_id))
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating room: {str(e)}', 'danger')
    
    return render_template('super_admin/add_room.html', hostel=hostel, room=room)

@super_admin_bp.route('/rooms/<int:room_id>/delete')
@login_required
@super_admin_required
def delete_room(room_id):
    """Delete room"""
    room = Room.query.get_or_404(room_id)
    hostel_id = room.hostel_id
    
    # Check if room has occupants
    if room.occupants > 0:
        flash('Cannot delete room with occupants! Please check out all students first.', 'danger')
        return redirect(url_for('super_admin.hostel_rooms', hostel_id=hostel_id))
    
    try:
        room_number = room.room_number
        db.session.delete(room)
        db.session.commit()
        flash(f'Room {room_number} deleted successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting room: {str(e)}', 'danger')
    
    return redirect(url_for('super_admin.hostel_rooms', hostel_id=hostel_id))

@super_admin_bp.route('/rooms/<int:room_id>/occupants')
@login_required
@super_admin_required
def room_occupants(room_id):
    """View room occupants"""
    room = Room.query.get_or_404(room_id)
    
    # Get current occupants
    occupants = StudentRoom.query.filter_by(
        room_id=room_id,
        check_out_date=None
    ).join(Student).all()
    
    return render_template('super_admin/room_occupants.html',
                         room=room,
                         occupants=occupants)

@super_admin_bp.route('/api/rooms/<int:hostel_id>')
@login_required
@super_admin_required
def get_available_rooms_api(hostel_id):
    """API endpoint to get available rooms for a hostel (AJAX)"""
    try:
        # Query rooms in this hostel that have available space
        rooms = Room.query.filter_by(hostel_id=hostel_id).all()
        
        available_rooms = []
        for room in rooms:
            # Only include rooms with available space
            if room.occupants < room.capacity:
                available_rooms.append({
                    'id': room.room_id,
                    'room_number': room.room_number,
                    'room_type': room.room_type,
                    'capacity': room.capacity,
                    'occupied': room.occupants,
                    'floor': room.floor if room.floor else 'N/A'
                })
        
        return jsonify(available_rooms)
    
    except Exception as e:
        print(f"Error fetching rooms: {str(e)}")
        return jsonify({'error': str(e)}), 500

# ==================== ROOM ASSIGNMENT ====================

@super_admin_bp.route('/room-assignments')
@login_required
@super_admin_required
def room_assignments():
        """List all room assignments"""
        page = request.args.get('page', 1, type=int)
        status = request.args.get('status', 'active')
        hostel_id = request.args.get('hostel', type=int)
        
        query = StudentRoom.query.join(Student).join(Room).join(Hostel)
        
        if status == 'active':
            query = query.filter(StudentRoom.check_out_date == None)
        elif status == 'checked_out':
            query = query.filter(StudentRoom.check_out_date != None)
        
        if hostel_id:
            query = query.filter(Hostel.hostel_id == hostel_id)
        
        assignments = query.order_by(StudentRoom.check_in_date.desc()).paginate(
            page=page, per_page=20, error_out=False
        )
        
        hostels = Hostel.query.all()
        
        return render_template('super_admin/room_assignments.html',
                            assignments=assignments,
                            status=status,
                            hostels=hostels,
                            selected_hostel=hostel_id)

@super_admin_bp.route('/room-assignments/assign', methods=['GET', 'POST'])
@login_required
@super_admin_required
def assign_room():
    """Assign room to student"""
    if request.method == 'POST':
        # FIX 1: Don't convert student_id to int - it's a string like 'STD20251013135417'
        student_id = request.form.get('student_id')
        room_id = int(request.form.get('room_id'))
        
        # Check if student already has an active room
        existing = StudentRoom.query.filter_by(
            student_id=student_id,
            check_out_date=None
        ).first()
        
        if existing:
            flash('Student already has an active room assignment!', 'danger')
            return redirect(url_for('super_admin.assign_room'))
        
        # Check if room has space
        room = Room.query.get(room_id)
        if not room:
            flash('Invalid room selected.', 'danger')
            return redirect(url_for('super_admin.assign_room'))
        
        if room.occupants >= room.capacity:
            flash('Room is full!', 'danger')
            return redirect(url_for('super_admin.assign_room'))
        
        try:
            # Create room assignment
            assignment = StudentRoom(
                student_id=student_id,
                room_id=room_id,
                check_in_date=datetime.utcnow()
            )
            db.session.add(assignment)

            # Update room occupants
            room.occupants += 1

            # Update hostel available_rooms if it exists
            hostel = Hostel.query.get(room.hostel_id)
            if hasattr(hostel, 'available_rooms') and room.occupants == room.capacity:
                hostel.available_rooms -= 1

            db.session.commit()
            flash('Room assigned successfully!', 'success')
            return redirect(url_for('super_admin.room_assignments'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error assigning room: {str(e)}', 'danger')

    # === GET request section ===

    # Fetch available rooms (not full)
    available_rooms = Room.query.filter(Room.occupants < Room.capacity).all()

    # Find student_ids of students already assigned to a room
    assigned_student_ids = [sr.student_id for sr in StudentRoom.query.filter_by(check_out_date=None).all()]
        # Fetch students who are active and not already assigned a room
    students_query = Student.query.join(User).filter(User.is_active == True)
    if assigned_student_ids:
        students_query = students_query.filter(~Student.student_id.in_(assigned_student_ids))
    students = students_query.all()

    hostels = Hostel.query.all()

    today = date.today().strftime('%Y-%m-%d')

    return render_template(
        'super_admin/assign_room.html',
        hostels=hostels,
        rooms=available_rooms,
        students=students,
        today=today
    )

@super_admin_bp.route('/room-assignments/<int:assignment_id>/checkout', methods=['POST'])
@login_required
@super_admin_required
def checkout_room(assignment_id):
    """Check out student from room"""
    assignment = StudentRoom.query.get_or_404(assignment_id)
    
    if assignment.check_out_date:
        flash('Student already checked out!', 'warning')
        return redirect(url_for('super_admin.room_assignments'))
    
    try:
        assignment.check_out_date = datetime.utcnow()
        
        # Update room occupants
        room = Room.query.get(assignment.room_id)
        was_full = room.occupants >= room.capacity
        room.occupants -= 1
        
        # Update hostel available rooms
        hostel = Hostel.query.get(room.hostel_id)
        if was_full and room.occupants < room.capacity:
            hostel.available_rooms += 1
        
        db.session.commit()
        flash('Student checked out successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error checking out: {str(e)}', 'danger')
    
    return redirect(url_for('super_admin.room_assignments'))

# ==================== HOSTEL REPORTS ====================
@super_admin_bp.route('/hostel-reports')
@login_required
@super_admin_required
def hostel_reports():
    """Hostel occupancy and statistics reports"""
    
    hostels_data = []
    hostels = Hostel.query.all()
    total_rooms = 0
    total_capacity = 0
    total_occupied = 0
    
    for hostel in hostels:
        room_count = Room.query.filter_by(hostel_id=hostel.hostel_id).count()
        capacity = db.session.query(func.sum(Room.capacity)).filter(
            Room.hostel_id == hostel.hostel_id
        ).scalar() or 0
        
        # ✅ Count how many students currently occupy rooms in this hostel
        occupied = db.session.query(func.count(StudentRoom.id)) \
            .join(Room) \
            .filter(Room.hostel_id == hostel.hostel_id, StudentRoom.check_out_date == None) \
            .scalar() or 0

        total_rooms += room_count
        total_capacity += capacity
        total_occupied += occupied

        occupancy_rate = (occupied / capacity * 100) if capacity > 0 else 0

        # ✅ Gender-based student counts
        male_students = StudentRoom.query.join(Student).join(Room).filter(
            Room.hostel_id == hostel.hostel_id,
            StudentRoom.check_out_date == None,
            Student.gender == 'Male'
        ).count()

        female_students = StudentRoom.query.join(Student).join(Room).filter(
            Room.hostel_id == hostel.hostel_id,
            StudentRoom.check_out_date == None,
            Student.gender == 'Female'
        ).count()
        
        hostels_data.append({
            'hostel': hostel,
            'hostel_name': hostel.hostel_name,
            'total_rooms': room_count,
            'total_capacity': int(capacity),
            'total_occupied': int(occupied),
            'available': int(capacity - occupied),
            'occupancy_rate': round(occupancy_rate, 2),
            'male_students': male_students,
            'female_students': female_students,
            'gender': getattr(hostel, 'gender', None)
        })
    
    # ✅ Overall occupancy rate
    overall_occupancy = (total_occupied / total_capacity * 100) if total_capacity > 0 else 0
    
    # ✅ Overall gender stats
    gender_stats = []
    total_male = sum(h['male_students'] for h in hostels_data)
    total_female = sum(h['female_students'] for h in hostels_data)
    
    if total_male > 0:
        gender_stats.append({'gender': 'Male', 'count': total_male})
    if total_female > 0:
        gender_stats.append({'gender': 'Female', 'count': total_female})
    
    # ✅ Room type statistics (fixed fields)
    room_type_stats = db.session.query(
        Room.room_type,
        func.count(Room.room_id).label('count'),
        func.sum(Room.capacity).label('total_capacity'),
        func.sum(Room.occupants).label('total_occupied')
    ).group_by(Room.room_type).all()
    
    room_type_data = [
        {
            'room_type': rt[0],
            'count': rt[1],
            'total_capacity': int(rt[2] or 0),
            'total_occupied': int(rt[3] or 0),
            'occupancy_rate': round((rt[3] / rt[2] * 100), 2) if rt[2] else 0
        }
        for rt in room_type_stats
    ]
    
    # ✅ Recent room assignments
    recent_assignments = StudentRoom.query.join(Student).join(Room).join(Hostel).filter(
        StudentRoom.check_out_date == None
    ).order_by(StudentRoom.check_in_date.desc()).limit(10).all()
    
    return render_template(
        'super_admin/hostel_reports.html',
        hostels_data=hostels_data,
        total_hostels=len(hostels),
        total_rooms=total_rooms,
        total_capacity=int(total_capacity),
        total_occupied=int(total_occupied),
        occupancy_rate=round(overall_occupancy, 2),
        hostel_stats=[
            {
                'hostel_name': h['hostel_name'],
                'total_rooms': h['total_rooms'],
                'total_capacity': h['total_capacity'],
                'total_occupied': h['total_occupied'],
                'available': h['available'],
                'occupancy_rate': h['occupancy_rate'],
                'gender': h['gender']
            }
            for h in hostels_data
        ],
        gender_stats=gender_stats if gender_stats else None,
        room_type_stats=room_type_data if room_type_data else None,
        recent_assignments=recent_assignments,
        now=datetime.now  # ✅ Pass datetime function
    )

# ==================== ADMIN ROUTES FOR STUDENT STATUS ====================

@super_admin_bp.route('/students/<string:student_id>/withdraw', methods=['GET', 'POST'])
@login_required
@admin_required
def withdraw_student_route(student_id):
    """Admin route to withdraw a student"""
    from app.routes.payment import withdraw_student, get_student_financial_summary
    
    student = Student.query.filter_by(student_id=student_id).first_or_404()
    
    if request.method == 'POST':
        reason_category = request.form.get('reason_category')
        reason_details = request.form.get('reason_details')
        checkout_hostel = request.form.get('checkout_hostel') == 'on'
        effective_date_str = request.form.get('effective_date')
        
        effective_date = None
        if effective_date_str:
            effective_date = datetime.strptime(effective_date_str, '%Y-%m-%d').date()
        
        result = withdraw_student(
            student_id=student.student_id,
            reason_category=reason_category,
            reason_details=reason_details,
            checkout_hostel=checkout_hostel,
            effective_date=effective_date,
            admin_id=current_user.user_id
        )
        
        if result['success']:
            flash(result['message'], 'success')
            if result['hostel_checked_out']:
                flash('Student checked out from hostel', 'info')
            if result['final_balance'] > 0:
                flash(f"Outstanding balance: TZS {result['final_balance']:,.2f}", 'warning')
        else:
            flash(f"Error: {result['message']}", 'danger')
        
        return redirect(url_for('super_admin.student_detail', student_id=student_id))
    
    # GET - show withdrawal form
    summary = get_student_financial_summary(student)
    
    # Check if student has active room
    active_room = StudentRoom.query.filter_by(
        student_id=student.student_id,
        check_out_date=None
    ).first()
    
    return render_template('admin/withdraw_student.html',
                         today=date.today(),
                         student=student,
                         summary=summary,
                         has_active_room=active_room is not None)


@super_admin_bp.route('/students/<string:student_id>/take-break', methods=['GET', 'POST'])
@login_required
@admin_required
def student_take_break(student_id):
    """Admin route to put student on break"""
    from app.routes.payment import put_student_on_break, get_student_financial_summary
    
    student = Student.query.filter_by(student_id=student_id).first_or_404()
    
    if request.method == 'POST':
        reason_category = request.form.get('reason_category')
        reason_details = request.form.get('reason_details')
        checkout_hostel = request.form.get('checkout_hostel') == 'on'
        expected_return_str = request.form.get('expected_return_date')
        effective_date_str = request.form.get('effective_date')
        
        expected_return_date = None
        if expected_return_str:
            expected_return_date = datetime.strptime(expected_return_str, '%Y-%m-%d').date()
        
        effective_date = None
        if effective_date_str:
            effective_date = datetime.strptime(effective_date_str, '%Y-%m-%d').date()
        
        result = put_student_on_break(
            student_id=student.student_id,
            reason_category=reason_category,
            reason_details=reason_details,
            expected_return_date=expected_return_date,
            checkout_hostel=checkout_hostel,
            effective_date=effective_date,
            admin_id=current_user.user_id
        )
        
        if result['success']:
            flash(result['message'], 'success')
            if result['expected_return']:
                flash(f"Expected return: {result['expected_return']}", 'info')
        else:
            flash(f"Error: {result['message']}", 'danger')
        
        return redirect(url_for('super_admin.student_detail', student_id=student_id))
    
    # GET - show break form
    summary = get_student_financial_summary(student)
    
    active_room = StudentRoom.query.filter_by(
        student_id=student.student_id,
        check_out_date=None
    ).first()
    
    return render_template('admin/student_take_break.html',
                         today=date.today(),    
                         student=student,
                         summary=summary,
                         has_active_room=active_room is not None)


@super_admin_bp.route('/students/<string:student_id>/reactivate', methods=['POST'])
@login_required
@admin_required
def reactivate_student_route(student_id):
    """Admin route to reactivate a student"""
    from app.routes.payment import reactivate_student
    
    reassign_room = request.form.get('reassign_room') == 'on'
    room_id = request.form.get('room_id', type=int)
    
    result = reactivate_student(
        student_id=student_id,
        reassign_room=reassign_room,
        room_id=room_id,
        admin_id=current_user.user_id
    )
    
    if result['success']:
        flash(result['message'], 'success')
        if result['room_assigned']:
            flash('Student reassigned to hostel room', 'info')
    else:
        flash(f"Error: {result['message']}", 'danger')
    
    return redirect(url_for('super_admin.student_detail', student_id=student_id))


@super_admin_bp.route('/students/withdrawn')
@login_required
@admin_required
def withdrawn_students():
    """View all withdrawn students with reasons"""
    from app.models import StudentStatusHistory
    
    page = request.args.get('page', 1, type=int)
    reason_filter = request.args.get('reason', '')
    
    query = Student.query.filter(Student.status == 'withdrawn')
    
    students = query.paginate(page=page, per_page=20, error_out=False)
    
    # Get withdrawal details for each
    withdrawal_info = {}
    for student in students.items:
        last_status = StudentStatusHistory.query.filter_by(
            student_id=student.student_id,
            new_status='withdrawn'
        ).order_by(StudentStatusHistory.created_at.desc()).first()
        
        withdrawal_info[student.student_id] = last_status
    
    return render_template('admin/withdrawn_students.html',
                         students=students,
                         withdrawal_info=withdrawal_info)


@super_admin_bp.route('/students/on-break')
@login_required
@admin_required
def students_on_break():
    """View all students currently on break"""
    from app.models import StudentStatusHistory
    
    page = request.args.get('page', 1, type=int)
    
    query = Student.query.filter(Student.status == 'on_break')
    
    students = query.paginate(page=page, per_page=20, error_out=False)
    
    # Get break details
    break_info = {}
    for student in students.items:
        last_status = StudentStatusHistory.query.filter_by(
            student_id=student.student_id,
            new_status='on_break'
        ).order_by(StudentStatusHistory.created_at.desc()).first()
        
        break_info[student.student_id] = last_status
    
    return render_template('admin/students_on_break.html',
                         students=students,
                         break_info=break_info)


@super_admin_bp.route('/students/<string:student_id>/status-history')
@login_required
@admin_required
def student_status_history(student_id):
    """View complete status change history for a student"""
    from app.models import StudentStatusHistory
    
    student = Student.query.filter_by(student_id=student_id).first_or_404()
    
    history = StudentStatusHistory.query.filter_by(
        student_id=student.student_id
    ).order_by(StudentStatusHistory.created_at.desc()).all()
    
    return render_template('admin/student_status_history.html',
                         student=student,
                         history=history)

# ==================== FEE ITEM MANAGEMENT ====================

@super_admin_bp.route('/fees', methods=['GET'])
@login_required
@admin_required
def fee_item_list():
    """List all available fee items"""
    fees = FeeItem.query.all()
    return render_template('payments/fee_settings.html', fees=fees)

from decimal import Decimal

@super_admin_bp.route('/fees/new', methods=['GET', 'POST'])
@login_required
@admin_required
def fee_item_create():
    if request.method == 'POST':
        # Get data from form
        name = request.form.get('name')
        description = request.form.get('description')
        amount_val = request.form.get('amount')

        try:
            # Create new FeeItem object
            new_fee = FeeItem(
                name=name,
                description=description, # Now matches updated model
                amount=Decimal(amount_val),
                is_active=True
            )
            db.session.add(new_fee)
            db.session.commit()
            flash(f"Fee '{name}' added successfully!", "success")
            return redirect(url_for('super_admin.settings'))
        except Exception as e:
            db.session.rollback()
            flash(f"Error saving to database: {str(e)}", "danger")
            return redirect(url_for('super_admin.settings'))
            
    return render_template('super_admin/fee_item_form.html')

@super_admin_bp.route('/fees/delete/<int:id>')
@login_required
@admin_required
def delete_fee_item(id):
    fee = FeeItem.query.get_or_404(id)
    try:
        db.session.delete(fee)
        db.session.commit()
        flash('Fee item deleted successfully', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Could not delete fee item. It might be linked to an existing invoice.', 'danger')
    
    return redirect(url_for('super_admin.settings'))

@super_admin_bp.route('/departments/add', methods=['GET', 'POST'])
@login_required
@super_admin_required
def add_department():
    if request.method == 'POST':
        name = request.form.get('name')
        code = request.form.get('code')
        description = request.form.get('description')

        if not name or not code:
            flash('Department name and code are required.', 'danger')
            return redirect(url_for('super_admin.add_department'))

        # Check if department already exists
        existing_department = Department.query.filter(
            (Department.name == name) | (Department.code == code)
        ).first()

        if existing_department:
            flash('Department with this name or code already exists.', 'warning')
            return redirect(url_for('super_admin.add_department'))

        department = Department(
            name=name,
            code=code,
            description=description
        )

        db.session.add(department)
        db.session.commit()

        flash('Department added successfully.', 'success')
        return redirect(url_for('super_admin.list_departments'))

    return render_template('departments/add.html')


@super_admin_bp.route('/departments')
@login_required
@super_admin_required
def list_departments():
    departments = Department.query.order_by(Department.name.asc()).all()
    return render_template('departments/list.html', departments=departments)


@super_admin_bp.route('/departments/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@super_admin_required
def edit_department(id):
    department = Department.query.get_or_404(id)
    
    if request.method == 'POST':
        name = request.form.get('name')
        code = request.form.get('code')
        description = request.form.get('description')

        if not name or not code:
            flash('Department name and code are required.', 'danger')
            return redirect(url_for('super_admin.edit_department', id=id))

        # Check if another department has the same name or code
        existing_department = Department.query.filter(
            Department.department_id != id,
            (Department.name == name) | (Department.code == code)
        ).first()

        if existing_department:
            flash('Another department with this name or code already exists.', 'warning')
            return redirect(url_for('super_admin.edit_department', id=id))

        department.name = name
        department.code = code
        department.description = description

        db.session.commit()
        flash('Department updated successfully.', 'success')
        return redirect(url_for('super_admin.list_departments'))

    return render_template('departments/edit.html', department=department)


@super_admin_bp.route('/departments/delete/<int:id>')
@login_required
@super_admin_required
def delete_department(id):
    department = Department.query.get_or_404(id)
    
    try:
        db.session.delete(department)
        db.session.commit()
        flash(f'Department "{department.name}" deleted successfully.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Cannot delete department. It may be in use by programs or other records. Error: {str(e)}', 'danger')
    
    return redirect(url_for('super_admin.list_departments'))