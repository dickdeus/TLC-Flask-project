from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import current_user, login_required
from app.extensions import db
from app.models import (Lecturer, LecturerSubject, Subject, Student, 
                        Enrollment, Result, Program, Timetable, ProgramSubject,
                        LecturerProgram, Department)
from app.utils.decorators import lecturer_required
from app.utils.helpers import get_grade
from datetime import datetime, time
from sqlalchemy import func, and_

lecturer_bp = Blueprint('lecturer', __name__, url_prefix='/lecturer')


@lecturer_bp.route('/dashboard')
@login_required
@lecturer_required
def dashboard():
    """Lecturer dashboard with multi-program support and auto-sync"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    if not lecturer_info:
        flash("Lecturer profile not found.", "danger")
        return redirect(url_for('main.index'))
    
    # AUTO-SYNC: If lecturer has program_id but no entry in lecturer_programs, create it
    if lecturer_info.program_id:
        existing_assignment = LecturerProgram.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id,
            program_id=lecturer_info.program_id
        ).first()
        
        if not existing_assignment:
            # Auto-create the primary program assignment
            primary_assignment = LecturerProgram(
                lecturer_id=lecturer_info.lecturer_id,
                program_id=lecturer_info.program_id,
                is_primary=True
            )
            db.session.add(primary_assignment)
            db.session.commit()
            print(f"Auto-synced primary program for lecturer {lecturer_info.full_name}")
    
    # Get ALL programs this lecturer teaches
    program_assignments = LecturerProgram.query.filter_by(
        lecturer_id=lecturer_info.lecturer_id
    ).all()
    
    program_ids = [a.program_id for a in program_assignments]
    
    # Get primary program for display
    primary_assignment = LecturerProgram.query.filter_by(
        lecturer_id=lecturer_info.lecturer_id,
        is_primary=True
    ).first()
    
    primary_program = Program.query.get(primary_assignment.program_id) if primary_assignment else None
    
    # FALLBACK: If still no primary program, use lecturer's program_id
    if not primary_program and lecturer_info.program_id:
        primary_program = Program.query.get(lecturer_info.program_id)
    
    # Get ALL subjects across ALL programs
    subject_ids = []
    if program_ids:
        program_subjects = ProgramSubject.query.filter(
            ProgramSubject.program_id.in_(program_ids)
        ).all()
        subject_ids = [ps.subject_id for ps in program_subjects]
    
    subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    
    # Get statistics across all programs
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
        lecturer_info=lecturer_info,
        program=primary_program,  # Show primary program
        total_programs=len(program_ids),  # Show total programs
        total_subjects=len(subjects),
        total_students=total_students,
        total_results=total_results,
        recent_results=recent_results,
        upcoming_classes=upcoming_classes
    )

@lecturer_bp.route('/programs')
@login_required
@lecturer_required
def my_programs():
    """View all programs the lecturer is teaching with auto-sync"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    if not lecturer_info:
        flash("Lecturer profile not found.", "danger")
        return redirect(url_for('main.index'))
    
    # AUTO-SYNC: If lecturer has program_id but no entry in lecturer_programs, create it
    if lecturer_info.program_id:
        existing_assignment = LecturerProgram.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id,
            program_id=lecturer_info.program_id
        ).first()
        
        if not existing_assignment:
            # Auto-create the primary program assignment
            primary_assignment = LecturerProgram(
                lecturer_id=lecturer_info.lecturer_id,
                program_id=lecturer_info.program_id,
                is_primary=True
            )
            db.session.add(primary_assignment)
            db.session.commit()
            flash("Your primary program has been automatically loaded.", "info")
    
    # Get all program assignments
    assignments = LecturerProgram.query.filter_by(
        lecturer_id=lecturer_info.lecturer_id
    ).all()
    
    # Build program data with statistics
    program_data = []
    for assignment in assignments:
        program = Program.query.get(assignment.program_id)
        
        if not program:
            continue
        
        # Get subject count for this program
        subject_count = ProgramSubject.query.filter_by(program_id=program.id).count()
        
        # Get student count for this program
        subject_ids = [ps.subject_id for ps in ProgramSubject.query.filter_by(program_id=program.id).all()]
        student_count = 0
        if subject_ids:
            student_count = db.session.query(func.count(func.distinct(Student.id)))\
                .join(Enrollment).filter(
                    Enrollment.subject_id.in_(subject_ids),
                    Enrollment.status == 'enrolled'
                ).scalar() or 0
        
        program_data.append({
            'assignment': assignment,
            'program': program,
            'subject_count': subject_count,
            'student_count': student_count,
            'is_primary': assignment.is_primary
        })
    
    return render_template('lecturer/my_programs.html',
                         lecturer_info=lecturer_info,
                         program_data=program_data)

