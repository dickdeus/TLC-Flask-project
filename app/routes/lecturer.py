from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import current_user, login_required
from app.extensions import db
from app.models import (Lecturer, LecturerSubject, Subject, Student, 
                        Enrollment, Result, Program, Timetable, ProgramSubject)
from app.utils.decorators import lecturer_required
from app.utils.helpers import get_grade
from datetime import datetime, time
from sqlalchemy import func, and_

lecturer_bp = Blueprint('lecturer', __name__, url_prefix='/lecturer')


@lecturer_bp.route('/dashboard')
@login_required
@lecturer_required
def dashboard():
    """Lecturer dashboard with program-based statistics"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    if not lecturer_info:
        flash("Lecturer profile not found.", "danger")
        return redirect(url_for('main.index'))
    
    program = lecturer_info.program if lecturer_info.program_id else None
    
    # Get subjects from the program
    if program:
        # Get all subjects associated with this program
        program_subject_links = ProgramSubject.query.filter_by(program_id=program.id).all()
        subject_ids = [ps.subject_id for ps in program_subject_links]
        subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    else:
        # Fallback to assigned subjects
        lecturer_subjects = LecturerSubject.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id
        ).all()
        subject_ids = [ls.subject_id for ls in lecturer_subjects]
        subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    
    # Get statistics
    if subject_ids:
        total_students = db.session.query(func.count(func.distinct(Student.id)))\
            .join(Enrollment).filter(
                Enrollment.subject_id.in_(subject_ids),
                Enrollment.status == 'enrolled'
            ).scalar() or 0
    else:
        total_students = 0
    
    total_results = Result.query.filter_by(
        lecturer_id=lecturer_info.lecturer_id
    ).count()
    
    recent_results = Result.query.filter_by(
        lecturer_id=lecturer_info.lecturer_id
    ).order_by(Result.exam_date.desc()).limit(5).all()
    
    # Get upcoming classes from timetable
    try:
        upcoming_classes = Timetable.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id
        ).order_by(Timetable.day_of_week, Timetable.start_time).limit(5).all()
    except Exception as e:
        upcoming_classes = []
        flash('Error loading timetable data.', 'warning')
    
    return render_template(
        'lecturer/dashboard.html',
        lecturer_info=lecturer_info,   # ✅
        program=program,               # ✅
        total_subjects=len(subjects),
        total_students=total_students,
        total_results=total_results,
        recent_results=recent_results,
        upcoming_classes=upcoming_classes
    )

@lecturer_bp.route('/subjects')
@login_required
@lecturer_required
def subjects():
    """View all subjects in the lecturer's program"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    if not lecturer_info:
        flash("Lecturer profile not found.", "danger")
        return redirect(url_for('main.index'))
    
    program = lecturer_info.program if lecturer_info.program_id else None
    
    # Get all subjects from the program with their program_subject details
    if program:
        program_subjects = ProgramSubject.query.filter_by(program_id=program.id).all()
        subject_ids = [ps.subject_id for ps in program_subjects]
        subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
        
        # Create a mapping of subject_id to program_subject details
        ps_map = {ps.subject_id: ps for ps in program_subjects}
    else:
        # Fallback to assigned subjects
        lecturer_subjects = LecturerSubject.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id
        ).all()
        subject_ids = [ls.subject_id for ls in lecturer_subjects]
        subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
        ps_map = {}
    
    # Get enrollment count for each subject
    subject_data = []
    for subject in subjects:
        enrollment_count = Enrollment.query.filter_by(
            subject_id=subject.id,
            status='enrolled'
        ).count()
        
        # Get program_subject details if available
        ps = ps_map.get(subject.id)
        
        subject_data.append({
            'subject': subject,
            'enrollment_count': enrollment_count,
            'year': ps.year if ps else None,
            'semester': ps.semester if ps else None,
            'is_core': ps.is_core if ps else False
        })
    
    return render_template('lecturer/subjects.html', 
                         subject_data=subject_data,
                         program=program,
                         lecturer_info=lecturer_info)


