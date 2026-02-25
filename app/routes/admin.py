from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import current_user, login_required
from app.extensions import db
from app.models import (User, Student, Lecturer, Program, Subject, 
                        Enrollment, Result, Payment, Invoice, Admin,
                        Hostel, Room, StudentRoom, ProgramSubject)
from app.utils.decorators import admin_required
from app.utils.helpers import format_currency, hash_password, get_grade
from sqlalchemy import func, extract
from datetime import datetime, timedelta

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')

@admin_bp.route('/dashboard')
@login_required
@admin_required
def dashboard():
    """Redirect to unified dashboard"""
    return redirect(url_for('dashboard.dashboard'))

# ==================== STUDENT MANAGEMENT ====================

@admin_bp.route('/students')
@login_required
@admin_required
def students():
    """List all students with search and pagination"""
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '')
    program_id = request.args.get('program', type=int)
    year = request.args.get('year', type=int)

    # This ensures rows are returned as (Student, is_enrolled) tuples
    enrollment_exists = db.session.query(Enrollment.enrollment_id).filter(
        Enrollment.student_id == Student.id
    ).exists()

    query = db.session.query(Student, enrollment_exists.label('is_enrolled'))\
        .join(User, Student.user_id == User.user_id)\
        .outerjoin(Program, Student.program_id == Program.id)

    if search:
        query = query.filter(
            (Student.full_name.like(f'%{search}%')) |
            (Student.reg_number.like(f'%{search}%')) |
            (User.email.like(f'%{search}%'))
        )

    if program_id:
        query = query.filter(Student.program_id == program_id)

    if year:
        query = query.filter(Student.year_of_study == year)

    students = query.paginate(page=page, per_page=20, error_out=False)
    students_not_paginated = query.all()
    programs = Program.query.all()

    return render_template(
        'admin/students.html',
        students=students,
        search=search,
        programs=programs,
        selected_program=program_id,
        selected_year=year,
        students_not_paginated=students_not_paginated
    )

@admin_bp.route('/students/<int:student_id>')
@login_required
@admin_required
def student_detail(student_id):
    """View detailed student information"""
    student = Student.query.get_or_404(student_id)
    
    # Get enrollments
    enrollments = Enrollment.query.filter_by(student_id=student_id).join(Subject).all()
    
    # Get results
    results = Result.query.filter_by(student_id=student_id).join(Subject).all()
    
    # Get payments
    payments = Payment.query.filter_by(student_id=student_id).order_by(
        Payment.payment_date.desc()
    ).all()
    
    # Get invoices
    invoices = Invoice.query.filter_by(student_id=student_id).all()
    
    # Calculate totals
    total_paid = sum(float(p.amount) for p in payments)
    total_balance = sum(float(inv.balance) for inv in invoices)
    
    # Get room assignment
    room_assignment = StudentRoom.query.filter_by(
        student_id=student_id,
        check_out_date=None
    ).join(Room).join(Hostel).first()
    
    return render_template('admin/student_detail.html',
                         student=student,
                         enrollments=enrollments,
                         results=results,
                         payments=payments,
                         invoices=invoices,
                         total_paid=format_currency(total_paid),
                         total_balance=format_currency(total_balance),
                         room_assignment=room_assignment)