@lecturer_bp.route('/programs/available')
@login_required
@lecturer_required
def available_programs():
    """View available programs in lecturer's department"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    if not lecturer_info:
        flash("Lecturer profile not found.", "danger")
        return redirect(url_for('main.index'))
    
    if not lecturer_info.department:
        flash("You must be assigned to a department first.", "warning")
        return redirect(url_for('lecturer.dashboard'))
    
    # Get all programs in the same department
    all_department_programs = Program.query.filter_by(
        department=lecturer_info.department
    ).all()
    
    # Get programs already assigned to this lecturer
    assigned_program_ids = [
        a.program_id for a in LecturerProgram.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id
        ).all()
    ]
    
    # Get programs assigned to other lecturers
    assigned_to_others = {}
    for assignment in LecturerProgram.query.filter(
        LecturerProgram.lecturer_id != lecturer_info.lecturer_id
    ).all():
        if assignment.program_id not in assigned_program_ids:
            other_lecturer = Lecturer.query.get(assignment.lecturer_id)
            assigned_to_others[assignment.program_id] = other_lecturer.full_name if other_lecturer else "Unknown Lecturer"
    
    # Build program info with availability status
    program_info = []
    for program in all_department_programs:
        subject_count = ProgramSubject.query.filter_by(program_id=program.id).count()
        student_count = Student.query.filter_by(program_id=program.id).count()
        
        # Determine availability status
        if program.id in assigned_program_ids:
            status = "already_assigned"
            status_text = "Already Assigned"
            status_class = "success"
        elif program.id in assigned_to_others:
            status = "assigned_to_other"
            status_text = f"Assigned to {assigned_to_others[program.id]}"
            status_class = "danger"
        else:
            status = "available"
            status_text = "Available"
            status_class = "primary"
        
        program_info.append({
            'program': program,
            'subject_count': subject_count,
            'student_count': student_count,
            'status': status,
            'status_text': status_text,
            'status_class': status_class,
            'can_add': status == 'available'
        })
    
    return render_template('lecturer/available_programs.html',
                         lecturer_department=lecturer_info.department,
                         program_info=program_info)

@lecturer_bp.route('/programs/add/<int:program_id>', methods=['POST'])
@login_required
@lecturer_required
def add_program(program_id):
    """Add a new program to lecturer's teaching assignments"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    if not lecturer_info:
        flash("Lecturer profile not found.", "danger")
        return redirect(url_for('main.index'))
    
    if not lecturer_info.department:
        flash("You must be assigned to a department first.", "warning")
        return redirect(url_for('lecturer.available_programs'))
    
    program = Program.query.get_or_404(program_id)
    
    # Verify program is in same department
    if program.department != lecturer_info.department:
        flash("You can only add programs from your department.", "danger")
        return redirect(url_for('lecturer.available_programs'))
    
    # Check if program is already assigned to ANY lecturer
    existing_assignment = LecturerProgram.query.filter_by(
        program_id=program_id
    ).first()
    
    if existing_assignment:
        if existing_assignment.lecturer_id == lecturer_info.lecturer_id:
            flash("You are already teaching this program.", "warning")
        else:
            # Get the other lecturer's name for better error message
            other_lecturer = Lecturer.query.get(existing_assignment.lecturer_id)
            other_name = other_lecturer.full_name if other_lecturer else "Another lecturer"
            flash(f"This program is already assigned to {other_name}. Each program can only be assigned to one lecturer.", "danger")
        return redirect(url_for('lecturer.available_programs'))
    
    # Check if lecturer already has maximum programs (optional: limit to 5 programs)
    current_assignments = LecturerProgram.query.filter_by(
        lecturer_id=lecturer_info.lecturer_id
    ).count()
    
    if current_assignments >= 5:
        flash("You have reached the maximum limit of 5 programs. Please remove a program before adding a new one.", "warning")
        return redirect(url_for('lecturer.available_programs'))
    
    try:
        # Create new assignment
        new_assignment = LecturerProgram(
            lecturer_id=lecturer_info.lecturer_id,
            program_id=program_id,
            is_primary=False,
            assigned_by_id=current_user.user_id
        )
        db.session.add(new_assignment)
        db.session.commit()
        
        flash(f"Successfully added {program.program_name} to your teaching assignments!", "success")
        return redirect(url_for('lecturer.my_programs'))
        
    except Exception as e:
        db.session.rollback()
        flash(f"Error adding program: {str(e)}", "danger")
        return redirect(url_for('lecturer.available_programs'))

