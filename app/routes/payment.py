# ==================== COMPLETE INVOICE & PAYMENT CRUD ====================
# Add to your payment.py or create a new blueprint

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app.extensions import db
from app.models import Student, Payment, Invoice, Program, AccommodationStatus, StudentRoom, Hostel, Room, FeeItem, YearOfStudy, Semester, User
from app.utils.decorators import admin_required
from datetime import datetime, timedelta, date
from decimal import Decimal
from sqlalchemy import func
from sqlalchemy.sql import case 

payment_bp = Blueprint('payment', __name__)

# ==================== INVOICE CRUD ====================

# ---------- CREATE ----------
@payment_bp.route('/invoices/new', methods=['GET'])
@login_required
@admin_required
def invoice_new():
    """Step 1: Show student selection for new invoice"""
    return render_template('payments/invoice_new_select_student.html')

# ==================== INVOICE CREATION WITH IMPROVED ERROR HANDLING ====================

@payment_bp.route('/invoices/new/<string:student_id>', methods=['GET', 'POST'])
@login_required
@admin_required
def invoice_create(student_id):
    student = Student.query.filter_by(student_id=student_id).first_or_404()
    available_fee_items = FeeItem.query.filter_by(is_active=True).all()
    
    if request.method == 'POST':
        # ... all your existing POST code stays exactly the same ...
        try:
            invoice_type = request.form.get('invoice_type')
            academic_year = request.form.get('academic_year')
            semester = request.form.get('semester')
            due_date_str = request.form.get('due_date')
            description_input = request.form.get('description')
            
            hostel_from_date_str = request.form.get('hostel_from_date')
            hostel_to_date_str = request.form.get('hostel_to_date')
            
            recorded_by_id = current_user.user_id
            recorded_by_name = current_user.username
            recorded_by_role = current_user.role
            
            amount_to_add = Decimal('0.00')
            new_desc_items = []

            if invoice_type == 'other':
                target_type = 'other'
            elif invoice_type == 'hostel':
                target_type = 'hostel'
            else:
                target_type = 'academic'

            if invoice_type == 'academic':
                fee = calculate_academic_fee(student)
                if fee > 0:
                    amount_to_add += fee
                    new_desc_items.append(f"Academic Fees - {student.program.program_name if student.program else 'N/A'}")

            elif invoice_type == 'other':
                selected_fee_ids = request.form.getlist('selected_other_fees')
                for fee_id in selected_fee_ids:
                    fee_item = FeeItem.query.get(int(fee_id))
                    if fee_item:
                        amount_to_add += Decimal(str(fee_item.amount))
                        new_desc_items.append(fee_item.name)
                
                custom_amt = request.form.get('custom_amount')
                if custom_amt:
                    amount_to_add += Decimal(str(custom_amt))
                    if description_input:
                        new_desc_items.append(description_input)

            elif invoice_type == 'hostel':
                hostel_amount_input = request.form.get('hostel_amount')
                
                if not hostel_amount_input:
                    flash('Please enter the hostel fee amount.', 'danger')
                    return redirect(url_for('payment.invoice_create', student_id=student_id))
                
                if not hostel_from_date_str or not hostel_to_date_str:
                    flash('Please select both hostel From Date and To Date.', 'danger')
                    return redirect(url_for('payment.invoice_create', student_id=student_id))
                
                try:
                    amount_to_add = Decimal(str(hostel_amount_input))
                    if amount_to_add <= 0:
                        flash('Hostel amount must be greater than zero.', 'danger')
                        return redirect(url_for('payment.invoice_create', student_id=student_id))
                except (ValueError, InvalidOperation):
                    flash('Invalid hostel amount entered.', 'danger')
                    return redirect(url_for('payment.invoice_create', student_id=student_id))
                
                try:
                    hostel_from_date = datetime.strptime(hostel_from_date_str, '%Y-%m-%d').date()
                    hostel_to_date = datetime.strptime(hostel_to_date_str, '%Y-%m-%d').date()
                    
                    if hostel_from_date >= hostel_to_date:
                        flash('Hostel "To Date" must be after "From Date".', 'danger')
                        return redirect(url_for('payment.invoice_create', student_id=student_id))
                except ValueError:
                    flash('Invalid date format for hostel dates.', 'danger')
                    return redirect(url_for('payment.invoice_create', student_id=student_id))
                
                new_desc_items.append(f"Hostel/Accommodation Fees ({hostel_from_date.strftime('%d/%m/%Y')} - {hostel_to_date.strftime('%d/%m/%Y')})")

            existing_invoice = None
            if invoice_type == 'other':
                search_term = new_desc_items[0] if new_desc_items else ""
                existing_invoice = Invoice.query.filter_by(
                    student_id=student.id, 
                    invoice_type='other',
                    status='unpaid',
                    is_superseded=False
                ).filter(Invoice.description.contains(search_term)).first()
            else:
                existing_invoice = Invoice.query.filter_by(
                    student_id=student.id, 
                    invoice_type=target_type,
                    status='unpaid',
                    is_superseded=False
                ).first()

            if amount_to_add <= 0 and not existing_invoice:
                flash('No valid fees to add.', 'danger')
                return redirect(url_for('payment.invoice_create', student_id=student_id))

            final_desc = description_input if description_input else " + ".join(new_desc_items)
            
            due_date = None
            if due_date_str:
                try:
                    due_date = datetime.strptime(due_date_str, '%Y-%m-%d').date()
                except ValueError:
                    flash('Invalid due date format.', 'warning')

            if existing_invoice:
                existing_invoice.is_superseded = True
                
                new_total = existing_invoice.total_amount + amount_to_add
                new_balance = existing_invoice.balance + amount_to_add
                
                new_invoice = Invoice(
                    student_id=student.id,
                    invoice_type=target_type,
                    description=final_desc,
                    total_amount=new_total,
                    paid_amount=existing_invoice.paid_amount,
                    balance=new_balance,
                    issue_date=datetime.now().date(),
                    due_date=due_date or existing_invoice.due_date,
                    academic_year=academic_year if target_type == 'academic' else None,
                    semester=semester if target_type == 'academic' else None,
                    status='unpaid' if new_balance > 0 else 'paid',
                    recorded_by_id=recorded_by_id,
                    recorded_by_name=recorded_by_name,
                    recorded_by_role=recorded_by_role,
                    supersedes_invoice_id=existing_invoice.id,
                    hostel_from_date=hostel_from_date if invoice_type == 'hostel' else None,
                    hostel_to_date=hostel_to_date if invoice_type == 'hostel' else None
                )
                
                db.session.add(new_invoice)
                db.session.commit()
                
                flash(f'Invoice updated! New invoice created with additional TZS {amount_to_add:,.2f}. Old invoice marked as superseded.', 'success')
                return redirect(url_for('payment.invoice_read', invoice_id=new_invoice.id))
                
            else:
                new_invoice = Invoice(
                    student_id=student.id,
                    invoice_type=target_type,
                    description=final_desc,
                    total_amount=amount_to_add,
                    paid_amount=Decimal('0.00'),
                    balance=amount_to_add,
                    issue_date=datetime.now().date(),
                    due_date=due_date,
                    academic_year=academic_year if target_type == 'academic' else None,
                    semester=semester if target_type == 'academic' else None,
                    status='unpaid',
                    recorded_by_id=recorded_by_id,
                    recorded_by_name=recorded_by_name,
                    recorded_by_role=recorded_by_role,
                    hostel_from_date=hostel_from_date if invoice_type == 'hostel' else None,
                    hostel_to_date=hostel_to_date if invoice_type == 'hostel' else None
                )
                
                db.session.add(new_invoice)
                db.session.commit()
                
                flash(f'Invoice generated successfully. Amount: TZS {amount_to_add:,.2f}', 'success')
                return redirect(url_for('payment.invoice_read', invoice_id=new_invoice.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
            import traceback
            print(traceback.format_exc())
            return redirect(url_for('payment.invoice_create', student_id=student_id))
    
    # ----------------------------------------------------------------
    # GET Logic
    # ----------------------------------------------------------------
    summary = get_student_financial_summary(student)
    
    # --- NEW: Calculate totals directly from invoices ---
    def get_invoice_totals(invoice_type):
        invoices = Invoice.query.filter_by(
            student_id=student.id,
            invoice_type=invoice_type,
            is_superseded=False
        ).all()
        total = sum((inv.total_amount for inv in invoices), Decimal('0.00'))
        paid  = sum((inv.paid_amount  for inv in invoices), Decimal('0.00'))
        remaining = max(total - paid, Decimal('0.00'))
        return {'total': total, 'paid': paid, 'remaining': remaining}

    academic_totals = get_invoice_totals('academic')
    hostel_totals   = get_invoice_totals('hostel')
    other_totals    = get_invoice_totals('other')

    overall_total     = academic_totals['total']     + hostel_totals['total']     + other_totals['total']
    overall_paid      = academic_totals['paid']      + hostel_totals['paid']      + other_totals['paid']
    overall_remaining = max(overall_total - overall_paid, Decimal('0.00'))
    overall_totals    = {'total': overall_total, 'paid': overall_paid, 'remaining': overall_remaining}
    # --- END NEW ---

    years_of_study = YearOfStudy.query.order_by(YearOfStudy.year_number).all()
    semesters      = Semester.query.order_by(Semester.semester_number).all()
    
    return render_template('payments/invoice_create_form.html', 
                         student=student, 
                         summary=summary,
                         academic_totals=academic_totals,
                         hostel_totals=hostel_totals,
                         other_totals=other_totals,
                         overall_totals=overall_totals,
                         other_fees=available_fee_items,
                         datetime=datetime,
                         current_user=current_user,
                         years_of_study=years_of_study,
                         semesters=semesters)

# ==================== INVOICE LIST WITH OTHER FEES ====================
@payment_bp.route('/invoices')
@login_required
@admin_required
def invoice_list():
    """Consolidated invoice list - includes Academic, Hostel, and Other fees"""
    
    # Get filter parameters
    search_query = request.args.get('search', '').strip()
    selected_status = request.args.get('status', '')
    selected_student_status = request.args.get('student_status', '')
    page = request.args.get('page', 1, type=int)
    per_page = 20
    
    # Base query - get all students with invoices, grouped
    query = db.session.query(
        Student.id,
        Student.student_id,
        Student.full_name,
        Student.status,
        # Academic totals
        func.coalesce(func.sum(
            case((Invoice.invoice_type == 'academic', Invoice.total_amount), else_=0)
        ), 0).label('academic_total'),
        func.coalesce(func.sum(
            case((Invoice.invoice_type == 'academic', Invoice.paid_amount), else_=0)
        ), 0).label('academic_paid'),
        # Hostel totals
        func.coalesce(func.sum(
            case((Invoice.invoice_type == 'hostel', Invoice.total_amount), else_=0)
        ), 0).label('hostel_total'),
        func.coalesce(func.sum(
            case((Invoice.invoice_type == 'hostel', Invoice.paid_amount), else_=0)
        ), 0).label('hostel_paid'),
        # OTHER FEES TOTALS - NEW
        func.coalesce(func.sum(
            case((Invoice.invoice_type == 'other', Invoice.total_amount), else_=0)
        ), 0).label('other_total'),
        func.coalesce(func.sum(
            case((Invoice.invoice_type == 'other', Invoice.paid_amount), else_=0)
        ), 0).label('other_paid'),
        # Overall totals
        func.coalesce(func.sum(Invoice.total_amount), 0).label('total_amount'),
        func.coalesce(func.sum(Invoice.paid_amount), 0).label('total_paid'),
        func.coalesce(func.sum(Invoice.balance), 0).label('total_balance'),
        # NEW: Get the earliest unpaid due date
        func.min(
            case((Invoice.balance > 0, Invoice.due_date), else_=None)
        ).label('earliest_due_date')
    ).join(Invoice).group_by(Student.id, Student.student_id, Student.full_name, Student.status)
    
    # Apply filters
    if search_query:
        query = query.filter(
            (Student.full_name.ilike(f'%{search_query}%')) |
            (Student.student_id.ilike(f'%{search_query}%'))
        )
    
    if selected_student_status == 'active':
        query = query.filter(
            (Student.status == 'active') | 
            (Student.status == 'enrolled') | 
            (Student.status == None)
        )
    elif selected_student_status == 'inactive':
        query = query.filter(Student.status == 'inactive')
    elif selected_student_status == 'withdrawn':
        query = query.filter(Student.status == 'withdrawn')
    
    # Apply status filter
    if selected_status == 'paid':
        query = query.having(func.sum(Invoice.balance) == 0)
    elif selected_status == 'partial':
        query = query.having(
            (func.sum(Invoice.balance) > 0) & 
            (func.sum(Invoice.paid_amount) > 0)
        )
    elif selected_status == 'unpaid':
        query = query.having(func.sum(Invoice.paid_amount) == 0)
    
    # Order and paginate
    query = query.order_by(Student.full_name)
    students_paginated = query.paginate(page=page, per_page=per_page, error_out=False)
    
    # Calculate summary statistics - ACTIVE STUDENTS ONLY
    active_summary = db.session.query(
        func.coalesce(func.sum(
            case((Invoice.invoice_type == 'academic', Invoice.total_amount), else_=0)
        ), 0).label('academic_total'),
        func.coalesce(func.sum(
            case((Invoice.invoice_type == 'academic', Invoice.paid_amount), else_=0)
        ), 0).label('academic_paid'),
        func.coalesce(func.sum(
            case((Invoice.invoice_type == 'hostel', Invoice.total_amount), else_=0)
        ), 0).label('hostel_total'),
        func.coalesce(func.sum(
            case((Invoice.invoice_type == 'hostel', Invoice.paid_amount), else_=0)
        ), 0).label('hostel_paid'),
        # OTHER FEES - NEW
        func.coalesce(func.sum(
            case((Invoice.invoice_type == 'other', Invoice.total_amount), else_=0)
        ), 0).label('other_total'),
        func.coalesce(func.sum(
            case((Invoice.invoice_type == 'other', Invoice.paid_amount), else_=0)
        ), 0).label('other_paid'),
        func.coalesce(func.sum(Invoice.total_amount), 0).label('total_amount'),
        func.coalesce(func.sum(Invoice.paid_amount), 0).label('total_paid'),
        func.coalesce(func.sum(Invoice.balance), 0).label('total_balance')
    ).join(Student).filter(
        (Student.status == 'active') | 
        (Student.status == 'enrolled') | 
        (Student.status == None)
    ).first()
    
    # Inactive/Withdrawn students
    inactive_summary = db.session.query(
        func.coalesce(func.sum(Invoice.total_amount), 0).label('total'),
        func.coalesce(func.sum(Invoice.paid_amount), 0).label('paid'),
        func.coalesce(func.sum(Invoice.balance), 0).label('balance')
    ).join(Student).filter(
        Student.status.in_(['inactive', 'withdrawn', 'on_break'])
    ).first()
    
    # Student counts
    active_student_count = db.session.query(func.count(func.distinct(Student.id)))\
        .join(Invoice).filter(
            (Student.status == 'active') | 
            (Student.status == 'enrolled') | 
            (Student.status == None)
        ).scalar()
    
    inactive_student_count = db.session.query(func.count(func.distinct(Student.id)))\
        .join(Invoice).filter(
            Student.status.in_(['inactive', 'withdrawn', 'on_break'])
        ).scalar()
    
    # Calculate balances
    academic_total = float(active_summary.academic_total or 0)
    academic_paid = float(active_summary.academic_paid or 0)
    academic_balance = academic_total - academic_paid
    
    hostel_total = float(active_summary.hostel_total or 0)
    hostel_paid = float(active_summary.hostel_paid or 0)
    hostel_balance = hostel_total - hostel_paid
    
    # OTHER FEES - NEW
    other_total = float(active_summary.other_total or 0)
    other_paid = float(active_summary.other_paid or 0)
    other_balance = other_total - other_paid
    
    total_amount = float(active_summary.total_amount or 0)
    total_paid = float(active_summary.total_paid or 0)
    total_balance = float(active_summary.total_balance or 0)
    
    inactive_total = float(inactive_summary.total or 0)
    inactive_paid = float(inactive_summary.paid or 0)
    inactive_balance = float(inactive_summary.balance or 0)
    
    grand_total_all = total_amount + inactive_total
    
    return render_template('payments/invoice_list.html',
                         students=students_paginated,
                         search_query=search_query,
                         selected_status=selected_status,
                         selected_student_status=selected_student_status,
                         # Summary data
                         academic_total=academic_total,
                         academic_paid=academic_paid,
                         academic_balance=academic_balance,
                         hostel_total=hostel_total,
                         hostel_paid=hostel_paid,
                         hostel_balance=hostel_balance,
                         other_total=other_total, 
                         other_paid=other_paid,   
                         other_balance=other_balance, 
                         total_amount=total_amount,
                         total_paid=total_paid,
                         total_balance=total_balance,
                         inactive_total=inactive_total,
                         inactive_paid=inactive_paid,
                         inactive_balance=inactive_balance,
                         active_student_count=active_student_count,
                         inactive_student_count=inactive_student_count,
                         grand_total_all=grand_total_all,
                         datetime=datetime)


# ==================== API ENDPOINT FOR MODAL DATA ====================
# Replace your existing get_student_invoices_api route with this

@payment_bp.route('/api/student/<string:student_id>/invoices/<invoice_type>')
@login_required
@admin_required
def get_student_invoices_api(student_id, invoice_type):
    """Get student invoices by type - FIXED VERSION"""
    
    try:
        # Get student by enrollment ID (like STD20251205084641)
        student = Student.query.filter_by(student_id=student_id).first()
        
        if not student:
            return jsonify({
                'success': False,
                'error': f'Student {student_id} not found',
                'invoices': []
            }), 404
        
        # Validate invoice type
        if invoice_type not in ['academic', 'hostel', 'other']:
            return jsonify({
                'success': False,
                'error': 'Invalid invoice type',
                'invoices': []
            }), 400
        
        # Get ALL invoices for this student and type
        # NO is_superseded filter - this was causing the problem
        invoices = Invoice.query.filter_by(
            student_id=student.id,  # Use database ID, not enrollment ID
            invoice_type=invoice_type
        ).order_by(Invoice.issue_date.desc()).all()
        
        # Build invoice list
        invoice_list = []
        for inv in invoices:
            # Get who recorded this invoice
            recorded_by = "N/A"
            if hasattr(inv, 'recorded_by_name') and inv.recorded_by_name:
                recorded_by = inv.recorded_by_name
            elif hasattr(inv, 'recorded_by_id') and inv.recorded_by_id:
                user = User.query.get(inv.recorded_by_id)
                recorded_by = user.username if user else "Unknown"
            
            invoice_list.append({
                'id': inv.id,
                'invoice_number': inv.invoice_number if inv.invoice_number else f'INV-{inv.id}',
                'description': inv.description if inv.description else f'{invoice_type.title()} Fees',
                'issue_date': inv.issue_date.strftime('%d/%m/%Y') if inv.issue_date else 'N/A',
                'due_date': inv.due_date.strftime('%d/%m/%Y') if inv.due_date else 'N/A',
                'total_amount': float(inv.total_amount if inv.total_amount else 0),
                'paid_amount': float(inv.paid_amount if inv.paid_amount else 0),
                'balance': float(inv.balance if inv.balance else 0),
                'status': inv.status if hasattr(inv, 'status') and inv.status else 'unpaid',
                'recorded_by': recorded_by
            })
        
        # Calculate totals
        summary = {
            'total': sum(float(inv.total_amount or 0) for inv in invoices),
            'paid': sum(float(inv.paid_amount or 0) for inv in invoices),
            'balance': sum(float(inv.balance or 0) for inv in invoices)
        }
        
        return jsonify({
            'success': True,
            'invoices': invoice_list,
            'summary': summary,
            'count': len(invoice_list)
        })
        
    except Exception as e:
        # Log error for debugging
        import traceback
        print(f"ERROR in get_student_invoices_api:")
        print(f"Student ID: {student_id}")
        print(f"Invoice Type: {invoice_type}")
        print(f"Error: {str(e)}")
        traceback.print_exc()
        
        return jsonify({
            'success': False,
            'error': str(e),
            'invoices': []
        }), 500


# ALTERNATIVE: If you want a simpler version without all the logging
@payment_bp.route('/api/student/<string:student_id>/invoices/<invoice_type>')
@login_required
@admin_required
def get_student_invoices_api_simple(student_id, invoice_type):
    """Simple version - Get student invoices by type"""
    
    # Get student
    student = Student.query.filter_by(student_id=student_id).first()
    if not student:
        return jsonify({'success': False, 'error': 'Student not found', 'invoices': []}), 404
    
    # Validate type
    if invoice_type not in ['academic', 'hostel', 'other']:
        return jsonify({'success': False, 'error': 'Invalid type', 'invoices': []}), 400
    
    # Get invoices (use student.id which is the database ID)
    invoices = Invoice.query.filter_by(
        student_id=student.id,
        invoice_type=invoice_type
    ).order_by(Invoice.issue_date.desc()).all()
    
    # Format response
    invoice_list = [{
        'id': i.id,
        'invoice_number': i.invoice_number or f'INV-{i.id}',
        'description': i.description or f'{invoice_type.title()} Fees',
        'issue_date': i.issue_date.strftime('%d/%m/%Y') if i.issue_date else 'N/A',
        'due_date': i.due_date.strftime('%d/%m/%Y') if i.due_date else 'N/A',
        'total_amount': float(i.total_amount or 0),
        'paid_amount': float(i.paid_amount or 0),
        'balance': float(i.balance or 0),
        'status': getattr(i, 'status', 'unpaid'),
        'recorded_by': getattr(i, 'recorded_by_name', 'N/A')
    } for i in invoices]
    
    # Calculate totals
    summary = {
        'total': sum(float(i.total_amount or 0) for i in invoices),
        'paid': sum(float(i.paid_amount or 0) for i in invoices),
        'balance': sum(float(i.balance or 0) for i in invoices)
    }
    
    return jsonify({
        'success': True,
        'invoices': invoice_list,
        'summary': summary,
        'count': len(invoice_list)
    })

@payment_bp.route('/invoices/<int:invoice_id>', methods=['GET'])
@login_required
@admin_required
def invoice_read(invoice_id):
    """View single invoice details"""
    invoice = Invoice.query.get_or_404(invoice_id)
    
    payments = Payment.query.filter_by(
        invoice_id=invoice_id
    ).order_by(
        Payment.payment_date.desc()
    ).all()

    # Permission logic
    can_modify = (
        (current_user.role == 'super_admin'
         or invoice.created_by_id == current_user.user_id)
        and invoice.paid_amount == 0
    )

    return render_template(
        'payments/invoice_detail.html',
        invoice=invoice,
        payments=payments,
        can_modify=can_modify
    )

# ---------- UPDATE ----------
@payment_bp.route('/invoices/<int:invoice_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def invoice_update(invoice_id):
    """Edit invoice - only if no payments made"""
    invoice = Invoice.query.get_or_404(invoice_id)
    
    # CONSTRAINT: Cannot edit if payments exist
    if invoice.paid_amount > 0:
        flash('Cannot edit invoice with existing payments. Delete payments first.', 'danger')
        return redirect(url_for('payment.invoice_read', invoice_id=invoice_id))
    
    if request.method == 'POST':
        try:
            # Update fields
            invoice.invoice_type = request.form.get('invoice_type')
            invoice.description = request.form.get('description')
            invoice.academic_year = request.form.get('academic_year')
            invoice.semester = request.form.get('semester')
            
            # Update amount
            new_amount = Decimal(str(request.form.get('total_amount', '0')))
            if new_amount <= 0:
                flash('Amount must be greater than zero', 'danger')
                return redirect(url_for('payment.invoice_update', invoice_id=invoice_id))
            
            invoice.total_amount = new_amount
            invoice.balance = new_amount  # Since paid_amount is 0
            
            # Update due date
            due_date_str = request.form.get('due_date')
            if due_date_str:
                invoice.due_date = datetime.strptime(due_date_str, '%Y-%m-%d').date()
            else:
                invoice.due_date = None
            
            db.session.commit()
            flash('Invoice updated successfully!', 'success')
            return redirect(url_for('payment.invoice_read', invoice_id=invoice_id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating invoice: {str(e)}', 'danger')
            return redirect(url_for('payment.invoice_update', invoice_id=invoice_id))
    
    # GET request
    return render_template('payments/invoice_edit.html', invoice=invoice)

# Add this to your payment.py file

@payment_bp.route('/api/student/<int:student_id>/invoices/<string:invoice_type>')
@login_required
@admin_required
def api_student_invoices_by_type(student_id, invoice_type):
    """Get student's invoices by type (academic or hostel) for modal display"""
    
    # Fetch invoices for this student and type
    invoices = Invoice.query.filter_by(
        student_id=student_id,
        invoice_type=invoice_type
    ).order_by(Invoice.issue_date.desc()).all()
    
    # Calculate totals
    total_amount = sum(inv.total_amount for inv in invoices)
    total_paid = sum(inv.paid_amount for inv in invoices)
    total_balance = sum(inv.balance for inv in invoices)
    
    # Format invoice data
    invoice_list = []
    for inv in invoices:
        invoice_list.append({
            'id': inv.id,
            'invoice_number': inv.invoice_number,
            'description': inv.description,
            'issue_date': inv.issue_date.strftime('%Y-%m-%d') if inv.issue_date else 'N/A',
            'total_amount': float(inv.total_amount),
            'paid_amount': float(inv.paid_amount),
            'balance': float(inv.balance),
            'status': inv.status
        })
    
    return jsonify({
        'invoices': invoice_list,
        'summary': {
            'total': float(total_amount),
            'paid': float(total_paid),
            'balance': float(total_balance)
        }
    })



# ---------- DELETE ----------
@payment_bp.route('/invoices/<int:invoice_id>/delete', methods=['POST'])
@login_required
@admin_required
def invoice_delete(invoice_id):
    """Delete invoice - only if no payments made"""
    invoice = Invoice.query.get_or_404(invoice_id)
    
    # CONSTRAINT: Cannot delete if payments exist
    if invoice.paid_amount > 0:
        flash('Cannot delete invoice with existing payments. Delete payments first.', 'danger')
        return redirect(url_for('payment.invoice_read', invoice_id=invoice_id))
    
    try:
        student_id = invoice.student.student_id
        invoice_number = invoice.invoice_number
        
        db.session.delete(invoice)
        db.session.commit()
        
        flash(f'Invoice {invoice_number} deleted successfully!', 'success')
        return redirect(url_for('payment.invoice_list'))
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting invoice: {str(e)}', 'danger')
        return redirect(url_for('payment.invoice_read', invoice_id=invoice_id))


# ==================== PAYMENT CRUD ====================

# ---------- CREATE ----------
@payment_bp.route('/payments/new', methods=['GET'])
@login_required
@admin_required
def payment_new():
    """Step 1: Select student for new payment"""
    return render_template('payments/payment_new_select_student.html')

@payment_bp.route('/payments/new/<string:student_id>', methods=['GET', 'POST'])
@login_required
@admin_required
def payment_create(student_id):
    """Create new payment with proper status handling and global sync"""
    student = Student.query.filter_by(student_id=student_id).first_or_404()
    
    # Get only unpaid invoices
    unpaid_invoices = Invoice.query.filter_by(student_id=student.id).filter(
        Invoice.balance > 0
    ).order_by(Invoice.issue_date.desc()).all()
    
    available_fee_items = FeeItem.query.filter_by(is_active=True).all()
    
    if not unpaid_invoices:
        flash('No unpaid invoices found for this student', 'warning')
        return redirect(url_for('super_admin.student_detail', student_id=student_id))
    
    if request.method == 'POST':
        try:
            invoice_id = request.form.get('invoice_id', type=int)
            amount_raw = request.form.get('amount', type=float)
            payment_method = request.form.get('payment_method')
            reference_number = request.form.get('reference_number')
            payment_date_str = request.form.get('payment_date')
            description = request.form.get('description')
            payment_status = request.form.get('status', 'completed')
            recorded_by_id = request.form.get('recorded_by_id')
            
            if payment_status not in ['completed', 'pending', 'failed']:
                payment_status = 'completed'
            
            fee_item_id = request.form.get('fee_item_id', type=int)
            selected_fee_name = request.form.get('selected_fee_name')
            
            if not invoice_id or amount_raw is None or not payment_method:
                flash('Please fill in all required fields', 'danger')
                return redirect(url_for('payment.payment_create', student_id=student_id))
            
            invoice = Invoice.query.get_or_404(invoice_id)
            
            if invoice.student_id != student.id:
                flash('Invalid invoice for this student', 'danger')
                return redirect(url_for('payment.payment_create', student_id=student_id))
            
            if invoice.invoice_type == 'other' and not fee_item_id:
                flash('Please select which fee item this payment is for', 'danger')
                return redirect(url_for('payment.payment_create', student_id=student_id))
            
            amount = Decimal(str(amount_raw))
            
            if amount <= 0:
                flash('Payment amount must be greater than zero', 'danger')
                return redirect(url_for('payment.payment_create', student_id=student_id))
            
            if amount > invoice.balance:
                flash(f'Payment amount exceeds balance (TZS {invoice.balance:,.2f})', 'danger')
                return redirect(url_for('payment.payment_create', student_id=student_id))
            
            payment_date = datetime.now()
            if payment_date_str:
                try:
                    payment_date = datetime.strptime(payment_date_str, '%Y-%m-%d')
                except ValueError:
                    pass

            payment_description = description or f"Payment for {invoice.invoice_number}"
            if invoice.invoice_type == 'other' and selected_fee_name:
                payment_description = f"Payment for {selected_fee_name} - {invoice.invoice_number}"
                if description: payment_description += f" ({description})"
            
            stay_from = request.form.get('stay_from')
            stay_to = request.form.get('stay_to')
            if stay_from and stay_to:
                payment_description += f" (Period: {stay_from} to {stay_to})"

            payment = Payment(
                student_id=student.id,
                invoice_id=invoice.id,
                amount=amount,
                payment_date=payment_date,
                payment_method=payment_method,
                reference_number=reference_number,
                description=payment_description,
                status=payment_status,
                recorded_by_id=current_user.user_id
            )

            db.session.add(payment)
            db.session.flush() 
            
            if not payment.payment_number:
                payment.payment_number = f"PAY{payment.payment_id:06d}"
            
            # --- START LOGIC UPDATE ---
            if payment_status == 'completed':
                # Update invoice balances
                invoice.paid_amount = Decimal(str(invoice.paid_amount or 0)) + amount
                invoice.balance = Decimal(str(invoice.total_amount)) - invoice.paid_amount
                
                if invoice.balance <= 0:
                    invoice.status = 'paid'
                    invoice.balance = Decimal('0.00')
                elif invoice.paid_amount > 0:
                    invoice.status = 'partial'
                else:
                    invoice.status = 'unpaid'
                
                # Update student balance
                if student.balance is not None:
                    current_bal = Decimal(str(student.balance))
                    student.balance = float(current_bal - amount)

                # --- NEW GLOBAL LOGIC ---
                db.session.commit() # Save invoice/payment first
                sync_student_global_status(student.id) # Then update student status
                # ------------------------
            else:
                db.session.commit()
                flash(f'Payment recorded as {payment_status}.', 'info')
            # --- END LOGIC UPDATE ---

            status_text = payment_status.title()
            flash(f'Payment recorded! Amount: TZS {amount:,.2f} - Status: {status_text}', 'success')
            
            return redirect(url_for('payment.payment_read', payment_id=payment.payment_id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error creating payment: {str(e)}', 'danger')
            return redirect(url_for('payment.payment_create', student_id=student_id))
    
    # GET request logic
    from app.routes.payment import get_student_financial_summary
    summary = get_student_financial_summary(student)
    
    return render_template('payments/payment_create_form.html',
                         student=student,
                         invoices=unpaid_invoices,
                         other_fee_items=available_fee_items,
                         summary=summary,
                         recorded_by_id=current_user.user_id,
                         today=datetime.now().strftime('%Y-%m-%d'))

@payment_bp.route('/payments/<int:payment_id>/update-status', methods=['POST'])
@login_required
@admin_required
def update_payment_status(payment_id):
    """Update payment status and trigger global student standing sync"""
    try:
        payment = Payment.query.get_or_404(payment_id)
        data = request.get_json() if request.is_json else request.form
        new_status = data.get('status')
        
        if new_status not in ['completed', 'pending', 'failed']:
            if request.is_json:
                return jsonify({'success': False, 'message': 'Invalid status'}), 400
            flash('Invalid status', 'danger')
            return redirect(url_for('payment.payment_read', payment_id=payment_id))
        
        old_status = payment.status
        
        # If no change, return early
        if old_status == new_status:
            if request.is_json:
                return jsonify({'success': True, 'message': 'Status unchanged'})
            flash('Status unchanged', 'info')
            return redirect(url_for('payment.payment_read', payment_id=payment_id))
        
        # Update the payment status itself
        payment.status = new_status
        
        invoice = payment.invoice
        student = payment.student
        amount = Decimal(str(payment.amount))
        
        # --- LOGIC FOR STATUS TRANSITIONS ---
        
        # Scenario A: Moving TO 'completed' (Adding money to the system)
        if new_status == 'completed' and old_status != 'completed':
            if invoice:
                invoice.paid_amount = Decimal(str(invoice.paid_amount or 0)) + amount
                invoice.balance = invoice.total_amount - invoice.paid_amount
                # Update specific invoice status
                if invoice.balance <= 0:
                    invoice.status = 'paid'
                    invoice.balance = Decimal('0.00')
                else:
                    invoice.status = 'partial'
            
            # Update student master balance field
            if student and student.balance is not None:
                student.balance = float(Decimal(str(student.balance)) - amount)
        
        # Scenario B: Moving FROM 'completed' to something else (Removing money)
        elif old_status == 'completed' and new_status in ['pending', 'failed']:
            if invoice:
                invoice.paid_amount = Decimal(str(invoice.paid_amount or 0)) - amount
                if invoice.paid_amount < 0:
                    invoice.paid_amount = Decimal('0.00')
                
                invoice.balance = invoice.total_amount - invoice.paid_amount
                # Revert specific invoice status
                invoice.status = 'partial' if invoice.paid_amount > 0 else 'unpaid'
            
            # Revert student master balance field
            if student and student.balance is not None:
                student.balance = float(Decimal(str(student.balance)) + amount)
        
        # Save the specific invoice/payment changes first
        db.session.commit()
        
        # --- NEW GLOBAL LOGIC ---
        # Recalculate if the student is globally 'cleared', 'partial', or 'unpaid'
        sync_student_global_status(payment.student_id)
        # ------------------------
        
        message = f'Payment status updated from {old_status} to {new_status} and global standing synced.'
        
        if request.is_json:
            return jsonify({'success': True, 'message': message})
        
        flash(message, 'success')
        return redirect(url_for('payment.payment_read', payment_id=payment_id))
        
    except Exception as e:
        db.session.rollback()
        error_msg = f'Error updating status: {str(e)}'
        if request.is_json:
            return jsonify({'success': False, 'message': error_msg}), 500
        flash(error_msg, 'danger')
        return redirect(url_for('payment.payment_read', payment_id=payment_id))

@payment_bp.route('/api/invoice/<int:invoice_id>/fee-items-status')
@login_required
@admin_required
def api_invoice_fee_items_status(invoice_id):
    """Get payment status for each fee item in an 'other' invoice"""
    
    invoice = Invoice.query.get_or_404(invoice_id)
    
    # Get all payments for this invoice
    payments = Payment.query.filter_by(invoice_id=invoice_id).all()
    
    # Get all active fee items
    fee_items = FeeItem.query.filter_by(is_active=True).all()
    
    # Calculate paid amount per fee item by parsing payment descriptions
    fee_item_status = []
    
    for fee_item in fee_items:
        paid_amount = Decimal('0')
        
        # Sum up all payments that mention this fee item in description
        for payment in payments:
            if payment.description and fee_item.name.lower() in payment.description.lower():
                paid_amount += Decimal(str(payment.amount))
        
        total_amount = Decimal(str(fee_item.amount))
        remaining_amount = total_amount - paid_amount
        
        fee_item_status.append({
            'fee_id': fee_item.id,
            'fee_name': fee_item.name,
            'total': float(total_amount),
            'paid': float(paid_amount),
            'remaining': float(max(remaining_amount, 0))
        })
    
    return jsonify({
        'invoice_id': invoice_id,
        'invoice_balance': float(invoice.balance),
        'fee_items': fee_item_status
    })
# ---------- READ ----------
@payment_bp.route('/payments')
@login_required
@admin_required
def payment_list():
    """List all payments with proper status handling"""
    page = request.args.get('page', 1, type=int)
    search_query = request.args.get('search', '')
    selected_status = request.args.get('status', '')
    selected_method = request.args.get('method', '')
    from_date = request.args.get('from_date', '')
    to_date = request.args.get('to_date', '')
    
    # Base query
    query = Payment.query.join(Student)
    query = Payment.query.join(Student).options(
        db.joinedload(Payment.recorded_by)  # ADD THIS LINE
    )
    
    # Apply filters
    if search_query:
        query = query.filter(
            or_(
                Student.full_name.ilike(f'%{search_query}%'),
                Student.student_id.ilike(f'%{search_query}%'),
                Payment.payment_number.ilike(f'%{search_query}%'),
                Payment.reference_number.ilike(f'%{search_query}%')
            )
        )
    
    if selected_status:
        query = query.filter(Payment.status == selected_status)
    
    if selected_method:
        query = query.filter(Payment.payment_method == selected_method)
    
    if from_date:
        from_date_obj = datetime.strptime(from_date, '%Y-%m-%d')
        query = query.filter(Payment.payment_date >= from_date_obj)
    
    if to_date:
        to_date_obj = datetime.strptime(to_date, '%Y-%m-%d')
        query = query.filter(Payment.payment_date <= to_date_obj)
    
    # Order by most recent first
    query = query.order_by(Payment.payment_date.desc())
    
    # Paginate
    payments = query.paginate(page=page, per_page=20, error_out=False)
    
    # Calculate statistics
    total_amount = db.session.query(func.sum(Payment.amount)).filter(
        Payment.status == 'completed'
    ).scalar() or 0
    
    completed_count = Payment.query.filter(Payment.status == 'completed').count()
    pending_count = Payment.query.filter(Payment.status == 'pending').count()
    failed_count = Payment.query.filter(Payment.status == 'failed').count()
    
    return render_template(
        'payments/payment_list.html',
        payments=payments,
        search_query=search_query,
        selected_status=selected_status,
        selected_method=selected_method,
        from_date=from_date,
        to_date=to_date,
        total_amount=total_amount,
        completed_count=completed_count,
        pending_count=pending_count,
        failed_count=failed_count
    )

@payment_bp.route('/payments/<int:payment_id>', methods=['GET'])
@login_required
@admin_required
def payment_read(payment_id):
    """View single payment details"""
    payment = Payment.query.get_or_404(payment_id)
    
    return render_template('payments/payment_detail.html', payment=payment)


# ---------- UPDATE ----------
@payment_bp.route('/payments/<int:payment_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def payment_update(payment_id):
    """Edit payment details"""
    payment = Payment.query.get_or_404(payment_id)
    old_amount = payment.amount
    
    if request.method == 'POST':
        try:
            new_amount = Decimal(str(request.form.get('amount', '0')))
            payment_method = request.form.get('payment_method')
            reference_number = request.form.get('reference_number')
            description = request.form.get('description')
            status = request.form.get('status')
            
            # Validate amount
            if new_amount <= 0:
                flash('Payment amount must be greater than zero', 'danger')
                return redirect(url_for('payment.payment_update', payment_id=payment_id))
            
            # Check if new amount is valid for invoice
            if payment.invoice:
                invoice = payment.invoice
                amount_diff = new_amount - old_amount
                new_balance = invoice.balance - amount_diff
                
                if new_balance < 0:
                    flash(f'New amount would exceed invoice total', 'danger')
                    return redirect(url_for('payment.payment_update', payment_id=payment_id))
            
            # Update payment
            payment.amount = new_amount
            payment.payment_method = payment_method
            payment.reference_number = reference_number
            payment.description = description
            payment.status = status
            
            # Update invoice if amount changed
            if new_amount != old_amount and payment.invoice:
                invoice = payment.invoice
                amount_diff = new_amount - old_amount
                
                invoice.paid_amount += amount_diff
                invoice.balance -= amount_diff
                
                # Update invoice status
                if invoice.balance <= 0:
                    invoice.status = 'paid'
                elif invoice.paid_amount > 0:
                    invoice.status = 'partial'
                else:
                    invoice.status = 'unpaid'
                
                # Update student balance
                student = payment.student
                if student.balance:
                    student.balance = Decimal(str(student.balance)) - amount_diff
            
            db.session.commit()
            flash('Payment updated successfully!', 'success')
            return redirect(url_for('payment.payment_read', payment_id=payment_id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating payment: {str(e)}', 'danger')
            return redirect(url_for('payment.payment_update', payment_id=payment_id))
    
    # GET request
    return render_template('payments/payment_edit.html', payment=payment)


# ---------- DELETE ----------
from decimal import Decimal

@payment_bp.route('/payments/<int:payment_id>/delete', methods=['POST'])
@login_required
@admin_required
def payment_delete(payment_id):
    payment = Payment.query.get_or_404(payment_id)

    try:
        payment_number = payment.payment_number
        amount = Decimal(payment.amount)

        # Reverse invoice updates
        if payment.invoice:
            invoice = payment.invoice

            invoice.paid_amount = Decimal(invoice.paid_amount) - amount
            invoice.balance = Decimal(invoice.balance) + amount

            # Update invoice status
            if invoice.balance >= Decimal(invoice.total_amount):
                invoice.status = 'unpaid'
            elif invoice.paid_amount > 0:
                invoice.status = 'partial'
            else:
                invoice.status = 'unpaid'

        # Reverse student balance
        if payment.student and payment.student.balance is not None:
            payment.student.balance = Decimal(payment.student.balance) + amount

        db.session.delete(payment)
        db.session.commit()

        flash(
            f'Payment {payment_number} deleted successfully! '
            f'Amount TZS {float(amount):,.2f} reversed.',
            'success'
        )
        return redirect(url_for('payment.payment_list'))

    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting payment: {str(e)}', 'danger')
        return redirect(url_for('payment.payment_read', payment_id=payment_id))
    
# ==================== CORE CALCULATION FUNCTIONS ====================
def calculate_hostel_fee(student):
    """
    Calculate hostel fee - Returns 0 if student has checked out or is inactive
    
    NEW: Checks both room checkout AND student status
    """
    from datetime import datetime
    
    # CRITICAL: Check if student is active
    if student.status and student.status.lower() not in ['active', 'enrolled']:
        print(f"DEBUG: Student {student.student_id} is {student.status} - no hostel fee")
        return Decimal('0.00')
    
    # Check accommodation status
    if not student.accommodation_status:
        print(f"DEBUG: Student {student.student_id} has no accommodation_status")
        return Decimal('0.00')
    
    accommodation = AccommodationStatus.query.get(student.accommodation_status)
    if not accommodation:
        return Decimal('0.00')
    
    status_lower = accommodation.status_name.lower()
    if status_lower not in ['hostel', 'day']:
        return Decimal('0.00')
    
    # Check for ACTIVE room assignment (check_out_date = NULL)
    active_room = StudentRoom.query.filter_by(
        student_id=student.student_id,
        check_out_date=None
    ).first()
    
    if not active_room:
        print(f"DEBUG: No active room - student has checked out or never assigned")
        return Decimal('0.00')
    
    # Get monthly fee
    hostel = db.session.query(Hostel).join(Room).filter(
        Room.room_id == active_room.room_id
    ).first()
    
    monthly_fee = Decimal('30000.00')
    if hostel and hostel.monthly_fee:
        monthly_fee = Decimal(str(hostel.monthly_fee))
    
    # Calculate months stayed
    check_in_date = active_room.check_in_date
    today = datetime.now()
    
    year_diff = today.year - check_in_date.year
    month_diff = today.month - check_in_date.month
    months_stayed = max((year_diff * 12) + month_diff, 1)
    
    # Cap at program duration
    if student.program:
        program_months = 0
        if student.program.duration_years:
            program_months += student.program.duration_years * 12
        if hasattr(student.program, 'duration_months') and student.program.duration_months:
            program_months += student.program.duration_months
        
        if program_months > 0:
            months_stayed = min(months_stayed, program_months)
    
    total_fee = monthly_fee * months_stayed
    
    print(f"DEBUG: Hostel fee: {monthly_fee} × {months_stayed} months = TZS {total_fee:,.2f}")
    return total_fee

def calculate_academic_fee(student):
    """
    Calculate academic fee - Returns 0 if student is withdrawn/inactive
    
    NEW: Checks student status before returning fee
    """
    # CRITICAL: Check if student is active
    if student.status and student.status.lower() not in ['active', 'enrolled']:
        print(f"DEBUG: Student {student.student_id} is {student.status} - no academic fee")
        return Decimal('0.00')
    
    if not student.program or not student.program.amount:
        return Decimal('0.00')
    
    return Decimal(str(student.program.amount))

def get_student_financial_summary(student):
    """
    Get comprehensive financial summary for a student
    Shows total fees owed, paid, and outstanding balance
    
    Returns:
        dict: Financial summary with academic, hostel, and overall totals
    """
    
    # Academic Fees
    academic_total = calculate_academic_fee(student)
    academic_invoices = Invoice.query.filter_by(
        student_id=student.id,
        invoice_type='academic'
    ).all()
    academic_paid = sum(inv.paid_amount for inv in academic_invoices)
    academic_balance = academic_total - academic_paid
    
    # Hostel Fees
    hostel_total = calculate_hostel_fee(student)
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
        },
        'hostel': {
            'total': hostel_total,
            'paid': hostel_paid,
            'balance': hostel_balance,
        },
        'overall': {
            'total': total_fees,
            'paid': total_paid,
            'balance': total_balance
        }
    }

def get_student_financial_summary(student):
    """
    Get complete financial summary for a student
    Shows what they OWE vs what they've PAID
    """
    
    # Academic Fees
    academic_total = calculate_academic_fee(student)
    academic_invoices = Invoice.query.filter_by(
        student_id=student.id,
        invoice_type='academic'
    ).all()
    academic_paid = sum(inv.paid_amount for inv in academic_invoices)
    academic_balance = academic_total - academic_paid
    
    # Hostel Fees
    hostel_total = calculate_hostel_fee(student)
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
        },
        'hostel': {
            'total': hostel_total,
            'paid': hostel_paid,
            'balance': hostel_balance,
        },
        'overall': {
            'total': total_fees,
            'paid': total_paid,
            'balance': total_balance
        }
    }

# ==================== STUDENT WITHDRAWAL & STATUS MANAGEMENT ====================

def withdraw_student(student_id, reason_category, reason_details, 
                    checkout_hostel=True, effective_date=None, admin_id=None):
    """
    Withdraw a student from college
    
    This will:
    1. Change student status to 'withdrawn'
    2. Check out from hostel if applicable
    3. Record reason for withdrawal
    4. Stop future fee calculations
    5. Keep existing invoices/payments as historical records
    """
    from app.models import StudentStatusHistory
    
    student = Student.query.filter_by(student_id=student_id).first()
    if not student:
        return {'success': False, 'message': 'Student not found'}
    
    if effective_date is None:
        effective_date = datetime.now().date()
    
    try:
        # Get current financial status
        summary = get_student_financial_summary(student)
        final_balance = summary['overall']['balance']
        
        # Check out from hostel if needed
        hostel_checked_out = False
        if checkout_hostel:
            active_room = StudentRoom.query.filter_by(
                student_id=student.student_id,
                check_out_date=None
            ).first()
            
            if active_room:
                active_room.check_out_date = effective_date
                
                # Update room occupancy
                room = Room.query.get(active_room.room_id)
                if room and room.occupants > 0:
                    room.occupants -= 1
                    
                    # Update hostel availability
                    hostel = Hostel.query.get(room.hostel_id)
                    if hostel:
                        hostel.available_rooms = hostel.capacity - db.session.query(
                            func.sum(Room.occupants)
                        ).filter(Room.hostel_id == hostel.hostel_id).scalar()
                
                hostel_checked_out = True
        
        # Record status change
        status_change = StudentStatusHistory(
            student_id=student.student_id,
            previous_status=student.status,
            new_status='withdrawn',
            reason_category=reason_category,
            reason_details=reason_details,
            effective_date=effective_date,
            hostel_checked_out=hostel_checked_out,
            final_balance_at_withdrawal=final_balance,
            changed_by_admin_id=admin_id
        )
        
        db.session.add(status_change)
        
        # Update student status
        student.status = 'withdrawn'
        
        # Deactivate user account if exists
        if student.user:
            student.user.is_active = False
        
        db.session.commit()
        
        return {
            'success': True,
            'message': f'Student {student.full_name} withdrawn successfully',
            'hostel_checked_out': hostel_checked_out,
            'final_balance': float(final_balance)
        }
        
    except Exception as e:
        db.session.rollback()
        return {'success': False, 'message': str(e)}


def put_student_on_break(student_id, reason_category, reason_details, 
                         expected_return_date=None, checkout_hostel=True, 
                         effective_date=None, admin_id=None):
    """
    Put a student on temporary break/leave
    """
    from app.models import StudentStatusHistory
    
    student = Student.query.filter_by(student_id=student_id).first()
    if not student:
        return {'success': False, 'message': 'Student not found'}
    
    if effective_date is None:
        effective_date = datetime.now().date()
    
    try:
        # Get current financial status
        summary = get_student_financial_summary(student)
        current_balance = summary['overall']['balance']
        
        # Check out from hostel if requested
        hostel_checked_out = False
        if checkout_hostel:
            active_room = StudentRoom.query.filter_by(
                student_id=student.student_id,
                check_out_date=None
            ).first()
            
            if active_room:
                active_room.check_out_date = effective_date
                
                # Update room occupancy
                room = Room.query.get(active_room.room_id)
                if room and room.occupants > 0:
                    room.occupants -= 1
                
                hostel_checked_out = True
        
        # Record status change
        status_change = StudentStatusHistory(
            student_id=student.student_id,
            previous_status=student.status,
            new_status='on_break',
            reason_category=reason_category,
            reason_details=reason_details,
            effective_date=effective_date,
            expected_return_date=expected_return_date,
            hostel_checked_out=hostel_checked_out,
            final_balance_at_withdrawal=current_balance,
            changed_by_admin_id=admin_id
        )
        
        db.session.add(status_change)
        
        # Update student status
        student.status = 'on_break'
        
        db.session.commit()
        
        return {
            'success': True,
            'message': f'Student {student.full_name} placed on break',
            'hostel_checked_out': hostel_checked_out,
            'expected_return': expected_return_date.strftime('%Y-%m-%d') if expected_return_date else None
        }
        
    except Exception as e:
        db.session.rollback()
        return {'success': False, 'message': str(e)}


def reactivate_student(student_id, reassign_room=False, room_id=None, admin_id=None):
    """
    Reactivate a student who was on break
    """
    from app.models import StudentStatusHistory
    
    student = Student.query.filter_by(student_id=student_id).first()
    if not student:
        return {'success': False, 'message': 'Student not found'}
    
    try:
        # Record reactivation
        status_change = StudentStatusHistory(
            student_id=student.student_id,
            previous_status=student.status,
            new_status='active',
            reason_category='reactivation',
            reason_details='Student returned from break',
            effective_date=datetime.now().date(),
            changed_by_admin_id=admin_id
        )
        
        db.session.add(status_change)
        
        # Reactivate student
        student.status = 'active'
        
        # Reactivate user account
        if student.user:
            student.user.is_active = True
        
        # Reassign to hostel if requested
        room_assigned = False
        if reassign_room and room_id:
            room = Room.query.get(room_id)
            if room and room.occupants < room.capacity:
                new_assignment = StudentRoom(
                    student_id=student.student_id,
                    room_id=room_id,
                    check_in_date=datetime.now()
                )
                db.session.add(new_assignment)
                
                room.occupants += 1
                room_assigned = True
        
        db.session.commit()
        
        return {
            'success': True,
            'message': f'Student {student.full_name} reactivated successfully',
            'room_assigned': room_assigned
        }
        
    except Exception as e:
        db.session.rollback()
        return {'success': False, 'message': str(e)}
        
# ==================== API ENDPOINTS ====================


@payment_bp.route('/api/students/search')
@login_required
@admin_required
def api_search_students():
    """Search students for invoice/payment creation"""
    query = request.args.get('q', '').strip()
    
    if len(query) < 2:
        return jsonify({'students': []})
    
    students = Student.query.filter(
        db.or_(
            Student.student_id.ilike(f'%{query}%'),
            Student.full_name.ilike(f'%{query}%')
        )
    ).limit(10).all()
    
    results = []
    for student in students:
        results.append({
            'id': student.id,
            'student_id': student.student_id,
            'full_name': student.full_name,
            'program': student.program.program_name if student.program else None,
            'balance': float(student.balance or 0)
        })
    
    return jsonify({'students': results})


@payment_bp.route('/api/students/<string:student_id>/unpaid-invoices')
@login_required
@admin_required
def api_student_unpaid_invoices(student_id):
    """Get student's unpaid invoices for payment"""
    student = Student.query.filter_by(student_id=student_id).first_or_404()
    
    invoices = Invoice.query.filter_by(student_id=student.id).filter(
        Invoice.balance > 0
    ).order_by(Invoice.issue_date.desc()).all()
    
    results = []
    for invoice in invoices:
        results.append({
            'id': invoice.id,
            'invoice_number': invoice.invoice_number,
            'type': invoice.invoice_type,
            'total_amount': float(invoice.total_amount),
            'paid_amount': float(invoice.paid_amount),
            'balance': float(invoice.balance),
            'status': invoice.status
        })
    
    return jsonify({'invoices': results})

def sync_student_global_status(student_id):
    """
    Recalculates the global financial standing of a student.
    Logic: Sum of all Invoice Totals vs Sum of all Invoice Paid Amounts.
    """
    from app.models import Student, Invoice
    student = Student.query.get(student_id)
    if not student:
        return

    # Aggregate all invoice data for this student
    totals = db.session.query(
        func.sum(Invoice.total_amount).label('required'),
        func.sum(Invoice.paid_amount).label('contributed')
    ).filter(Invoice.student_id == student_id).first()

    required = totals.required or Decimal('0.00')
    contributed = totals.contributed or Decimal('0.00')

    # Apply Global Status Logic
    if required == 0:
        student.status = 'active' # Default if no debt
    elif contributed >= required:
        student.status = 'cleared'
    elif contributed > 0:
        student.status = 'partial'
    else:
        student.status = 'unpaid'

    db.session.commit()
    return student.status