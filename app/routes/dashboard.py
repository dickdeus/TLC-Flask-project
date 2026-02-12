# Add this route to your routes/dashboard.py or create a new dashboard blueprint

from flask import Blueprint, render_template
from flask_login import login_required, current_user
from app.models import (
    Student, Lecturer, Program, Subject, User, Enrollment,
    Payment, Invoice, Room, Hostel, StudentRoom
)
from app.extensions import db
from sqlalchemy import func, extract
from datetime import datetime, timedelta
from decimal import Decimal

dashboard_bp = Blueprint('dashboard', __name__)

@dashboard_bp.route('/dashboard')
@login_required
def dashboard():
    """Unified dashboard for all user roles"""
    
    # Redirect based on role
    if current_user.role == 'student':
        return redirect(url_for('student.dashboard'))
    elif current_user.role == 'lecturer':
        return redirect(url_for('lecturer.dashboard'))
    elif current_user.role in ['admin', 'super_admin']:
        return render_super_admin_dashboard()
    else:
        abort(403)

def render_super_admin_dashboard():
    """Render super admin dashboard with comprehensive statistics"""
    
    now = datetime.now()
    current_month = now.month
    current_year = now.year
    
    # ==================== BASIC STATISTICS ====================
    
    # Student Statistics
    total_students = Student.query.count()
    active_students = Student.query.join(User).filter(User.is_active == True).count()
    
    # Lecturer Statistics
    total_lecturers = Lecturer.query.count()
    active_lecturers = Lecturer.query.join(User).filter(User.is_active == True).count()
    
    # Program Statistics
    total_programs = Program.query.count()
    total_subjects = Subject.query.count()
    
    # Financial Statistics
    outstanding_balance = db.session.query(func.sum(Invoice.balance)).filter(
        Invoice.status != 'paid'
    ).scalar() or 0
    
    unpaid_invoices = Invoice.query.filter(Invoice.status == 'unpaid').count()
    
    # Monthly Revenue
    monthly_revenue = db.session.query(func.sum(Payment.amount)).filter(
        extract('month', Payment.payment_date) == current_month,
        extract('year', Payment.payment_date) == current_year,
        Payment.status == 'completed'
    ).scalar() or 0
    
    monthly_payments = Payment.query.filter(
        extract('month', Payment.payment_date) == current_month,
        extract('year', Payment.payment_date) == current_year
    ).count()
    
    # User Statistics
    total_users = User.query.count()
    active_users = User.query.filter(User.is_active == True).count()
    
    # ==================== HOSTEL STATISTICS ====================
    
    total_beds = db.session.query(func.sum(Room.capacity)).scalar() or 0
    occupied_beds = db.session.query(func.sum(Room.occupants)).scalar() or 0
    hostel_occupancy = round((occupied_beds / total_beds * 100), 2) if total_beds > 0 else 0
    
    # ==================== ENROLLMENT STATISTICS ====================
    
    total_enrollments = Enrollment.query.count()
    active_enrollments = Enrollment.query.filter(Enrollment.status == 'enrolled').count()
    
    # ==================== ALERTS & NOTIFICATIONS ====================
    
    # Students with high balance (>100,000 TZS)
    students_with_high_balance = Student.query.filter(Student.balance > 100000).count()
    
    # Pending enrollments (if you have a pending status)
    pending_enrollments = Enrollment.query.filter(Enrollment.status == 'pending').count()
    
    # Rooms near capacity (90% or more)
    rooms_near_capacity = Room.query.filter(
        Room.occupants >= (Room.capacity * 0.9)
    ).count()
    
    # Inactive accounts
    inactive_accounts = User.query.filter(User.is_active == False).count()
    
    # ==================== RECENT ACTIVITIES ====================
    
    recent_activities = []
    
    # Recent student registrations
    recent_students = Student.query.join(User).order_by(
        User.date_created.desc()
    ).limit(5).all()
    
    for student in recent_students:
        recent_activities.append({
            'icon': 'bi-person-plus',
            'color': 'primary',
            'description': f'New student registered: {student.full_name}',
            'user_name': student.full_name,
            'time': student.user.created_at.strftime('%b %d, %I:%M %p') if hasattr(student.user, 'created_at') else 'Recently',
            'status': 'Registered',
            'status_color': 'success'
        })
    
    # Recent payments
    recent_payments = Payment.query.filter(
        Payment.status == 'completed'
    ).order_by(Payment.payment_date.desc()).limit(5).all()
    
    for payment in recent_payments:
        recent_activities.append({
            'icon': 'bi-cash-coin',
            'color': 'success',
            'description': f'Payment received: TZS {payment.amount:,.0f}',
            'user_name': payment.student.full_name if payment.student else 'N/A',
            'time': payment.payment_date.strftime('%b %d, %I:%M %p'),
            'status': 'Completed',
            'status_color': 'success'
        })
    
    # Sort activities by time (most recent first)
    recent_activities.sort(key=lambda x: x['time'], reverse=True)
    recent_activities = recent_activities[:10]  # Limit to 10
    
    # ==================== CHART DATA ====================
    
    # Enrollment trends (last 6 months)
    enrollment_months = []
    enrollment_data = []
    
    for i in range(5, -1, -1):
        month_date = now - timedelta(days=30*i)
        month_name = month_date.strftime('%b %Y')
        
        count = Enrollment.query.filter(
            extract('month', Enrollment.enrollment_date) == month_date.month,
            extract('year', Enrollment.enrollment_date) == month_date.year
        ).count()
        
        enrollment_months.append(month_name)
        enrollment_data.append(count)
    
    # Program distribution
    program_stats = db.session.query(
        Program.program_name,
        func.count(Student.id).label('count')
    ).outerjoin(Student).group_by(Program.program_name).all()
    
    program_names = [p[0] for p in program_stats]
    program_counts = [p[1] for p in program_stats]
    
    # ==================== COMPILE STATISTICS ====================
    
    stats = {
        'total_students': total_students,
        'active_students': active_students,
        'total_lecturers': total_lecturers,
        'active_lecturers': active_lecturers,
        'total_programs': total_programs,
        'total_subjects': total_subjects,
        'outstanding_balance': outstanding_balance,
        'unpaid_invoices': unpaid_invoices,
        'monthly_revenue': monthly_revenue,
        'monthly_payments': monthly_payments,
        'total_users': total_users,
        'active_users': active_users,
        'hostel_occupancy': hostel_occupancy,
        'occupied_beds': occupied_beds,
        'total_beds': total_beds,
        'total_enrollments': total_enrollments,
        'active_enrollments': active_enrollments,
        'students_with_high_balance': students_with_high_balance,
        'pending_enrollments': pending_enrollments,
        'rooms_near_capacity': rooms_near_capacity,
        'inactive_accounts': inactive_accounts
    }
    
    return render_template(
        'super_admin/dashboard.html',
        stats=stats,
        recent_activities=recent_activities,
        enrollment_months=enrollment_months,
        enrollment_data=enrollment_data,
        program_names=program_names,
        program_counts=program_counts,
        now=now
    )

