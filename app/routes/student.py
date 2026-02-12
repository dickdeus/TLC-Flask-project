from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app.extensions import db
from app.models import (Student, Result, Program, Enrollment, Subject, 
                        Payment, Invoice, StudentRoom, Room, Hostel,
                        LecturerSubject, Lecturer, User, AccommodationStatus)
from app.utils.decorators import student_required
from app.utils.helpers import get_grade
from datetime import datetime, date
from decimal import Decimal
from sqlalchemy import func

student_bp = Blueprint('student', __name__, url_prefix='/student')


# ===== HELPER FUNCTIONS FOR STUDENTS =====
def calculate_hostel_fee_for_student(student):
    """Calculate hostel fee based on student's accommodation status and duration"""
    
    # Check accommodation status
    if not student.accommodation_status:
        return Decimal('0.00')
    
    accommodation = AccommodationStatus.query.get(student.accommodation_status)
    if not accommodation or accommodation.status_name.lower() != 'hostel':
        return Decimal('0.00')
    
    # Check if student has active room assignment
    active_room = StudentRoom.query.filter_by(
        student_id=student.id,
        check_out_date=None
    ).first()
    
    if not active_room:
        return Decimal('0.00')
    
    # Base monthly fee
    MONTHLY_FEE = Decimal('30000.00')
    
    # Calculate months from check-in date to now
    check_in_date = active_room.check_in_date
    today = datetime.now()
    
    # Calculate months (minimum 1 month)
    months_diff = (today.year - check_in_date.year) * 12 + (today.month - check_in_date.month)
    months = max(months_diff, 1)
    
    # If student's program has duration, use that as max
    if student.program and student.program.duration_years:
        max_months = student.program.duration_years * 12
        if student.program.duration_months:
            max_months += student.program.duration_months
        months = min(months, max_months)
    
    total_fee = MONTHLY_FEE * months
    return total_fee


def calculate_academic_fee_for_student(student):
    """Get academic fee from student's program"""
    if not student.program:
        return Decimal('0.00')
    
    return Decimal(str(student.program.amount or 0))


def get_student_financial_summary_for_student(student):
    """Get complete financial summary for a student"""
    
    # Academic Fees
    academic_total = calculate_academic_fee_for_student(student)
    academic_invoices = Invoice.query.filter_by(
        student_id=student.id,
        invoice_type='academic'
    ).all()
    academic_paid = sum(inv.paid_amount for inv in academic_invoices)
    academic_balance = academic_total - academic_paid
    
    # Hostel Fees
    hostel_total = calculate_hostel_fee_for_student(student)
    hostel_invoices = Invoice.query.filter_by(
        student_id=student.id,
        invoice_type='hostel'
    ).all()
    hostel_paid = sum(inv.paid_amount for inv in hostel_invoices)
    hostel_balance = hostel_total - hostel_paid
    
    # Overall Summary
    total_fees = academic_total + hostel_total
    total_paid = academic_paid + hostel_paid
    total_balance = total_fees - total_paid
    
    return {
        'academic': {
            'total': academic_total,
            'paid': academic_paid,
            'balance': academic_balance,
            'invoices': academic_invoices
        },
        'hostel': {
            'total': hostel_total,
            'paid': hostel_paid,
            'balance': hostel_balance,
            'invoices': hostel_invoices
        },
        'overall': {
            'total': total_fees,
            'paid': total_paid,
            'balance': total_balance
        }
    }


# ===== STUDENT DASHBOARD =====
@student_bp.route('/dashboard')
@login_required
@student_required
def dashboard():
    """Student dashboard with comprehensive overview"""
    student = Student.query.filter_by(user_id=current_user.user_id).first()
    
    if not student:
        flash('Student profile not found.', 'danger')
        return redirect(url_for('main.index'))
    
    # Get enrolled courses
    enrollments = Enrollment.query.filter_by(
        student_id=student.id,
        status='enrolled'
    ).join(Subject).all()
    total_courses = len(enrollments)
    
    # Get results
    results = Result.query.filter_by(student_id=student.id).join(Subject).order_by(
        Result.exam_date.desc()
    ).all()
    
    # Calculate statistics
    total_score = 0
    passed_count = 0
    failed_count = 0
    
    for result in results:
        if result.score:
            total_score += float(result.score)
            if result.grade in ['A', 'B', 'C', 'D']:
                passed_count += 1
            else:
                failed_count += 1
    
    average_score = round(total_score / len(results), 2) if results else 0
    recent_results = results[:5]
    
    # Get financial summary
    financial_summary = get_student_financial_summary_for_student(student)
    
    # Get recent payments
    recent_payments = Payment.query.filter_by(
        student_id=student.id
    ).order_by(Payment.payment_date.desc()).limit(3).all()
    
    # Get current room assignment
    current_room = StudentRoom.query.filter_by(
        student_id=student.id,
        check_out_date=None
    ).join(Room).join(Hostel).first()
    
    return render_template('student/dashboard.html',
                         student=student,
                         enrollments=enrollments,
                         total_courses=total_courses,
                         results=results,
                         recent_results=recent_results,
                         average_score=average_score,
                         passed_count=passed_count,
                         failed_count=failed_count,
                         financial_summary=financial_summary,
                         recent_payments=recent_payments,
                         current_room=current_room)


