from sqlalchemy import func
from datetime import datetime, date
from decimal import Decimal


def get_total_payments_received(db, start_date=None, end_date=None):
    """
    Calculate total payments received in a given period.
    Excludes hostel payments - only counts academic and other fees.
    If no dates provided, returns all-time total.
    """
    from ..models import Payment, Invoice
    
    # Query payments joined with invoices to get invoice_type
    query = db.session.query(
        func.coalesce(func.sum(Payment.amount), 0)
    ).join(
        Invoice, Payment.invoice_id == Invoice.id
    ).filter(
        Payment.status == 'completed',
        Invoice.invoice_type.in_(['academic', 'other'])  # Exclude 'hostel'
    )
    
    if start_date:
        query = query.filter(Payment.payment_date >= start_date)
    if end_date:
        query = query.filter(Payment.payment_date <= end_date)
    
    total = query.scalar()
    return Decimal(str(total)) if total else Decimal('0.00')


def get_hostel_payments(db, start_date=None, end_date=None):
    """
    Calculate total hostel payments received in a given period.
    This is tracked separately from academic/other fees.
    """
    from ..models import Payment, Invoice
    
    query = db.session.query(
        func.coalesce(func.sum(Payment.amount), 0)
    ).join(
        Invoice, Payment.invoice_id == Invoice.id
    ).filter(
        Payment.status == 'completed',
        Invoice.invoice_type == 'hostel'
    )
    
    if start_date:
        query = query.filter(Payment.payment_date >= start_date)
    if end_date:
        query = query.filter(Payment.payment_date <= end_date)
    
    total = query.scalar()
    return Decimal(str(total)) if total else Decimal('0.00')


def get_all_payments_breakdown(db, start_date=None, end_date=None):
    """
    Get detailed breakdown of all payments by invoice type.
    Returns dict with academic, hostel, other, and total payments.
    """
    from ..models import Payment, Invoice
    
    # Get payments by invoice type
    query = db.session.query(
        Invoice.invoice_type,
        func.coalesce(func.sum(Payment.amount), 0).label('total_amount')
    ).join(
        Invoice, Payment.invoice_id == Invoice.id
    ).filter(
        Payment.status == 'completed'
    )
    
    if start_date:
        query = query.filter(Payment.payment_date >= start_date)
    if end_date:
        query = query.filter(Payment.payment_date <= end_date)
    
    query = query.group_by(Invoice.invoice_type)
    
    results = query.all()
    
    # Initialize breakdown
    breakdown = {
        'academic': Decimal('0.00'),
        'hostel': Decimal('0.00'),
        'other': Decimal('0.00'),
        'total': Decimal('0.00')
    }
    
    # Populate from results
    for result in results:
        invoice_type = result.invoice_type
        amount = Decimal(str(result.total_amount)) if result.total_amount else Decimal('0.00')
        if invoice_type in breakdown:
            breakdown[invoice_type] = amount
            breakdown['total'] += amount
    
    return breakdown


def get_total_expenses(db, start_date=None, end_date=None, category_id=None, status='approved'):
    """
    Calculate total expenses in a given period.
    Optionally filter by category.
    
    CRITICAL: By default, only APPROVED and NON-DELETED expenses are counted.
    Set status='all' to include all expenses regardless of approval status.
    Set status='pending' to get only pending expenses.
    
    Args:
        db: Database session
        start_date: Start date filter (optional)
        end_date: End date filter (optional)
        category_id: Filter by expense category (optional)
        status: 'approved' (default), 'pending', 'rejected', or 'all'
    """
    from ..models import Expense
    
    query = db.session.query(
        func.coalesce(func.sum(Expense.amount), 0)
    ).filter(
        Expense.is_deleted == False  # CRITICAL: Exclude soft-deleted expenses
    )
    
    # CRITICAL: Filter by approval status (default: only approved)
    if status != 'all':
        query = query.filter(Expense.status == status)
    
    if start_date:
        query = query.filter(Expense.expense_date >= start_date)
    if end_date:
        query = query.filter(Expense.expense_date <= end_date)
    if category_id:
        query = query.filter(Expense.category_id == category_id)
    
    total = query.scalar()
    return Decimal(str(total)) if total else Decimal('0.00')


def get_pending_expenses_total(db, start_date=None, end_date=None):
    """
    Get total of PENDING expenses (awaiting approval).
    This is informational - pending expenses don't affect the balance.
    """
    return get_total_expenses(db, start_date, end_date, status='pending')


