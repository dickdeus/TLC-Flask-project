from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app.extensions import db
import re
from app.models import (
    Program,
    Subject,
    ProgramSubject,
    Student,
    Lecturer,
    LecturerSubject,
    User,
    SettingAmount,
    Department,
    YearOfStudy,
    Semester
)
from app.utils.decorators import admin_required
from sqlalchemy import func

program_bp = Blueprint('program', __name__)

# ==================== PROGRAM ROUTES ====================

@program_bp.route('/')
@login_required
@admin_required
def programs():
    """List all programs"""
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '')
    
    query = Program.query
    
    if search:
        query = query.filter(
            (Program.program_name.like(f'%{search}%')) |
            (Program.department.like(f'%{search}%'))
        )
    
    programs = query.order_by(Program.program_name).paginate(
        page=page, per_page=20, error_out=False
    )
    
    # Get student count and subject count for each program
    program_stats = []
    for program in programs.items:
        student_count = Student.query.filter_by(program_id=program.id).count()  # Changed
        subject_count = ProgramSubject.query.filter_by(program_id=program.id).count()  # Changed
        program_stats.append({
            'program': program,
            'student_count': student_count,
            'subject_count': subject_count
        })
    
    return render_template('admin/programs.html', 
                         programs=programs,
                         program_stats=program_stats,
                         search=search)

@program_bp.route('/<int:id>')
@login_required
@admin_required
def program_detail(id):
    """View program details"""
    program = Program.query.get_or_404(id)
    students = Student.query.filter_by(program_id=program.id).all()

    program_subjects = (
        ProgramSubject.query
        .filter_by(program_id=program.id)
        .join(Subject)
        .order_by(ProgramSubject.year, ProgramSubject.semester)
        .all()
    )

    subjects_by_year = {}

    for ps in program_subjects:
        year = ps.year or 1
        semester = ps.semester or 1
        key = f"Year {year} - Semester {semester}"
        subjects_by_year.setdefault(key, []).append(ps)

    # 🔥 SORT SUBJECTS BY NUMBER IN SUBJECT CODE
    def subject_code_number(ps):
        if not ps.subject or not ps.subject.subject_code:
            return 0
        match = re.search(r'(\d+)$', ps.subject.subject_code)
        return int(match.group(1)) if match else 0

    for key in subjects_by_year:
        subjects_by_year[key].sort(key=subject_code_number)

    total_subjects = len(program_subjects)

    return render_template(
        'admin/program_detail.html',
        program=program,
        students=students,
        subjects_by_year=subjects_by_year,
        total_subjects=total_subjects
    )

# ===== UPDATED PROGRAM ROUTES =====