@lecturer_bp.route('/subject/<int:subject_id>/students')
@login_required
@lecturer_required
def subject_students(subject_id):
    """View students enrolled in a specific subject"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    subject = Subject.query.get_or_404(subject_id)
    
    # Verify lecturer has access to this subject (through program)
    if lecturer_info.program_id:
        ps = ProgramSubject.query.filter_by(
            program_id=lecturer_info.program_id,
            subject_id=subject_id
        ).first()
        
        if not ps:
            flash('You do not have access to this subject.', 'danger')
            return redirect(url_for('lecturer.subjects'))
    
    # Get enrolled students with their results
    enrollments = Enrollment.query.filter_by(
        subject_id=subject_id,
        status='enrolled'
    ).join(Student).order_by(Student.full_name).all()
    
    # Get results for these students
    student_data = []
    for enrollment in enrollments:
        result = Result.query.filter_by(
            student_id=enrollment.student_id,
            subject_id=subject_id,
            lecturer_id=lecturer_info.lecturer_id
        ).first()
        
        student_data.append({
            'enrollment': enrollment,
            'student': enrollment.student,
            'result': result
        })
    
    return render_template('lecturer/subject_students.html',
                         subject=subject,
                         student_data=student_data,
                         program=lecturer_info.program)


@lecturer_bp.route('/students')
@login_required
@lecturer_required
def students():
    """View all students in the lecturer's program"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '')
    subject_filter = request.args.get('subject', type=int)
    year_filter = request.args.get('year', type=int)
    
    program = lecturer_info.program if lecturer_info.program_id else None
    
    # Get subject IDs from program
    if program:
        program_subjects = ProgramSubject.query.filter_by(program_id=program.id).all()
        subject_ids = [ps.subject_id for ps in program_subjects]
    else:
        lecturer_subjects = LecturerSubject.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id
        ).all()
        subject_ids = [ls.subject_id for ls in lecturer_subjects]
    
    # Base query - get unique students enrolled in program subjects
    if subject_ids:
        query = db.session.query(Student).join(Enrollment).filter(
            Enrollment.subject_id.in_(subject_ids),
            Enrollment.status == 'enrolled'
        ).distinct()
    else:
        query = db.session.query(Student).filter(Student.id == -1)  # Empty result
    
    # Apply filters
    if search:
        query = query.filter(
            (Student.full_name.ilike(f'%{search}%')) |
            (Student.student_id.ilike(f'%{search}%')) |
            (Student.email.ilike(f'%{search}%'))
        )
    
    if subject_filter:
        query = query.filter(Enrollment.subject_id == subject_filter)
    
    if year_filter:
        query = query.filter(Student.year_of_study == year_filter)
    
    students_paginated = query.order_by(Student.full_name).paginate(
        page=page, per_page=20, error_out=False
    )
    
    # Get subjects for filter dropdown
    subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    
    # Get enrollment and result data for each student
    students_list = []
    for student in students_paginated.items:
        # Get enrollments in program subjects
        enrollments = Enrollment.query.filter(
            Enrollment.student_id == student.id,
            Enrollment.subject_id.in_(subject_ids),
            Enrollment.status == 'enrolled'
        ).all()
        
        # Get results count
        results_count = Result.query.filter(
            Result.student_id == student.id,
            Result.subject_id.in_(subject_ids),
            Result.lecturer_id == lecturer_info.lecturer_id
        ).count()
        
        # Calculate average score
        results = Result.query.filter(
            Result.student_id == student.id,
            Result.subject_id.in_(subject_ids),
            Result.lecturer_id == lecturer_info.lecturer_id
        ).all()
        
        avg_score = sum(float(r.score) for r in results if r.score) / len(results) if results else None
        
        students_list.append({
            'student': student,
            'enrollments': enrollments,
            'results_count': results_count,
            'avg_score': avg_score
        })
    
    return render_template('lecturer/students.html', 
                         students=students_paginated,
                         students_list=students_list,
                         subjects=subjects,
                         program=program,
                         search=search,
                         selected_subject=subject_filter,
                         selected_year=year_filter)