def get_expenses_by_category(db, start_date=None, end_date=None, status='approved'):
    """
    Get expenses breakdown by category.
    Returns list of dicts with category info and total amount.
    
    CRITICAL: By default, only APPROVED and NON-DELETED expenses are included.
    
    Args:
        db: Database session
        start_date: Start date filter (optional)
        end_date: End date filter (optional)
        status: 'approved' (default), 'pending', 'rejected', or 'all'
    """
    from ..models import Expense, ExpenseCategory
    
    query = db.session.query(
        ExpenseCategory.category_name,
        ExpenseCategory.id,
        func.coalesce(func.sum(Expense.amount), 0).label('total_amount'),
        func.count(Expense.id).label('expense_count')
    ).join(
        Expense, ExpenseCategory.id == Expense.category_id
    ).filter(
        Expense.is_deleted == False  # CRITICAL: Exclude soft-deleted expenses
    )
    
    # CRITICAL: Filter by approval status (default: only approved)
    if status != 'all':
        query = query.filter(Expense.status == status)
    
    if start_date:
        query = query.filter(Expense.expense_date >= start_date)
    if end_date:
        query = query.filter(Expense.expense_date <= end_date)
    
    query = query.group_by(ExpenseCategory.id, ExpenseCategory.category_name)
    query = query.order_by(func.sum(Expense.amount).desc())
    
    results = query.all()
    
    return [
        {
            'category_id': r.id,
            'category_name': r.category_name,
            'total_amount': Decimal(str(r.total_amount)) if r.total_amount else Decimal('0.00'),
            'expense_count': r.expense_count
        }
        for r in results
    ]


def get_financial_overview(db, start_date=None, end_date=None):
    """
    Get comprehensive financial overview including:
    - Total payments received (academic + other fees only, excluding hostel)
    - Detailed payment breakdown by invoice type
    - Total APPROVED expenses (pending expenses don't reduce balance)
    - Total PENDING expenses (for information only)
    - Remaining balance (payments - APPROVED expenses only)
    - Expenses by category
    
    CRITICAL: Only APPROVED and NON-DELETED expenses reduce the balance.
    Pending expenses are shown separately for information but don't affect balance.
    """
    # Set default date range if not provided (current month)
    if not start_date or not end_date:
        today = date.today()
        start_date = date(today.year, today.month, 1)
        if today.month == 12:
            end_date = date(today.year, 12, 31)
        else:
            from calendar import monthrange
            end_date = date(today.year, today.month, monthrange(today.year, today.month)[1])
    
    # Get academic and other payments (excluding hostel)
    total_payments = get_total_payments_received(db, start_date, end_date)
    
    # Get detailed breakdown of all payments
    payment_breakdown = get_all_payments_breakdown(db, start_date, end_date)
    
    # Get total APPROVED expenses (only these reduce balance)
    total_approved_expenses = get_total_expenses(db, start_date, end_date, status='approved')
    
    # Get total PENDING expenses (informational only)
    total_pending_expenses = get_total_expenses(db, start_date, end_date, status='pending')
    
    # Get total REJECTED expenses (informational only)
    total_rejected_expenses = get_total_expenses(db, start_date, end_date, status='rejected')
    
    # Calculate balance (only APPROVED expenses are deducted)
    remaining_balance = total_payments - total_approved_expenses
    
    # Get APPROVED expenses by category
    expenses_by_category = get_expenses_by_category(db, start_date, end_date, status='approved')
    
    # Get pending expenses count
    from ..models import Expense
    pending_count_query = db.session.query(func.count(Expense.id)).filter(
        Expense.status == 'pending',
        Expense.is_deleted == False
    )
    if start_date:
        pending_count_query = pending_count_query.filter(Expense.expense_date >= start_date)
    if end_date:
        pending_count_query = pending_count_query.filter(Expense.expense_date <= end_date)
    
    pending_expenses_count = pending_count_query.scalar() or 0
    
    return {
        'total_payments_received': total_payments,  # Academic + Other only
        'payment_breakdown': payment_breakdown,      # Detailed breakdown (academic, hostel, other)
        'hostel_payments': payment_breakdown['hostel'],  # Hostel payments (not included in balance)
        'total_expenses': total_approved_expenses,   # ONLY approved expenses
        'total_approved_expenses': total_approved_expenses,  # Explicit
        'total_pending_expenses': total_pending_expenses,    # For information
        'total_rejected_expenses': total_rejected_expenses,  # For information
        'pending_expenses_count': pending_expenses_count,    # Number of pending expenses
        'remaining_balance': remaining_balance,      # Payments - APPROVED expenses only
        'expenses_by_category': expenses_by_category,  # ONLY approved expenses
        'start_date': start_date,
        'end_date': end_date
    }