@lecturer_bp.route('/programs/remove/<int:program_id>', methods=['POST'])
@login_required
@lecturer_required
def remove_program(program_id):
    """Remove a program from lecturer's teaching assignments"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    if not lecturer_info:
        flash("Lecturer profile not found.", "danger")
        return redirect(url_for('main.index'))
    
    assignment = LecturerProgram.query.filter_by(
        lecturer_id=lecturer_info.lecturer_id,
        program_id=program_id
    ).first_or_404()
    
    # Prevent removing primary program
    if assignment.is_primary:
        flash("Cannot remove your primary program. Contact administrator.", "danger")
        return redirect(url_for('lecturer.my_programs'))
    
    try:
        program_name = assignment.program.program_name
        db.session.delete(assignment)
        db.session.commit()
        
        flash(f'Program "{program_name}" removed successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error removing program: {str(e)}', 'danger')
    
    return redirect(url_for('lecturer.my_programs'))

@lecturer_bp.route('/programs/<int:program_id>/subjects')
@login_required
@lecturer_required
def program_subjects(program_id):
    """View all subjects in a specific program"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    # Verify lecturer has access to this program
    assignment = LecturerProgram.query.filter_by(
        lecturer_id=lecturer_info.lecturer_id,
        program_id=program_id
    ).first()
    
    if not assignment:
        flash("You do not have access to this program.", "danger")
        return redirect(url_for('lecturer.my_programs'))
    
    program = Program.query.get_or_404(program_id)
    
    # Get all subjects in this program
    program_subjects = ProgramSubject.query.filter_by(program_id=program_id).all()
    
    subject_data = []
    for ps in program_subjects:
        subject = Subject.query.get(ps.subject_id)
        
        # Get enrollment count
        enrollment_count = Enrollment.query.filter_by(
            subject_id=subject.id,
            status='enrolled'
        ).count()
        
        subject_data.append({
            'subject': subject,
            'year': ps.year,
            'semester': ps.semester,
            'is_core': ps.is_core,
            'enrollment_count': enrollment_count
        })
    
    return render_template('lecturer/program_subjects.html',
                         program=program,
                         subject_data=subject_data,
                         lecturer_info=lecturer_info) 

