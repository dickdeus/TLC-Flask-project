from flask import Blueprint, send_from_directory, current_app, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from ..models import db, Expense, ExpenseCategory
from datetime import datetime, date
from decimal import Decimal
import os
from werkzeug.utils import secure_filename
from ..utils.financial_utils import (
    get_financial_overview, 
    get_expenses_by_category,
    get_monthly_comparison,
    validate_expense_approval
)

expenses_bp = Blueprint('expenses', __name__, url_prefix='/expenses')

# At the top of your expenses.py file, update this:
UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'uploads', 'expense_documents')
ALLOWED_EXTENSIONS = {'pdf', 'jpg', 'jpeg', 'png', 'doc', 'docx', 'xls', 'xlsx'}
MAX_FILE_SIZE = 10 * 1024 * 1024

def allowed_file(filename):
    """Check if file extension is allowed"""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def save_expense_documents(files):
    """Save uploaded expense documents and return list of filenames"""
    if not os.path.exists(UPLOAD_FOLDER):
        os.makedirs(UPLOAD_FOLDER)
    
    saved_files = []
    
    for file in files:
        if file and file.filename and allowed_file(file.filename):
            # Create unique filename
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = secure_filename(file.filename)
            name, ext = os.path.splitext(filename)
            unique_filename = f"{name}_{timestamp}{ext}"
            
            # Save file
            filepath = os.path.join(UPLOAD_FOLDER, unique_filename)
            file.save(filepath)
            saved_files.append(unique_filename)
    
    return saved_files


# ==================== EXPENSE CATEGORIES (Settings) ====================

@expenses_bp.route('/categories')
@login_required
def list_categories():
    """List all expense categories"""
    if current_user.role not in ['admin', 'super_admin']:
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard'))
    
    categories = ExpenseCategory.query.all()
    return render_template('expenses/categories.html', categories=categories)


@expenses_bp.route('/categories/add', methods=['GET', 'POST'])
@login_required
def add_category():
    """Add new expense category"""
    if current_user.role not in ['admin', 'super_admin']:
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        category_name = request.form.get('category_name')
        description = request.form.get('description')
        
        if not category_name:
            flash('Category name is required', 'danger')
            return redirect(request.url)
        
        # Check if category exists
        existing = ExpenseCategory.query.filter_by(category_name=category_name).first()
        if existing:
            flash('Category already exists', 'danger')
            return redirect(request.url)
        
        new_category = ExpenseCategory(
            category_name=category_name,
            description=description
        )
        
        db.session.add(new_category)
        db.session.commit()
        
        flash('Expense category added successfully', 'success')
        return redirect(url_for('expenses.list_categories'))
    
    return render_template('expenses/add_category.html')