@lecturer_bp.route('/student/<int:student_id>')
@login_required
@lecturer_required
def student_detail(student_id):
    """View detailed student information and results"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    student = Student.query.get_or_404(student_id)
    
    # Get program subject IDs
    if lecturer_info.program_id:
        program_subjects = ProgramSubject.query.filter_by(
            program_id=lecturer_info.program_id
        ).all()
        subject_ids = [ps.subject_id for ps in program_subjects]
    else:
        lecturer_subjects = LecturerSubject.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id
        ).all()
        subject_ids = [ls.subject_id for ls in lecturer_subjects]
    
    # Get student's enrollments in program subjects
    enrollments = Enrollment.query.filter(
        Enrollment.student_id == student_id,
        Enrollment.subject_id.in_(subject_ids),
        Enrollment.status == 'enrolled'
    ).join(Subject).all()
    
    # Get all results for this student in program subjects
    results = Result.query.filter(
        Result.student_id == student_id,
        Result.subject_id.in_(subject_ids)
    ).join(Subject).order_by(Result.exam_date.desc()).all()
    
    # Calculate average score
    if results:
        scores = [float(r.score) for r in results if r.score]
        avg_score = sum(scores) / len(scores) if scores else 0
    else:
        avg_score = 0
    
    return render_template('lecturer/student_detail.html',
                         student=student,
                         enrollments=enrollments,
                         results=results,
                         avg_score=avg_score,
                         program=lecturer_info.program)


@lecturer_bp.route('/results')
@login_required
@lecturer_required
def results():
    """View and manage results"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    page = request.args.get('page', 1, type=int)
    subject_id = request.args.get('subject', type=int)
    student_search = request.args.get('student', '')
    
    # Get program subjects
    if lecturer_info.program_id:
        program_subjects = ProgramSubject.query.filter_by(
            program_id=lecturer_info.program_id
        ).all()
        subject_ids = [ps.subject_id for ps in program_subjects]
    else:
        lecturer_subjects = LecturerSubject.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id
        ).all()
        subject_ids = [ls.subject_id for ls in lecturer_subjects]
    
    query = Result.query.filter(
        Result.lecturer_id == lecturer_info.lecturer_id,
        Result.subject_id.in_(subject_ids)
    ).join(Student).join(Subject)
    
    # Apply filters
    if subject_id:
        query = query.filter(Result.subject_id == subject_id)
    
    if student_search:
        query = query.filter(
            (Student.full_name.ilike(f'%{student_search}%')) |
            (Student.student_id.ilike(f'%{student_search}%'))
        )
    
    results_paginated = query.order_by(Result.exam_date.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    
    # Get subjects for filter
    subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    
    return render_template('lecturer/results.html',
                         results=results_paginated,
                         subjects=subjects,
                         selected_subject=subject_id,
                         student_search=student_search,
                         program=lecturer_info.program)


@lecturer_bp.route('/results/add', methods=['GET', 'POST'])
@login_required
@lecturer_required
def add_result():
    """Add or update student result"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    if request.method == 'POST':
        student_id = request.form.get('student_id', type=int)
        subject_id = request.form.get('subject_id', type=int)
        score = float(request.form.get('score'))
        exam_date_str = request.form.get('exam_date')
        
        # Validate score
        if score < 0 or score > 100:
            flash('Score must be between 0 and 100.', 'danger')
            return redirect(url_for('lecturer.add_result'))
        
        # Parse exam date
        try:
            exam_date = datetime.strptime(exam_date_str, '%Y-%m-%d').date()
        except ValueError:
            flash('Invalid date format.', 'danger')
            return redirect(url_for('lecturer.add_result'))
        
        # Verify subject is in lecturer's program
        if lecturer_info.program_id:
            ps = ProgramSubject.query.filter_by(
                program_id=lecturer_info.program_id,
                subject_id=subject_id
            ).first()
            
            if not ps:
                flash('You do not have access to this subject.', 'danger')
                return redirect(url_for('lecturer.add_result'))
        
        # Verify student is enrolled in the subject
        enrollment = Enrollment.query.filter_by(
            student_id=student_id,
            subject_id=subject_id,
            status='enrolled'
        ).first()
        
        if not enrollment:
            flash('Student is not enrolled in this subject.', 'danger')
            return redirect(url_for('lecturer.add_result'))
        
        # Check if result already exists
        existing = Result.query.filter_by(
            student_id=student_id,
            subject_id=subject_id,
            lecturer_id=lecturer_info.lecturer_id
        ).first()
        
        if existing:
            # Update existing result
            existing.score = score
            existing.grade = get_grade(score)
            existing.exam_date = exam_date
            flash('Result updated successfully!', 'success')
        else:
            # Create new result
            result = Result(
                student_id=student_id,
                subject_id=subject_id,
                lecturer_id=lecturer_info.lecturer_id,
                score=score,
                grade=get_grade(score),
                exam_date=exam_date
            )
            db.session.add(result)
            flash('Result added successfully!', 'success')
        
        db.session.commit()
        return redirect(url_for('lecturer.results'))
    
    # GET request - show form
    # Get subjects for the form
    if lecturer_info.program_id:
        program_subjects = ProgramSubject.query.filter_by(
            program_id=lecturer_info.program_id
        ).all()
        subject_ids = [ps.subject_id for ps in program_subjects]
        subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    else:
        lecturer_subjects = LecturerSubject.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id
        ).all()
        subject_ids = [ls.subject_id for ls in lecturer_subjects]
        subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    
    # Get all students enrolled in program subjects
    if subject_ids:
        students = db.session.query(Student).join(Enrollment).filter(
            Enrollment.subject_id.in_(subject_ids),
            Enrollment.status == 'enrolled'
        ).distinct().order_by(Student.full_name).all()
    else:
        students = []
    
    return render_template('lecturer/add_result.html', 
                         subjects=subjects,
                         students=students)


@lecturer_bp.route('/results/bulk-add/<int:subject_id>', methods=['GET', 'POST'])
@login_required
@lecturer_required
def bulk_add_results(subject_id):
    """Add results for all students in a subject at once"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    subject = Subject.query.get_or_404(subject_id)
    
    # Verify access
    if lecturer_info.program_id:
        ps = ProgramSubject.query.filter_by(
            program_id=lecturer_info.program_id,
            subject_id=subject_id
        ).first()
        
        if not ps:
            flash('You do not have access to this subject.', 'danger')
            return redirect(url_for('lecturer.subjects'))
    
    if request.method == 'POST':
        exam_date_str = request.form.get('exam_date')
        
        try:
            exam_date = datetime.strptime(exam_date_str, '%Y-%m-%d').date()
        except ValueError:
            flash('Invalid date format.', 'danger')
            return redirect(url_for('lecturer.bulk_add_results', subject_id=subject_id))
        
        # Get all scores from form
        scores = request.form.to_dict()
        success_count = 0
        error_count = 0
        
        for key, value in scores.items():
            if key.startswith('score_'):
                student_id = int(key.replace('score_', ''))
                if value and value.strip():
                    try:
                        score = float(value)
                        
                        # Validate score
                        if score < 0 or score > 100:
                            error_count += 1
                            continue
                        
                        # Check if result exists
                        existing = Result.query.filter_by(
                            student_id=student_id,
                            subject_id=subject_id,
                            lecturer_id=lecturer_info.lecturer_id
                        ).first()
                        
                        if existing:
                            existing.score = score
                            existing.grade = get_grade(score)
                            existing.exam_date = exam_date
                        else:
                            result = Result(
                                student_id=student_id,
                                subject_id=subject_id,
                                lecturer_id=lecturer_info.lecturer_id,
                                score=score,
                                grade=get_grade(score),
                                exam_date=exam_date
                            )
                            db.session.add(result)
                        
                        success_count += 1
                    except (ValueError, TypeError):
                        error_count += 1
                        continue
        
        db.session.commit()
        
        if success_count > 0:
            flash(f'Successfully added/updated {success_count} result(s)!', 'success')
        if error_count > 0:
            flash(f'{error_count} result(s) had errors and were skipped.', 'warning')
        
        return redirect(url_for('lecturer.subject_students', subject_id=subject_id))
    
    # GET request - show form
    # Get enrolled students
    enrollments = Enrollment.query.filter_by(
        subject_id=subject_id,
        status='enrolled'
    ).join(Student).order_by(Student.full_name).all()
    
    # Get existing results
    existing_results = {}
    for enrollment in enrollments:
        result = Result.query.filter_by(
            student_id=enrollment.student_id,
            subject_id=subject_id,
            lecturer_id=lecturer_info.lecturer_id
        ).first()
        if result:
            existing_results[enrollment.student_id] = result
    
    return render_template('lecturer/bulk_add_results.html',
                         subject=subject,
                         enrollments=enrollments,
                         existing_results=existing_results)


@lecturer_bp.route('/timetable')
@login_required
@lecturer_required
def timetable():
    """View lecturer's timetable"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    try:
        # Get all timetable entries for this lecturer
        timetable_entries = Timetable.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id
        ).join(Subject).order_by(Timetable.day_of_week, Timetable.start_time).all()
        
        # Organize by day of week
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        timetable_by_day = {day: [] for day in days}
        
        for entry in timetable_entries:
            if entry.day_of_week in timetable_by_day:
                timetable_by_day[entry.day_of_week].append(entry)
        
        return render_template('lecturer/timetable.html',
                             timetable_by_day=timetable_by_day,
                             days=days,
                             program=lecturer_info.program,
                             lecturer_info=lecturer_info)
    except Exception as e:
        flash('Error loading timetable. Please contact administrator.', 'warning')
        return redirect(url_for('lecturer.dashboard'))


@lecturer_bp.route('/timetable/create', methods=['GET', 'POST'])
@login_required
@lecturer_required
def create_timetable():
    """Create a new timetable entry"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    if request.method == 'POST':
        subject_id = request.form.get('subject_id', type=int)
        day_of_week = request.form.get('day_of_week')
        start_time_str = request.form.get('start_time')
        end_time_str = request.form.get('end_time')
        room = request.form.get('room', '').strip()
        
        # Validate inputs
        if not all([subject_id, day_of_week, start_time_str, end_time_str]):
            flash('All fields except room are required.', 'danger')
            return redirect(url_for('lecturer.create_timetable'))
        
        # Parse times
        try:
            start_time = datetime.strptime(start_time_str, '%H:%M').time()
            end_time = datetime.strptime(end_time_str, '%H:%M').time()
        except ValueError:
            flash('Invalid time format. Use HH:MM format.', 'danger')
            return redirect(url_for('lecturer.create_timetable'))
        
        # Verify subject access
        if lecturer_info.program_id:
            ps = ProgramSubject.query.filter_by(
                program_id=lecturer_info.program_id,
                subject_id=subject_id
            ).first()
            
            if not ps:
                flash('You do not have access to this subject.', 'danger')
                return redirect(url_for('lecturer.create_timetable'))
        
        # Check for conflicts (same day and overlapping time)
        conflict = Timetable.query.filter(
            Timetable.lecturer_id == lecturer_info.lecturer_id,
            Timetable.day_of_week == day_of_week,
            Timetable.start_time < end_time,
            Timetable.end_time > start_time
        ).first()
        
        if conflict:
            flash('This time slot conflicts with an existing class.', 'danger')
            return redirect(url_for('lecturer.create_timetable'))
        
        # Create timetable entry
        timetable_entry = Timetable(
            lecturer_id=lecturer_info.lecturer_id,
            subject_id=subject_id,
            day_of_week=day_of_week,
            start_time=start_time,
            end_time=end_time,
            room=room if room else None
        )
        
        db.session.add(timetable_entry)
        db.session.commit()
        
        flash('Timetable entry created successfully!', 'success')
        return redirect(url_for('lecturer.timetable'))
    
    # GET request - show form
    # Get subjects for dropdown
    if lecturer_info.program_id:
        program_subjects = ProgramSubject.query.filter_by(
            program_id=lecturer_info.program_id
        ).all()
        subject_ids = [ps.subject_id for ps in program_subjects]
        subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    else:
        lecturer_subjects = LecturerSubject.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id
        ).all()
        subject_ids = [ls.subject_id for ls in lecturer_subjects]
        subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    
    days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
    
    return render_template('lecturer/create_timetable.html',
                         subjects=subjects,
                         days=days,
                         lecturer_info=lecturer_info)