@admin_bp.route('/students/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add_student():
    """Add new student"""
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        full_name = request.form.get('full_name')
        reg_number = request.form.get('reg_number')
        program_id = request.form.get('program_id')
        year_of_study = request.form.get('year_of_study')
        
        # Validation
        if User.query.filter_by(username=username).first():
            flash('Username already exists.', 'danger')
            return redirect(url_for('admin.add_student'))
        
        if User.query.filter_by(email=email).first():
            flash('Email already exists.', 'danger')
            return redirect(url_for('admin.add_student'))
        
        if Student.query.filter_by(reg_number=reg_number).first():
            flash('Registration number already exists.', 'danger')
            return redirect(url_for('admin.add_student'))
        
        try:
            # Create user
            user = User(
                username=username,
                email=email,
                password_hash=hash_password(password),
                role='student',
                is_active=True
            )
            db.session.add(user)
            db.session.flush()
            
            # Create student
            student = Student(
                user_id=user.user_id,
                full_name=full_name,
                reg_number=reg_number,
                program_id=program_id,
                year_of_study=year_of_study,
                balance=0.00
            )
            db.session.add(student)
            db.session.commit()
            
            flash(f'Student {full_name} added successfully!', 'success')
            return redirect(url_for('admin.students'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error adding student: {str(e)}', 'danger')
    
    programs = Program.query.all()
    return render_template('admin/add_student.html', programs=programs)

@admin_bp.route('/students/<int:student_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_student(student_id):
    """Edit student information"""
    student = Student.query.get_or_404(student_id)
    
    if request.method == 'POST':
        student.full_name = request.form.get('full_name')
        student.reg_number = request.form.get('reg_number')
        student.program_id = request.form.get('program_id')
        student.year_of_study = request.form.get('year_of_study')
        student.user.email = request.form.get('email')
        
        try:
            db.session.commit()
            flash('Student information updated successfully!', 'success')
            return redirect(url_for('admin.student_detail', student_id=student_id))
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating student: {str(e)}', 'danger')
    
    programs = Program.query.all()
    return render_template('admin/edit_student.html', student=student, programs=programs)

@admin_bp.route('/students/<int:student_id>/toggle-status', methods=['POST'])
@login_required
@admin_required
def toggle_student_status(student_id):
    """Activate or deactivate student account"""
    student = Student.query.get_or_404(student_id)
    student.user.is_active = not student.user.is_active
    
    try:
        db.session.commit()
        status = 'activated' if student.user.is_active else 'deactivated'
        flash(f'Student account {status} successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error updating status: {str(e)}', 'danger')
    
    return redirect(url_for('admin.student_detail', student_id=student_id))

# ==================== ENROLLMENT MANAGEMENT ====================

@admin_bp.route('/enrollments')
@login_required
@admin_required
def enrollments():
    """List all enrollments"""
    page = request.args.get('page', 1, type=int)
    status = request.args.get('status', '')
    program_id = request.args.get('program', type=int)
    
    query = Enrollment.query.join(Student).join(Subject)
    
    if status:
        query = query.filter(Enrollment.status == status)
    
    if program_id:
        query = query.filter(Student.program_id == program_id)
    
    enrollments = query.order_by(Enrollment.enrollment_date.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    
    programs = Program.query.all()
    
    return render_template('admin/program_enrollments.html', 
                         enrollments=enrollments,
                         programs=programs,
                         selected_status=status,
                         selected_program=program_id)

@admin_bp.route('/enrollments/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add_enrollment():
    """Enroll student in a course"""
    if request.method == 'POST':
        student_id = request.form.get('student_id')
        subject_id = request.form.get('subject_id')
        
        # Check if already enrolled
        existing = Enrollment.query.filter_by(
            student_id=student_id,
            subject_id=subject_id
        ).first()
        
        if existing:
            flash('Student is already enrolled in this course.', 'warning')
        else:
            enrollment = Enrollment(
                student_id=student_id,
                subject_id=subject_id,
                status='enrolled'
            )
            db.session.add(enrollment)
            db.session.commit()
            flash('Student enrolled successfully!', 'success')
        
        return redirect(url_for('admin.enrollments'))
    
    students = Student.query.join(User).filter(User.is_active == True).all()
    subjects = Subject.query.all()
    
    return render_template('admin/add_enrollment.html', 
                         students=students, 
                         subjects=subjects)

# ==================== PAYMENT & INVOICE MANAGEMENT ====================

@admin_bp.route('/payments')
@login_required
@admin_required
def payments():
    """List all payments"""
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '')
    
    query = Payment.query.join(Student)
    
    if search:
        query = query.filter(
            (Student.full_name.like(f'%{search}%')) |
            (Student.reg_number.like(f'%{search}%'))
        )
    
    payments = query.order_by(Payment.payment_date.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    
    # Calculate total
    total_payments = db.session.query(func.sum(Payment.amount)).scalar() or 0
    
    return render_template('payment/payments.html', 
                         payments=payments,
                         search=search,
                         total_payments=format_currency(total_payments))

@admin_bp.route('/payments/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add_payment():
    """Record new payment"""
    if request.method == 'POST':
        student_id = request.form.get('student_id')
        amount = float(request.form.get('amount'))
        payment_date = datetime.strptime(request.form.get('payment_date'), '%Y-%m-%d').date()
        description = request.form.get('description')
        
        try:
            payment = Payment(
                student_id=student_id,
                amount=amount,
                payment_date=payment_date,
                description=description
            )
            db.session.add(payment)
            
            # Update student balance
            student = Student.query.get(student_id)
            student.balance = float(student.balance) - amount
            
            # Update invoices
            unpaid_invoices = Invoice.query.filter_by(
                student_id=student_id
            ).filter(Invoice.balance > 0).order_by(Invoice.issue_date).all()
            
            remaining_amount = amount
            for invoice in unpaid_invoices:
                if remaining_amount <= 0:
                    break
                
                if remaining_amount >= float(invoice.balance):
                    remaining_amount -= float(invoice.balance)
                    invoice.paid_amount = invoice.total_amount
                    invoice.balance = 0
                    invoice.status = 'paid'
                else:
                    invoice.paid_amount = float(invoice.paid_amount) + remaining_amount
                    invoice.balance = float(invoice.balance) - remaining_amount
                    invoice.status = 'partial'
                    remaining_amount = 0
            
            db.session.commit()
            flash(f'Payment of {format_currency(amount)} recorded successfully!', 'success')
            return redirect(url_for('admin.payments'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error recording payment: {str(e)}', 'danger')
    
    students = Student.query.join(User).filter(User.is_active == True).all()
    return render_template('admin/add_payment.html', students=students)

@admin_bp.route('/invoices')
@login_required
@admin_required
def invoices():
    """List all invoices"""
    page = request.args.get('page', 1, type=int)
    status = request.args.get('status', '')
    invoice_type = request.args.get('type', '')
    
    query = Invoice.query.join(Student)
    
    if status:
        query = query.filter(Invoice.status == status)
    
    if invoice_type:
        query = query.filter(Invoice.invoice_type == invoice_type)
    
    invoices = query.order_by(Invoice.issue_date.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    
    # Calculate totals
    total_amount = db.session.query(func.sum(Invoice.total_amount)).scalar() or 0
    total_paid = db.session.query(func.sum(Invoice.paid_amount)).scalar() or 0
    total_balance = db.session.query(func.sum(Invoice.balance)).scalar() or 0
    
    return render_template('admin/invoices.html', 
                         invoices=invoices,
                         status=status,
                         invoice_type=invoice_type,
                         total_amount=format_currency(total_amount),
                         total_paid=format_currency(total_paid),
                         total_balance=format_currency(total_balance))

@admin_bp.route('/invoices/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add_invoice():
    """Create new invoice"""
    if request.method == 'POST':
        student_id = request.form.get('student_id')
        invoice_type = request.form.get('invoice_type')
        total_amount = float(request.form.get('total_amount'))
        due_date = datetime.strptime(request.form.get('due_date'), '%Y-%m-%d').date()
        
        try:
            invoice = Invoice(
                student_id=student_id,
                invoice_type=invoice_type,
                total_amount=total_amount,
                paid_amount=0.00,
                balance=total_amount,
                due_date=due_date,
                status='unpaid'
            )
            db.session.add(invoice)
            
            # Update student balance
            student = Student.query.get(student_id)
            student.balance = float(student.balance) + total_amount
            
            db.session.commit()
            flash('Invoice created successfully!', 'success')
            return redirect(url_for('admin.invoices'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error creating invoice: {str(e)}', 'danger')
    
    students = Student.query.join(User).filter(User.is_active == True).all()
    return render_template('admin/add_invoice.html', students=students)

@admin_bp.route('/invoices/<int:invoice_id>')
@login_required
@admin_required
def invoice_detail(invoice_id):
    """View invoice details"""
    invoice = Invoice.query.get_or_404(invoice_id)
    return render_template('admin/invoice_detail.html', invoice=invoice)

# ==================== REPORTS ====================

@admin_bp.route('/reports')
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
    
    # Outstanding balance
    outstanding_balance = db.session.query(func.sum(Invoice.balance)).filter(
        Invoice.status != 'paid'
    ).scalar() or 0
    
    return render_template('admin/reports.html',
                         total_students=total_students,
                         datetime=datetime,
                         active_students=active_students,
                         program_stats=program_stats,
                         monthly_revenue=format_currency(monthly_revenue),
                         yearly_revenue=format_currency(yearly_revenue),
                         outstanding_balance=format_currency(outstanding_balance))

# ==================== SETTINGS ====================

@admin_bp.route('/settings')
@login_required
@admin_required
def settings():
    """Admin settings page"""
    admin_info = Admin.query.filter_by(user_id=current_user.user_id).first()
    return render_template('admin/settings.html', admin_info=admin_info)

@admin_bp.route('/profile', methods=['GET', 'POST'])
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

# ==================== API ENDPOINTS ====================

@admin_bp.route('/api/students/search')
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

@admin_bp.route('/api/dashboard-stats')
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