@lecturer_bp.route('/subjects')
@login_required
@lecturer_required
def subjects():
    """View all subjects across all programs the lecturer teaches with auto-sync"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    if not lecturer_info:
        flash("Lecturer profile not found.", "danger")
        return redirect(url_for('main.index'))
    
    # AUTO-SYNC: If lecturer has program_id but no entry in lecturer_programs, create it
    if lecturer_info.program_id:
        existing_assignment = LecturerProgram.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id,
            program_id=lecturer_info.program_id
        ).first()
        
        if not existing_assignment:
            primary_assignment = LecturerProgram(
                lecturer_id=lecturer_info.lecturer_id,
                program_id=lecturer_info.program_id,
                is_primary=True
            )
            db.session.add(primary_assignment)
            db.session.commit()
    
    # Get ALL program assignments
    program_assignments = LecturerProgram.query.filter_by(
        lecturer_id=lecturer_info.lecturer_id
    ).all()
    
    program_ids = [a.program_id for a in program_assignments]
    
    # Get all subjects from ALL programs
    subject_data = []
    if program_ids:
        program_subjects = ProgramSubject.query.filter(
            ProgramSubject.program_id.in_(program_ids)
        ).all()
        
        # Create a mapping
        ps_map = {ps.subject_id: ps for ps in program_subjects}
        
        # Get unique subjects
        subject_ids = list(set([ps.subject_id for ps in program_subjects]))
        subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
        
        # Build subject data
        for subject in subjects:
            enrollment_count = Enrollment.query.filter_by(
                subject_id=subject.id,
                status='enrolled'
            ).count()
            
            ps = ps_map.get(subject.id)
            
            # Get program name for this subject
            program = Program.query.get(ps.program_id) if ps else None
            
            subject_data.append({
                'subject': subject,
                'enrollment_count': enrollment_count,
                'year': ps.year if ps else None,
                'semester': ps.semester if ps else None,
                'is_core': ps.is_core if ps else False,
                'program': program
            })
    
    return render_template('lecturer/subjects.html', 
                         subject_data=subject_data,
                         lecturer_info=lecturer_info,
                         total_programs=len(program_ids))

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
    """View all students across all programs the lecturer teaches with auto-sync"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    
    # AUTO-SYNC
    if lecturer_info.program_id:
        existing_assignment = LecturerProgram.query.filter_by(
            lecturer_id=lecturer_info.lecturer_id,
            program_id=lecturer_info.program_id
        ).first()
        
        if not existing_assignment:
            primary_assignment = LecturerProgram(
                lecturer_id=lecturer_info.lecturer_id,
                program_id=lecturer_info.program_id,
                is_primary=True
            )
            db.session.add(primary_assignment)
            db.session.commit()
    
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '')
    subject_filter = request.args.get('subject', type=int)
    year_filter = request.args.get('year', type=int)
    program_filter = request.args.get('program', type=int)
    
    # Get ALL programs
    program_assignments = LecturerProgram.query.filter_by(
        lecturer_id=lecturer_info.lecturer_id
    ).all()
    
    program_ids = [a.program_id for a in program_assignments]
    
    # Get subject IDs from ALL programs
    subject_ids = []
    if program_ids:
        program_subjects = ProgramSubject.query.filter(
            ProgramSubject.program_id.in_(program_ids)
        ).all()
        subject_ids = [ps.subject_id for ps in program_subjects]
    
    # Base query
    if subject_ids:
        query = db.session.query(Student).join(Enrollment).filter(
            Enrollment.subject_id.in_(subject_ids),
            Enrollment.status == 'enrolled'
        ).distinct()
    else:
        query = db.session.query(Student).filter(Student.id == -1)
    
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
    
    if program_filter:
        query = query.filter(Student.program_id == program_filter)
    
    students_paginated = query.order_by(Student.full_name).paginate(
        page=page, per_page=20, error_out=False
    )
    
    # Get subjects for filter dropdown
    subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all() if subject_ids else []
    
    # Get programs for filter dropdown
    programs = Program.query.filter(Program.id.in_(program_ids)).all() if program_ids else []
    
    # Get enrollment and result data for each student
    students_list = []
    for student in students_paginated.items:
        enrollments = Enrollment.query.filter(
            Enrollment.student_id == student.id,
            Enrollment.subject_id.in_(subject_ids),
            Enrollment.status == 'enrolled'
        ).all()
        
        results_count = Result.query.filter(
            Result.student_id == student.id,
            Result.subject_id.in_(subject_ids),
            Result.lecturer_id == lecturer_info.lecturer_id
        ).count()
        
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
                         programs=programs,
                         search=search,
                         selected_subject=subject_filter,
                         selected_year=year_filter,
                         selected_program=program_filter)

@lecturer_bp.route('/student/<int:student_id>')
@login_required
@lecturer_required
def student_detail(student_id):
    """View detailed student information and results"""
    lecturer_info = Lecturer.query.filter_by(user_id=current_user.user_id).first()
    student = Student.query.get_or_404(student_id)
    comments = request.form.get('comments', '').strip()
    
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
    comments = request.form.get('comments', '').strip()

    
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
        comments = request.form.get('comments', '').strip()
        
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
            existing.comments = comments  # ADD THIS
            flash('Result updated successfully!', 'success')
        else:
            # Create new result
            result = Result(
                student_id=student_id,
                subject_id=subject_id,
                lecturer_id=lecturer_info.lecturer_id,
                score=score,
                grade=get_grade(score),
                exam_date=exam_date,
                comments=comments  # ADD THIS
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
                         comments=comments,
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
                            # Update existing result
                            existing.score = score
                            existing.grade = get_grade(score)
                            existing.exam_date = exam_date
                            existing.comments = comments  # ADD THIS
                            flash('Result updated successfully!', 'success')
                        else:
                            # Create new result
                            result = Result(
                                student_id=student_id,
                                subject_id=subject_id,
                                lecturer_id=lecturer_info.lecturer_id,
                                score=score,
                                grade=get_grade(score),
                                exam_date=exam_date,
                                comments=comments  # ADD THIS
                            )
                            db.session.add(result)
                            flash('Result added successfully!', 'success')
                        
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