@lecturer_bp.route('/timetable/edit/<int:timetable_id>', methods=['GET', 'POST'])
@login_required
@lecturer_required
def edit_timetable(timetable_id):
    """Edit an existing timetable entry"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    timetable_entry = Timetable.query.get_or_404(timetable_id)
    
    # Verify ownership
    if timetable_entry.lecturer_id != lecturer_info.lecturer_id:
        flash('You do not have permission to edit this timetable entry.', 'danger')
        return redirect(url_for('lecturer.timetable'))
    
    if request.method == 'POST':
        subject_id = request.form.get('subject_id', type=int)
        day_of_week = request.form.get('day_of_week')
        start_time_str = request.form.get('start_time')
        end_time_str = request.form.get('end_time')
        room = request.form.get('room', '').strip()
        
        # Parse times
        try:
            start_time = datetime.strptime(start_time_str, '%H:%M').time()
            end_time = datetime.strptime(end_time_str, '%H:%M').time()
        except ValueError:
            flash('Invalid time format.', 'danger')
            return redirect(url_for('lecturer.edit_timetable', timetable_id=timetable_id))
        
        # Check for conflicts (excluding current entry)
        conflict = Timetable.query.filter(
            Timetable.lecturer_id == lecturer_info.lecturer_id,
            Timetable.timetable_id != timetable_id,
            Timetable.day_of_week == day_of_week,
            Timetable.start_time < end_time,
            Timetable.end_time > start_time
        ).first()
        
        if conflict:
            flash('This time slot conflicts with an existing class.', 'danger')
            return redirect(url_for('lecturer.edit_timetable', timetable_id=timetable_id))
        
        # Update timetable entry
        timetable_entry.subject_id = subject_id
        timetable_entry.day_of_week = day_of_week
        timetable_entry.start_time = start_time
        timetable_entry.end_time = end_time
        timetable_entry.room = room if room else None
        timetable_entry.updated_at = datetime.utcnow()
        
        db.session.commit()
        flash('Timetable entry updated successfully!', 'success')
        return redirect(url_for('lecturer.timetable'))
    
    # GET request - show form
    # Get subjects for dropdown
    if lecturer_info.program_id:
        program_subjects = ProgramSubject.query.filter_by(
            program_id=lecturer_info.program_id
        ).all()
        subject_ids = [ps.subject_id for ps in program_subjects]
        subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    else:
        lecturer_subjects = LecturerSubject.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id
        ).all()
        subject_ids = [ls.subject_id for ls in lecturer_subjects]
        subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    
    days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
    
    return render_template('lecturer/edit_timetable.html',
                         timetable_entry=timetable_entry,
                         subjects=subjects,
                         days=days,
                         lecturer_info=lecturer_info)


@lecturer_bp.route('/timetable/delete/<int:timetable_id>', methods=['POST'])
@login_required
@lecturer_required
def delete_timetable(timetable_id):
    """Delete a timetable entry"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    timetable_entry = Timetable.query.get_or_404(timetable_id)
    
    # Verify ownership
    if timetable_entry.lecturer_id != lecturer_info.lecturer_id:
        flash('You do not have permission to delete this timetable entry.', 'danger')
        return redirect(url_for('lecturer.timetable'))
    
    db.session.delete(timetable_entry)
    db.session.commit()
    
    flash('Timetable entry deleted successfully!', 'success')
    return redirect(url_for('lecturer.timetable'))