# ===== MY COURSES =====
@student_bp.route('/courses')
@login_required
@student_required
def courses():
    """View enrolled courses"""
    student = Student.query.filter_by(user_id=current_user.user_id).first()
    
    if not student:
        flash('Student profile not found.', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    # Get all enrollments with subject details
    enrollments = Enrollment.query.filter_by(student_id=student.id).join(Subject).all()
    
    # Group by year and semester if available
    from app.models import ProgramSubject
    courses_by_semester = {}
    
    for enrollment in enrollments:
        # Try to get program subject info
        ps = ProgramSubject.query.filter_by(
            program_id=student.program_id,
            subject_id=enrollment.subject_id
        ).first()
        
        if ps:
            key = f"Year {ps.year} - Semester {ps.semester}"
        else:
            key = "Other Courses"
        
        if key not in courses_by_semester:
            courses_by_semester[key] = []
        
        courses_by_semester[key].append({
            'enrollment': enrollment,
            'subject': enrollment.subject,
            'year': ps.year if ps else None,
            'semester': ps.semester if ps else None
        })
    
    return render_template('student/courses.html',
                         student=student,
                         courses_by_semester=courses_by_semester,
                         total_courses=len(enrollments))


# ===== MY RESULTS =====
@student_bp.route('/results')
@login_required
@student_required
def results():
    """View exam results"""
    student = Student.query.filter_by(user_id=current_user.user_id).first()
    
    if not student:
        flash('Student profile not found.', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    # Get all results
    results = Result.query.filter_by(student_id=student.id).join(Subject).order_by(
        Result.exam_date.desc()
    ).all()
    
    # Calculate statistics
    total_score = 0
    passed = 0
    failed = 0
    
    for result in results:
        total_score += result.score
        if result.grade in ['A', 'B', 'C', 'D']:
            passed += 1
        else:
            failed += 1
    
    average_score = round(total_score / len(results), 2) if results else 0
    
    # Group results by semester/year if possible
    from app.models import ProgramSubject
    results_by_semester = {}
    
    for result in results:
        ps = ProgramSubject.query.filter_by(
            program_id=student.program_id,
            subject_id=result.subject_id
        ).first()
        
        if ps:
            key = f"Year {ps.year} - Semester {ps.semester}"
        else:
            key = "Other Results"
        
        if key not in results_by_semester:
            results_by_semester[key] = []
        
        results_by_semester[key].append(result)
    
    return render_template('student/results.html',
                         student=student,
                         results_by_semester=results_by_semester,
                         average_score=average_score,
                         passed=passed,
                         failed=failed,
                         total_results=len(results))


# ===== PAYMENTS & INVOICES (ENHANCED) =====
@student_bp.route('/payments')
@login_required
@student_required
def payments():
    """View payment history and invoices with financial summary"""
    student = Student.query.filter_by(user_id=current_user.user_id).first()
    
    if not student:
        flash('Student profile not found.', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    # Get financial summary using helper function
    summary = get_student_financial_summary_for_student(student)
    
    # Get payment history
    payments = Payment.query.filter_by(student_id=student.id).order_by(
        Payment.payment_date.desc()
    ).all()
    
    # Get all invoices
    invoices = Invoice.query.filter_by(student_id=student.id).order_by(
        Invoice.issue_date.desc()
    ).all()
    
    # Get unpaid invoices
    unpaid_invoices = [inv for inv in invoices if inv.status != 'paid']
    today = date.today()
    
    return render_template('student/payments.html',
                         student=student,
                         summary=summary,
                         payments=payments,
                         invoices=invoices,
                         today=today,
                         unpaid_invoices=unpaid_invoices)


# ===== VIEW INVOICE =====
@student_bp.route('/invoice/<int:invoice_id>')
@login_required
@student_required
def view_invoice(invoice_id):
    """View specific invoice details"""
    student = Student.query.filter_by(user_id=current_user.user_id).first()
    
    if not student:
        flash('Student profile not found.', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    invoice = Invoice.query.filter_by(
        id=invoice_id,
        student_id=student.id
    ).first_or_404()
    
    # Get related payments
    invoice_payments = Payment.query.filter_by(
        invoice_id=invoice.id
    ).order_by(Payment.payment_date.desc()).all()
    
    return render_template('student/invoice_detail.html',
                         student=student,
                         invoice=invoice,
                         datetime=datetime,
                         invoice_payments=invoice_payments)


# ===== ACCOMMODATION =====
@student_bp.route('/accommodation')
@login_required
@student_required
def accommodation():
    """View accommodation information"""
    student = Student.query.filter_by(user_id=current_user.user_id).first()
    
    if not student:
        flash('Student profile not found.', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    # Get current room assignment
    current_assignment = StudentRoom.query.filter_by(
        student_id=student.id,
        check_out_date=None
    ).join(Room).join(Hostel).first()
    
    # Get room history
    room_history = StudentRoom.query.filter_by(
        student_id=student.id
    ).join(Room).join(Hostel).order_by(StudentRoom.check_in_date.desc()).all()
    
    # Get available rooms if not assigned
    available_rooms = Room.query.join(Hostel).filter(
        Room.capacity > Room.occupants
    ).all()
    
    return render_template('student/accommodation.html',
                         student=student,
                         current_assignment=current_assignment,
                         room_history=room_history,
                         available_rooms=available_rooms)


# ===== TIMETABLE =====
@student_bp.route('/timetable')
@login_required
@student_required
def timetable():
    """View class timetable"""
    student = Student.query.filter_by(user_id=current_user.user_id).first()
    
    if not student:
        flash('Student profile not found.', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    # Get enrolled subjects
    enrollments = Enrollment.query.filter_by(
        student_id=student.id,
        status='enrolled'
    ).join(Subject).all()
    
    # Get lecturers for each subject
    subject_lecturers = {}
    
    for enrollment in enrollments:
        lecturer_subject = LecturerSubject.query.filter_by(
            subject_id=enrollment.subject_id
        ).join(Lecturer).first()
        
        if lecturer_subject:
            subject_lecturers[enrollment.subject_id] = lecturer_subject.lecturer
    
    return render_template('student/timetable.html',
                         student=student,
                         enrollments=enrollments,
                         subject_lecturers=subject_lecturers)


# ===== STUDENT PROFILE =====
@student_bp.route('/profile', methods=['GET', 'POST'])
@login_required
@student_required
def profile():
    """View and edit student profile"""
    student = Student.query.filter_by(user_id=current_user.user_id).first()
    
    if not student:
        flash('Student profile not found.', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    if request.method == 'POST':
        # Update allowed fields only
        student.full_name = request.form.get('full_name')
        student.email = request.form.get('email')
        student.phone = request.form.get('phone')
        
        # Update user email if exists
        if student.user:
            student.user.email = request.form.get('email')
        
        # Update password if provided
        new_password = request.form.get('new_password')
        if new_password and student.user:
            from werkzeug.security import generate_password_hash
            student.user.password_hash = generate_password_hash(new_password)
        
        try:
            db.session.commit()
            flash('Profile updated successfully!', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating profile: {str(e)}', 'danger')
        
        return redirect(url_for('student.profile'))
    
    # Get additional information
    program = Program.query.get(student.program_id) if student.program_id else None
    
    # Get current room
    current_room = StudentRoom.query.filter_by(
        student_id=student.id,
        check_out_date=None
    ).join(Room).join(Hostel).first()
    
    # Get enrollment count
    enrollment_count = Enrollment.query.filter_by(student_id=student.id).count()
    
    return render_template('student/profile.html',
                         student=student,
                         program=program,
                         current_room=current_room,
                         enrollment_count=enrollment_count)


# ===== ANNOUNCEMENTS =====
@student_bp.route('/announcements')
@login_required
@student_required
def announcements():
    """View announcements"""
    student = Student.query.filter_by(user_id=current_user.user_id).first()
    
    if not student:
        flash('Student profile not found.', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    # This is a placeholder - implement Announcement model if needed
    announcements = []
    
    return render_template('student/announcements.html',
                         student=student,
                         announcements=announcements)


# ===== HELP & SUPPORT =====
@student_bp.route('/help')
@login_required
@student_required
def help():
    """Help and support page"""
    student = Student.query.filter_by(user_id=current_user.user_id).first()
    
    if not student:
        flash('Student profile not found.', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    return render_template('student/help.html', student=student)