def get_monthly_comparison(db, year):
    """
    Get month-by-month comparison of income vs expenses for a given year.
    
    CRITICAL: Only APPROVED and NON-DELETED expenses are included in calculations.
    """
    from ..models import Payment, Expense
    
    months_data = []
    
    for month in range(1, 13):
        start_date = date(year, month, 1)
        if month == 12:
            end_date = date(year, 12, 31)
        else:
            from calendar import monthrange
            end_date = date(year, month, monthrange(year, month)[1])
        
        # Get payments for the month
        payments = get_total_payments_received(db, start_date, end_date)
        
        # Get APPROVED expenses only
        approved_expenses = get_total_expenses(db, start_date, end_date, status='approved')
        
        # Get pending expenses for information
        pending_expenses = get_total_expenses(db, start_date, end_date, status='pending')
        
        months_data.append({
            'month': month,
            'month_name': start_date.strftime('%B'),
            'payments': payments,
            'expenses': approved_expenses,  # Only approved
            'pending_expenses': pending_expenses,  # For information
            'net': payments - approved_expenses  # Balance based on approved expenses only
        })
    
    return {
        'year': year,
        'monthly_data': months_data,
        'total_year': sum(m['expenses'] for m in months_data)
    }


def get_expense_summary_stats(db, start_date=None, end_date=None):
    """
    Get summary statistics for expenses broken down by status.
    Returns counts and totals for approved, pending, and rejected expenses.
    Excludes soft-deleted expenses.
    """
    from ..models import Expense
    
    stats = {
        'approved': {'count': 0, 'total': Decimal('0.00')},
        'pending': {'count': 0, 'total': Decimal('0.00')},
        'rejected': {'count': 0, 'total': Decimal('0.00')},
        'all': {'count': 0, 'total': Decimal('0.00')}
    }
    
    for status in ['approved', 'pending', 'rejected']:
        # Get count
        count_query = db.session.query(func.count(Expense.id)).filter(
            Expense.status == status,
            Expense.is_deleted == False
        )
        if start_date:
            count_query = count_query.filter(Expense.expense_date >= start_date)
        if end_date:
            count_query = count_query.filter(Expense.expense_date <= end_date)
        
        count = count_query.scalar() or 0
        
        # Get total
        total = get_total_expenses(db, start_date, end_date, status=status)
        
        stats[status]['count'] = count
        stats[status]['total'] = total
        
        # Add to overall total
        stats['all']['count'] += count
        stats['all']['total'] += total
    
    return stats


def validate_expense_approval(expense, user):
    """
    Validate if a user can approve an expense.
    
    UPDATED: Only Super Admin can approve expenses.
    
    Args:
        expense: Expense object to be approved
        user: User object attempting to approve
    
    Returns:
        Tuple of (is_valid: bool, error_message: str or None)
    """
    # Cannot approve deleted expenses
    if expense.is_deleted:
        return False, "Cannot approve deleted expense"
    
    # Only super_admin can approve
    if user.role != 'super_admin':
        return False, "Only Super Admin can approve expenses"
    
    # Cannot approve already approved expenses
    if expense.status == 'approved':
        return False, "Expense is already approved"
    
    # Cannot approve rejected expenses directly (should be edited first)
    if expense.status == 'rejected':
        return False, "Cannot approve rejected expenses. Please edit and resubmit as pending."
    
    # Must be pending to approve
    if expense.status != 'pending':
        return False, f"Cannot approve expense with status: {expense.status}"
    
    return True, None


def get_financial_summary_for_dashboard(db):
    """
    Get a quick financial summary for dashboard display.
    Includes current month data and all-time totals.
    """
    # Current month
    today = date.today()
    month_start = date(today.year, today.month, 1)
    if today.month == 12:
        month_end = date(today.year, 12, 31)
    else:
        from calendar import monthrange
        month_end = date(today.year, today.month, monthrange(today.year, today.month)[1])
    
    # Get current month overview
    current_month = get_financial_overview(db, month_start, month_end)
    
    # Get all-time overview
    all_time = get_financial_overview(db)
    
    # Get expense stats
    expense_stats = get_expense_summary_stats(db)
    
    return {
        'current_month': current_month,
        'all_time': all_time,
        'expense_stats': expense_stats,
        'month_name': today.strftime('%B %Y')
    }