@lecturer_bp.route('/api/students-by-subject/<int:subject_id>')
@login_required
@lecturer_required
def get_students_by_subject(subject_id):
    """API endpoint to get students enrolled in a subject"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    # Verify access
    subject = Subject.query.get_or_404(subject_id)
    if lecturer_info.program_id:
        ps = ProgramSubject.query.filter_by(
            program_id=lecturer_info.program_id,
            subject_id=subject_id
        ).first()
        
        if not ps:
            return jsonify({'error': 'Access denied'}), 403
    
    enrollments = Enrollment.query.filter_by(
        subject_id=subject_id,
        status='enrolled'
    ).join(Student).order_by(Student.full_name).all()
    
    students = [{
        'student_id': e.student.id,
        'full_name': e.student.full_name,
        'student_number': e.student.student_id,
        'email': e.student.email,
        'year_of_study': e.student.year_of_study
    } for e in enrollments]
    
    return jsonify(students)


@lecturer_bp.route('/profile')
@login_required
@lecturer_required
def profile():
    """View lecturer profile"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    # Get statistics
    if lecturer_info.program_id:
        program_subjects = ProgramSubject.query.filter_by(
            program_id=lecturer_info.program_id
        ).all()
        subject_ids = [ps.subject_id for ps in program_subjects]
    else:
        lecturer_subjects = LecturerSubject.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id
        ).all()
        subject_ids = [ls.subject_id for ls in lecturer_subjects]
    
    total_subjects = len(subject_ids)
    
    if subject_ids:
        total_students = db.session.query(func.count(func.distinct(Student.id)))\
            .join(Enrollment).filter(
                Enrollment.subject_id.in_(subject_ids),
                Enrollment.status == 'enrolled'
            ).scalar() or 0
    else:
        total_students = 0
    
    total_results = Result.query.filter_by(
        lecturer_id=lecturer_info.lecturer_id
    ).count()
    
    # Get recent activity
    recent_results = Result.query.filter_by(
        lecturer_id=lecturer_info.lecturer_id
    ).order_by(Result.exam_date.desc()).limit(10).all()
    
    return render_template('lecturer/profile.html', 
                         lecturer_info=lecturer_info,
                         total_subjects=total_subjects,
                         total_students=total_students,
                         total_results=total_results,
                         recent_results=recent_results)