@expenses_bp.route('/categories/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_category(id):
    """Edit expense category"""
    if current_user.role not in ['admin', 'super_admin']:
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard'))
    
    category = ExpenseCategory.query.get_or_404(id)
    
    if request.method == 'POST':
        category_name = request.form.get('category_name')
        description = request.form.get('description')
        is_active = request.form.get('is_active') == 'on'
        
        category.category_name = category_name
        category.description = description
        category.is_active = is_active
        
        db.session.commit()
        flash('Category updated successfully', 'success')
        return redirect(url_for('expenses.list_categories'))
    
    return render_template('expenses/edit_category.html', category=category)


# ==================== UPDATED EXPENSES MANAGEMENT WITH ALL FIXES ====================

@expenses_bp.route('/')
@login_required
def list_expenses():
    """List all expenses with filters - EXCLUDE SOFT DELETED FOR CURRENT USER"""
    if current_user.role not in ['admin', 'super_admin', 'lecturer']:
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard'))
    
    # Filters
    category_id = request.args.get('category_id', type=int)
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    status = request.args.get('status')
    
    # Use joinedload to eagerly load relationships
    from sqlalchemy.orm import joinedload
    
    query = Expense.query.options(
        joinedload(Expense.approved_by),
        joinedload(Expense.recorded_by),
        joinedload(Expense.category),
        joinedload(Expense.rejected_by),
        joinedload(Expense.deleted_by)
    )
    
    # CRITICAL: Filter out soft-deleted expenses for this user
    # Super admin sees all non-deleted, others only see their own non-deleted
    if current_user.role == 'super_admin':
        query = query.filter_by(is_deleted=False)
    else:
        # Regular users only see their own recorded expenses that aren't deleted
        query = query.filter_by(is_deleted=False, recorded_by_id=current_user.user_id)
    
    if category_id:
        query = query.filter_by(category_id=category_id)
    if start_date:
        query = query.filter(Expense.expense_date >= datetime.strptime(start_date, '%Y-%m-%d'))
    if end_date:
        query = query.filter(Expense.expense_date <= datetime.strptime(end_date, '%Y-%m-%d'))
    if status:
        query = query.filter_by(status=status)
    
    expenses = query.order_by(Expense.expense_date.desc()).all()
    categories = ExpenseCategory.query.filter_by(is_active=True).all()
    
    return render_template('expenses/list.html', 
                         expenses=expenses, 
                         categories=categories)


@expenses_bp.route('/add', methods=['GET', 'POST'])
@login_required
def add_expense():
    """Add new expense with automatic date and optional file attachments - ALWAYS starts as pending"""
    if current_user.role not in ['admin', 'super_admin']:
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    if request.method == 'POST':
        try:
            category_id = request.form.get('category_id', type=int)
            description = request.form.get('description')
            amount = request.form.get('amount', type=float)
            expense_date_str = request.form.get('expense_date')
            payment_method = request.form.get('payment_method')
            reference_number = request.form.get('reference_number')
            paid_to = request.form.get('paid_to')
            
            # Validate required fields
            if not all([category_id, description, amount]):
                flash('Please fill all required fields', 'danger')
                return redirect(request.url)
            
            # Parse expense date
            if expense_date_str:
                expense_date = datetime.strptime(expense_date_str, '%Y-%m-%d').date()
            else:
                expense_date = date.today()
            
            # Handle file uploads
            uploaded_files = request.files.getlist('expense_documents')
            document_filenames = []
            
            if uploaded_files and uploaded_files[0].filename:
                if len(uploaded_files) > 5:
                    flash('Maximum 5 files allowed. Only the first 5 will be uploaded.', 'warning')
                    uploaded_files = uploaded_files[:5]
                
                try:
                    document_filenames = save_expense_documents(uploaded_files)
                    if document_filenames:
                        flash(f'{len(document_filenames)} document(s) uploaded successfully', 'info')
                except Exception as e:
                    flash(f'Error uploading documents: {str(e)}', 'warning')
            
            # Create expense record - ALWAYS starts as pending
            new_expense = Expense(
                category_id=category_id,
                description=description,
                amount=Decimal(str(amount)),
                expense_date=expense_date,
                payment_method=payment_method,
                reference_number=reference_number,
                paid_to=paid_to,
                recorded_by_id=current_user.user_id,
                status='pending',
                approved_by_id=None,
                approval_date=None,
                document_files=','.join(document_filenames) if document_filenames else None,
                is_deleted=False  # Explicitly set as not deleted
            )
            
            db.session.add(new_expense)
            db.session.commit()
            
            flash('Expense recorded successfully. Awaiting approval.', 'success')
            return redirect(url_for('expenses.list_expenses'))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error recording expense: {str(e)}', 'danger')
            return redirect(request.url)
    
    # GET request
    categories = ExpenseCategory.query.filter_by(is_active=True).all()
    today = date.today().strftime('%Y-%m-%d')
    
    return render_template('expenses/add.html', 
                         categories=categories,
                         today=today)


@expenses_bp.route('/view/<int:id>')
@login_required
def view_expense(id):
    """View expense details (read-only) with delete option"""
    if current_user.role not in ['admin', 'super_admin']:
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    expense = Expense.query.get_or_404(id)
    
    # Check if expense is soft-deleted
    if expense.is_deleted:
        flash('This expense has been deleted', 'warning')
        return redirect(url_for('expenses.list_expenses'))
    
    # Check access permissions
    if current_user.role != 'super_admin' and expense.recorded_by_id != current_user.user_id:
        flash('You can only view your own expenses', 'danger')
        return redirect(url_for('expenses.list_expenses'))
    
    return render_template('expenses/view.html', expense=expense)


@expenses_bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_expense(id):
    """Edit expense with file upload support"""
    if current_user.role not in ['admin', 'super_admin']:
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    expense = Expense.query.get_or_404(id)
    
    # Check if soft-deleted
    if expense.is_deleted:
        flash('Cannot edit deleted expense', 'warning')
        return redirect(url_for('expenses.list_expenses'))
    
    # Only allow editing if expense is pending
    if expense.status == 'approved':
        flash('Cannot edit approved expenses. Please create a new expense or contact super admin.', 'warning')
        return redirect(url_for('expenses.list_expenses'))
    
    # Check permissions
    if current_user.role != 'super_admin' and expense.recorded_by_id != current_user.user_id:
        flash('You can only edit your own expenses', 'danger')
        return redirect(url_for('expenses.list_expenses'))
    
    if request.method == 'POST':
        try:
            expense.category_id = request.form.get('category_id', type=int)
            expense.description = request.form.get('description')
            expense.amount = Decimal(request.form.get('amount'))
            
            expense_date_str = request.form.get('expense_date')
            if expense_date_str:
                expense.expense_date = datetime.strptime(expense_date_str, '%Y-%m-%d').date()
            
            expense.payment_method = request.form.get('payment_method')
            expense.reference_number = request.form.get('reference_number')
            expense.paid_to = request.form.get('paid_to')
            expense.notes = request.form.get('notes')
            
            # Handle new file uploads
            uploaded_files = request.files.getlist('expense_documents')
            
            if uploaded_files and uploaded_files[0].filename:
                existing_files = expense.document_files.split(',') if expense.document_files else []
                new_filenames = save_expense_documents(uploaded_files)
                all_files = existing_files + new_filenames
                expense.document_files = ','.join(all_files)
                
                if new_filenames:
                    flash(f'{len(new_filenames)} new document(s) uploaded', 'info')
            
            db.session.commit()
            flash('Expense updated successfully', 'success')
            return redirect(url_for('expenses.view_expense', id=expense.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating expense: {str(e)}', 'danger')
            return redirect(request.url)
    
    # GET request
    categories = ExpenseCategory.query.filter_by(is_active=True).all()
    
    return render_template('expenses/edit.html', 
                         expense=expense, 
                         categories=categories)


@expenses_bp.route('/documents/<filename>')
@login_required
def view_document(filename):
    """View/download expense document"""
    if current_user.role not in ['admin', 'super_admin']:
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    try:
        return send_from_directory(UPLOAD_FOLDER, filename)
    except FileNotFoundError:
        flash('Document not found', 'danger')
        return redirect(url_for('expenses.list_expenses'))


@expenses_bp.route('/approve/<int:id>', methods=['POST'])
@login_required
def approve_expense(id):
    """Approve expense - only super admin"""
    if current_user.role != 'super_admin':
        flash('Access denied', 'danger')
        return redirect(url_for('expenses.list_expenses'))

    expense = Expense.query.get_or_404(id)
    
    # Check if soft-deleted
    if expense.is_deleted:
        flash('Cannot approve deleted expense', 'warning')
        return redirect(url_for('expenses.list_expenses'))

    # Only approve if still pending
    if expense.status != 'pending':
        flash('Expense is already processed.', 'warning')
        return redirect(url_for('expenses.pending_expenses'))

    expense.status = 'approved'
    expense.approved_by_id = current_user.user_id
    expense.approval_date = datetime.utcnow()
    
    # Clear rejection data if it was previously rejected
    expense.rejection_reason = None
    expense.rejected_by_id = None
    expense.rejection_date = None

    db.session.commit()
    flash(f'Expense {expense.expense_number} approved successfully.', 'success')
    return redirect(url_for('expenses.pending_expenses'))


@expenses_bp.route('/reject/<int:id>', methods=['GET', 'POST'])
@login_required
def reject_expense(id):
    """Reject an expense with reason - ONLY Super Admin can reject"""
    if current_user.role != 'super_admin':
        flash('Only Super Admin can reject expenses', 'danger')
        return redirect(url_for('expenses.list_expenses'))
    
    expense = Expense.query.get_or_404(id)
    
    # Check if soft-deleted
    if expense.is_deleted:
        flash('Cannot reject deleted expense', 'warning')
        return redirect(url_for('expenses.list_expenses'))
    
    if expense.status == 'approved':
        flash('Cannot reject an already approved expense', 'warning')
        return redirect(url_for('expenses.list_expenses'))
    
    if request.method == 'POST':
        rejection_reason = request.form.get('rejection_reason')
        
        if not rejection_reason or rejection_reason.strip() == '':
            flash('Please provide a reason for rejection', 'danger')
            return redirect(url_for('expenses.reject_expense', id=id))
        
        # Reject the expense with reason
        expense.status = 'rejected'
        expense.rejection_reason = rejection_reason
        expense.rejected_by_id = current_user.user_id
        expense.rejection_date = datetime.utcnow()
        
        # Clear approval data
        expense.approved_by_id = None
        expense.approval_date = None
        
        db.session.commit()
        
        flash(f'Expense #{expense.expense_number} rejected', 'info')
        return redirect(url_for('expenses.list_expenses'))
    
    # GET request - show rejection form
    return render_template('expenses/reject.html', expense=expense)


@expenses_bp.route('/pending')
@login_required
def pending_expenses():
    """List all pending expenses awaiting approval"""
    if current_user.role != 'super_admin':
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    # Exclude soft-deleted expenses
    pending = Expense.query.filter_by(
        status='pending', 
        is_deleted=False
    ).order_by(Expense.expense_date.desc()).all()
    
    return render_template('expenses/pending.html', expenses=pending)


@expenses_bp.route('/delete-document/<int:expense_id>/<filename>')
@login_required
def delete_document(expense_id, filename):
    """Delete a specific document from an expense"""
    if current_user.role not in ['admin', 'super_admin']:
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard.dashboard'))
    
    expense = Expense.query.get_or_404(expense_id)
    
    # Check permissions
    if current_user.role != 'super_admin' and expense.recorded_by_id != current_user.user_id:
        flash('Access denied', 'danger')
        return redirect(url_for('expenses.list_expenses'))
    
    if expense.document_files:
        files = expense.document_files.split(',')
        
        if filename in files:
            # Remove from database
            files.remove(filename)
            expense.document_files = ','.join(files) if files else None
            
            # Delete physical file
            try:
                filepath = os.path.join(UPLOAD_FOLDER, filename)
                if os.path.exists(filepath):
                    os.remove(filepath)
                flash('Document deleted successfully', 'success')
            except Exception as e:
                flash(f'Error deleting file: {str(e)}', 'warning')
            
            db.session.commit()
        else:
            flash('Document not found', 'warning')
    
    return redirect(url_for('expenses.edit_expense', id=expense_id))


@expenses_bp.route('/delete/<int:id>', methods=['POST'])
@login_required
def delete_expense(id):
    """SOFT DELETE expense - marks as deleted but keeps in database"""
    if current_user.role not in ['admin', 'super_admin']:
        flash('Access denied', 'danger')
        return redirect(url_for('expenses.list_expenses'))
    
    expense = Expense.query.get_or_404(id)
    
    # Check if already deleted
    if expense.is_deleted:
        flash('Expense already deleted', 'warning')
        return redirect(url_for('expenses.list_expenses'))
    
    # Check permissions - users can delete their own expenses, super admin can delete any
    if current_user.role != 'super_admin' and expense.recorded_by_id != current_user.user_id:
        flash('You can only delete your own expenses', 'danger')
        return redirect(url_for('expenses.list_expenses'))
    
    # Prevent deletion of approved expenses (optional - you can remove this if you want)
    if expense.status == 'approved' and current_user.role != 'super_admin':
        flash('Cannot delete approved expenses. Please contact super admin.', 'danger')
        return redirect(url_for('expenses.view_expense', id=id))
    
    # SOFT DELETE - just mark as deleted
    expense.is_deleted = True
    expense.deleted_by_id = current_user.user_id
    expense.deleted_at = datetime.utcnow()
    
    db.session.commit()
    
    flash('Expense deleted successfully', 'success')
    return redirect(url_for('expenses.list_expenses'))


# ==================== FINANCIAL OVERVIEW ====================

@expenses_bp.route('/overview')
@login_required
def financial_overview():
    """Show financial overview dashboard - ONLY approved expenses count"""
    if current_user.role not in ['admin', 'super_admin']:
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard'))
    
    # Get date range from query params or default to current month
    start_date_str = request.args.get('start_date')
    end_date_str = request.args.get('end_date')
    
    if start_date_str and end_date_str:
        start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
    else:
        # Default to current month
        today = date.today()
        start_date = date(today.year, today.month, 1)
        if today.month == 12:
            end_date = date(today.year, 12, 31)
        else:
            end_date = date(today.year, today.month + 1, 1)
    
    overview = get_financial_overview(db, start_date, end_date)
    
    return render_template('expenses/overview.html', 
                         overview=overview,
                         start_date=start_date,
                         end_date=end_date)


@expenses_bp.route('/reports/monthly/<int:year>')
@login_required
def monthly_report(year):
    """Monthly comparison report"""
    if current_user.role not in ['admin', 'super_admin']:
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard'))
    
    data = get_monthly_comparison(db, year)
    return render_template('expenses/monthly_report.html', 
                         data=data, 
                         year=year)


# ==================== API ENDPOINTS (Optional) ====================

@expenses_bp.route('/api/overview')
@login_required
def api_overview():
    """API endpoint for financial overview data"""
    if current_user.role not in ['admin', 'super_admin']:
        return jsonify({'error': 'Access denied'}), 403
    
    start_date_str = request.args.get('start_date')
    end_date_str = request.args.get('end_date')
    
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date() if start_date_str else None
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date() if end_date_str else None
    
    overview = get_financial_overview(db, start_date, end_date)
    
    # Convert Decimal to float for JSON serialization
    overview['total_payments_received'] = float(overview['total_payments_received'])
    overview['total_expenses'] = float(overview['total_expenses'])
    overview['remaining_balance'] = float(overview['remaining_balance'])
    
    for category in overview['expenses_by_category']:
        category['total_amount'] = float(category['total_amount'])
    
    return jsonify(overview)