@program_bp.route('/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add_program():
    all_amounts = SettingAmount.query.order_by(SettingAmount.amount.asc()).all()
    departments = Department.query.order_by(Department.name.asc()).all()
    
    if request.method == 'POST':
        # 1. Initialize variables with default values FIRST
        dept_name = "General" 
        program_name = request.form.get('program_name')
        department_id = request.form.get('department_id')
        
        # Capture the radio button selection
        duration_choice = request.form.get('duration_type') 
        duration_type = 'short course' if duration_choice == 'months' else 'long course'
        
        duration_years = request.form.get('duration_years', type=int, default=0)
        duration_months = request.form.get('duration_months', type=int, default=0)
        description = request.form.get('description')
        amount_id = request.form.get('amount_id', type=int)

        # 2. Try to update dept_name if ID exists
        if department_id:
            # IMPORTANT: Check if your PK is 'department_id' or just 'id'
            dept_obj = Department.query.filter_by(department_id=department_id).first()
            if dept_obj:
                dept_name = dept_obj.name
        
        # 3. Get Amount Value
        selected_amount = SettingAmount.query.get(amount_id)
        amount_value = float(selected_amount.amount) if selected_amount else 0.0
        
        # ... (Validation code) ...

        try:
            program = Program(
                program_name=program_name,
                department=dept_name,       # Now dept_name is guaranteed to exist
                duration_type=duration_type, 
                duration_years=duration_years,
                duration_months=duration_months,
                description=description,
                amount=amount_value
            )
            db.session.add(program)
            db.session.commit()
            flash(f'Program "{program_name}" added successfully!', 'success')
            return redirect(url_for('program.programs'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error adding program: {str(e)}', 'danger')
    
    return render_template('admin/add_program.html', all_amounts=all_amounts, departments=departments)

@program_bp.route('/<int:id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_program(id):
    """Edit program"""
    program = Program.query.get_or_404(id)
    all_amounts = SettingAmount.query.order_by(SettingAmount.amount.asc()).all()
    
    if request.method == 'POST':
        program.program_name = request.form.get('program_name')
        program.department = request.form.get('department')
        program.duration_years = request.form.get('duration_years', type=int, default=0)
        program.duration_months = request.form.get('duration_months', type=int, default=0)
        program.description = request.form.get('description')
        amount_id = request.form.get('amount_id', type=int)
        
        # Validate duration
        if not program.duration_years and not program.duration_months:
            flash('Program must have a duration (years or months).', 'danger')
            return render_template('admin/edit_program.html', program=program, all_amounts=all_amounts)
        
        # Get the actual amount from the selected SettingAmount
        if amount_id:
            selected_amount = SettingAmount.query.get(amount_id)
            if selected_amount:
                program.amount = float(selected_amount.amount)
            else:
                flash('Invalid amount selected.', 'danger')
                return render_template('admin/edit_program.html', program=program, all_amounts=all_amounts)
        
        # Validate amount
        if program.amount and program.amount < 0:
            flash('Program amount cannot be negative.', 'danger')
            return render_template('admin/edit_program.html', program=program, all_amounts=all_amounts)
        
        try:
            db.session.commit()
            flash('Program updated successfully!', 'success')
            return redirect(url_for('program.program_detail', id=id))
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating program: {str(e)}', 'danger')
    
    return render_template('admin/edit_program.html', program=program, all_amounts=all_amounts)

@program_bp.route('/<int:id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_program(id):
    """Delete program"""
    program = Program.query.get_or_404(id)
    
    # Check if there are students in this program
    student_count = Student.query.filter_by(program_id=program.id).count()  # Changed
    if student_count > 0:
        flash(f'Cannot delete program. {student_count} students are enrolled in this program.', 'danger')
        return redirect(url_for('program.program_detail', id=id))
    
    try:
        # Delete program subjects
        ProgramSubject.query.filter_by(program_id=program.id).delete()  # Changed
        
        db.session.delete(program)
        db.session.commit()
        flash('Program deleted successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting program: {str(e)}', 'danger')
    
    return redirect(url_for('program.programs'))

# ==================== SUBJECT MANAGEMENT FOR PROGRAMS ====================

@program_bp.route('/<int:id>/subjects')
@login_required
@admin_required
def manage_program_subjects(id):
    """Manage subjects for a program - Main page"""
    program = Program.query.get_or_404(id)

    # Get all subjects assigned to this program
    program_subjects = (
        ProgramSubject.query
        .filter_by(program_id=program.id)
        .join(Subject)
        .order_by(ProgramSubject.year, ProgramSubject.semester)
        .all()
    )

    # Group subjects by year and semester
    subjects_by_year = {}

    for ps in program_subjects:
        year = ps.year or 1
        semester = ps.semester or 1
        key = (year, semester)

        subjects_by_year.setdefault(key, []).append(ps)

    # 🔥 SORT SUBJECTS BY NUMBER IN SUBJECT CODE (COM-1, COM-2, ...)
    def subject_code_number(ps):
        """
        Extracts number from subject code like COM-12 -> 12
        """
        if not ps.subject or not ps.subject.subject_code:
            return 0
        match = re.search(r'(\d+)$', ps.subject.subject_code)
        return int(match.group(1)) if match else 0

    for key in subjects_by_year:
        subjects_by_year[key].sort(key=subject_code_number)

    # Get available subjects (NOT assigned)
    assigned_subject_ids = [ps.subject_id for ps in program_subjects]

    if assigned_subject_ids:
        available_subjects = Subject.query.filter(
            ~Subject.id.in_(assigned_subject_ids)
        ).order_by(Subject.subject_code).all()
    else:
        available_subjects = Subject.query.order_by(Subject.subject_code).all()

    return render_template(
        'admin/manage_program_subjects.html',
        program=program,
        subjects_by_year=subjects_by_year,
        available_subjects=available_subjects,
        total_subjects=len(program_subjects)
    )

@program_bp.route('/<int:id>/subjects/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add_program_subject(id):
    """Add subject to program with logic for short courses"""
    program = Program.query.get_or_404(id)

    if request.method == 'POST':
        subject_id = request.form.get('subject_id')
        is_core = request.form.get('is_core') == 'on'

        # --- LOGIC FOR SHORT COURSES ---
        current_duration = program.duration_type.lower().strip() if program.duration_type else ""

        if 'short' in current_duration or 'module' in current_duration:
            # Short course: default to Year 1, no semester
            year = 1
            semester = None
        else:
            # Regular course: get year and semester from form
            year_id = request.form.get('year_id', type=int)
            semester_id = request.form.get('semester_id', type=int)
            
            # Validation: Ensure they didn't leave year/semester blank
            if not year_id or not semester_id:
                flash("Year and Semester are required for standard programs.", "danger")
                return redirect(request.referrer)
            
            # Get the actual year number and semester number from settings
            year_obj = YearOfStudy.query.get(year_id)
            semester_obj = Semester.query.get(semester_id)
            
            if not year_obj or not semester_obj:
                flash("Invalid year or semester selected.", "danger")
                return redirect(request.referrer)
            
            # Use year_number and semester_number from the objects
            year = year_obj.year_number
            semester = semester_obj.semester_number

        # Convert empty subject to None
        if not subject_id:
            flash("Please select a subject before submitting.", "danger")
            return redirect(request.referrer)

        # Convert subject_id to integer
        try:
            subject_id = int(subject_id)
        except ValueError:
            flash("Invalid subject ID.", "danger")
            return redirect(request.referrer)

        # Check if subject already assigned
        existing = ProgramSubject.query.filter_by(
            program_id=program.id,
            subject_id=subject_id
        ).first()

        if existing:
            flash('Subject is already assigned to this program.', 'warning')
            return redirect(url_for('program.add_program_subject', id=id))

        # Add subject safely
        try:
            program_subject = ProgramSubject(
                program_id=program.id,
                subject_id=subject_id,
                year=year,
                semester=semester,
                is_core=is_core
            )
            db.session.add(program_subject)
            db.session.commit()
            flash('Subject added to program successfully!', 'success')
            return redirect(url_for('program.manage_program_subjects', id=id))
        except Exception as e:
            db.session.rollback()
            flash(f"Error adding subject: {str(e)}", "danger")
            import traceback
            traceback.print_exc()  # Print full error to console
            return redirect(request.referrer)

    # GET REQUEST - Load available subjects and settings
    assigned_subject_ids = [
        ps.subject_id for ps in ProgramSubject.query.filter_by(program_id=program.id).all()
    ]

    available_subjects = (
        Subject.query.filter(~Subject.id.in_(assigned_subject_ids))
        .order_by(Subject.subject_name)
        .all()
        if assigned_subject_ids
        else Subject.query.order_by(Subject.subject_name).all()
    )
    
    # Fetch years and semesters from settings - ORDER BY to ensure proper display
    years = YearOfStudy.query.order_by(YearOfStudy.year_number).all()
    semesters = Semester.query.order_by(Semester.semester_number).all()

    return render_template(
        'admin/add_program_subject.html',
        program=program,
        subjects=available_subjects,
        years=years,
        semesters=semesters
    )
    
@program_bp.route('/<int:id>/subjects/<int:ps_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_program_subject(id, ps_id):
    """Edit subject assignment"""
    program_subject = ProgramSubject.query.get_or_404(ps_id)
    program = Program.query.get_or_404(id)
    
    if request.method == 'POST':
        program_subject.year = request.form.get('year', type=int)
        program_subject.semester = request.form.get('semester', type=int)
        
        try:
            db.session.commit()
            flash('Subject assignment updated successfully!', 'success')
            return redirect(url_for('program.manage_program_subjects', id=id))
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating subject: {str(e)}', 'danger')
    
    return render_template('admin/edit_program_subject.html',
                         program=program,
                         program_subject=program_subject)

@program_bp.route('/<int:id>/subjects/<int:ps_id>/remove', methods=['POST'])
@login_required
@admin_required
def remove_program_subject(id, ps_id):
    """Remove subject from program"""
    program_subject = ProgramSubject.query.get_or_404(ps_id)
    
    try:
        subject_name = program_subject.subject.subject_name
        db.session.delete(program_subject)
        db.session.commit()
        flash(f'Subject "{subject_name}" removed from program successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error removing subject: {str(e)}', 'danger')
    
    return redirect(url_for('program.manage_program_subjects', id=id))

# ==================== API ENDPOINTS ====================

@program_bp.route('/api/programs')
@login_required
def api_programs():
    """API endpoint to get all programs"""
    programs = Program.query.all()
    return jsonify([{
        'id': p.id,
        'name': p.program_name,
        'department': p.department,
        'duration': f"{p.duration_years} years" if p.duration_years else 'N/A'
    } for p in programs])

@program_bp.route('/api/<int:id>/subjects')
@login_required
def api_program_subjects(id):
    """API endpoint to get subjects for a program"""
    program = Program.query.get_or_404(id)
    program_subjects = ProgramSubject.query.filter_by(
        program_id=program.id  # Changed
    ).join(Subject).all()
    
    return jsonify([{
        'id': ps.subject_id,
        'name': ps.subject.subject_name,
        'code': ps.subject.subject_code,
        'year': ps.year,
        'semester': ps.semester
    } for ps in program_subjects])