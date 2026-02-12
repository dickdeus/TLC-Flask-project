from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app.extensions import db
from app.models import Program, Subject, ProgramSubject, Student, Lecturer, LecturerSubject
from app.utils.decorators import admin_required
from sqlalchemy import func

subject_bp = Blueprint('subject', __name__, url_prefix='/subjects')

# ==================== SUBJECT ROUTES ====================

@subject_bp.route('/subjects')
@login_required
@admin_required
def subjects():
    """List all subjects"""
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '')
    filter_type = request.args.get('type', '')
    
    query = Subject.query
    
    query = Subject.query

    if search:
        query = query.filter(
            Subject.subject_name.like(f'%{search}%')
        )

    
    if filter_type == 'common':
        query = query.filter(Subject.is_common == True)
    elif filter_type == 'program':
        query = query.filter(Subject.is_common == False)
    
    subjects = query.order_by(Subject.subject_name).paginate(
        page=page, per_page=20, error_out=False
    )
    
    return render_template('admin/subjects.html', 
                         subjects=subjects,
                         search=search,
                         filter_type=filter_type)

@subject_bp.route('/<int:subject_id>')
@login_required
@admin_required
def subject_detail(subject_id):
    """View subject details"""
    subject = Subject.query.get_or_404(subject_id)
    
    # Get programs offering this subject
    program_subjects = ProgramSubject.query.filter_by(
        subject_id=subject_id
    ).join(Program).all()
    
    # Get lecturers teaching this subject
    lecturer_subjects = LecturerSubject.query.filter_by(
        subject_id=subject_id
    ).join(Lecturer).all()
    
    return render_template('admin/subject_detail.html',
                         subject=subject,
                         program_subjects=program_subjects,
                         lecturer_subjects=lecturer_subjects)

@subject_bp.route('/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add_subject():
    """Add new subject"""
    if request.method == 'POST':
        subject_name = request.form.get('subject_name')
        code = request.form.get('code')
        is_common = request.form.get('is_common') == 'on'
        description = request.form.get('description')

        # Validation
        if Subject.query.filter_by(subject_code=code).first():
            flash('Subject code already exists.', 'danger')
            return redirect(url_for('subject.add_subject'))

        try:
            subject = Subject(
                subject_name=subject_name,
                subject_code=code,   # ✅ FIXED
                is_common=is_common,
                description=description
            )
            db.session.add(subject)
            db.session.commit()

            flash(f'Subject "{subject_name}" added successfully!', 'success')
            return redirect(url_for('subject.subjects'))

        except Exception as e:
            db.session.rollback()
            flash(f'Error adding subject: {str(e)}', 'danger')

    return render_template('admin/add_subject.html')


@subject_bp.route('/<int:subject_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_subject(subject_id):
    """Edit subject"""
    subject = Subject.query.get_or_404(subject_id)
    
    if request.method == 'POST':
        subject.subject_name = request.form.get('subject_name')
        subject.code = request.form.get('code')
        subject.is_common = request.form.get('is_common') == 'on'
        subject.description = request.form.get('description')
        
        try:
            db.session.commit()
            flash('Subject updated successfully!', 'success')
            return redirect(url_for('subject.subject_detail', subject_id=subject_id))
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating subject: {str(e)}', 'danger')
    
    return render_template('admin/edit_subject.html', subject=subject)

@subject_bp.route('/<int:subject_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_subject(subject_id):
    """Delete subject"""
    subject = Subject.query.get_or_404(subject_id)
    
    # Check if subject is assigned to any program
    program_count = ProgramSubject.query.filter_by(subject_id=subject_id).count()
    if program_count > 0:
        flash(f'Cannot delete subject. It is assigned to {program_count} program(s).', 'danger')
        return redirect(url_for('subject.subject_detail', subject_id=subject_id))
    
    try:
        db.session.delete(subject)
        db.session.commit()
        flash('Subject deleted successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting subject: {str(e)}', 'danger')
    
    return redirect(url_for('subject.subjects'))

# ==================== API ENDPOINTS ====================

@subject_bp.route('/api/subjects')
@login_required
def api_subjects():
    """API endpoint to get all subjects"""
    subjects = Subject.query.all()
    return jsonify([{
        'id': s.subject_id,
        'name': s.subject_name,
        'code': s.code,
        'is_common': s.is_common
    } for s in subjects])

@subject_bp.route('/api/subjects/program/<int:program_id>')
@login_required
def api_program_subjects(program_id):
    """API endpoint to get subjects for a specific program"""
    program_subjects = ProgramSubject.query.filter_by(
        program_id=program_id
    ).join(Subject).all()
    
    return jsonify([{
        'id': ps.subject.subject_id,
        'name': ps.subject.subject_name,
        'code': ps.subject.code,
        'year': ps.year,
        'semester': ps.semester
    } for ps in program_subjects])