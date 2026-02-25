from .extensions import db
from flask_login import UserMixin
from datetime import datetime
from sqlalchemy import Numeric


class User(UserMixin, db.Model):
    __tablename__ = 'users'
    user_id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(120), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.Enum('super_admin', 'admin', 'lecturer', 'student'), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    date_created = db.Column(db.DateTime, default=datetime.utcnow)

    def get_id(self):
        return str(self.user_id)


class Program(db.Model):
    __tablename__ = 'programs'

    id = db.Column(db.Integer, primary_key=True)
    program_name = db.Column(db.String(200), nullable=False, unique=True)
    department = db.Column(db.String(200))
    duration_type = db.Column(db.String(50))
    duration_years = db.Column(db.Integer)
    duration_months = db.Column(db.Integer, default=0)
    description = db.Column(db.Text)
    amount = db.Column(db.Float, default=0.0)

    # Relationships
    students = db.relationship('Student', back_populates='program', lazy=True)
    subjects = db.relationship('Subject', backref='program', lazy=True)
    program_subjects = db.relationship(
        'ProgramSubject',
        backref='program_ref',  # Changed from 'program' to 'program_ref'
        lazy=True,
        cascade='all, delete-orphan'
    )


class Student(db.Model):
    __tablename__ = 'students'

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.String(50), unique=True, nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    phone = db.Column(db.String(20))
    gender = db.Column(db.String(10))
    dob = db.Column(db.Date)
    address = db.Column(db.String(255))

    # New fields
    place_of_birth = db.Column(db.String(100))
    nationality = db.Column(db.String(50))
    level_of_education = db.Column(db.String(50))

    # Parent/Guardian Information
    parent_name = db.Column(db.String(120))
    parent_phone = db.Column(db.String(20))
    parent_relationship = db.Column(db.String(50))

    program_id = db.Column(db.Integer, db.ForeignKey('programs.id'))
    program = db.relationship('Program', back_populates='students')

    year_of_study = db.Column(db.Integer)
    admission_date = db.Column(db.Date)
    status = db.Column(db.String(50))
    user_id = db.Column(db.Integer, db.ForeignKey('users.user_id'))
    balance = db.Column(db.Float, default=0.0)
    accommodation_status = db.Column(db.Integer, db.ForeignKey('accommodation_status.id'))
    # ADD THESE:
    is_enrolled = db.Column(db.Boolean, default=True, nullable=False)
    enrollment_date = db.Column(db.DateTime, default=datetime.utcnow)
    unenrollment_date = db.Column(db.DateTime, nullable=True)
    
    # Relationships
    accommodation = db.relationship('AccommodationStatus', backref='students')
    user = db.relationship('User', backref='student_profile', uselist=False)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if not self.student_id:
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            self.student_id = f"STD{timestamp}"

class StudentStatusHistory(db.Model):
    """Track all student status changes (withdrawals, breaks, reactivations)"""
    __tablename__ = 'student_status_history'
    
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.String(50), db.ForeignKey('students.student_id'), nullable=False)
    
    # Status change info
    previous_status = db.Column(db.String(50))  # e.g., 'active', 'on_break', 'withdrawn'
    new_status = db.Column(db.String(50), nullable=False)
    
    # Reason for status change
    reason_category = db.Column(db.String(50))  # 'dropped_out', 'medical_leave', 'financial', 'transfer', 'completed', 'other'
    reason_details = db.Column(db.Text)  # Detailed explanation
    
    # Dates
    effective_date = db.Column(db.Date, nullable=False, default=datetime.utcnow)
    expected_return_date = db.Column(db.Date)  # For breaks/temporary leave
    
    # Financial impact
    hostel_checked_out = db.Column(db.Boolean, default=False)
    final_balance_at_withdrawal = db.Column(db.Numeric(10, 2))
    
    # Admin tracking
    changed_by_admin_id = db.Column(db.Integer, db.ForeignKey('users.user_id'))
    notes = db.Column(db.Text)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    student = db.relationship('Student', backref='status_history')
    changed_by = db.relationship('User', foreign_keys=[changed_by_admin_id])
    
    def __repr__(self):
        return f'<StatusHistory {self.student_id}: {self.previous_status} → {self.new_status}>'
        
class Lecturer(db.Model):
    __tablename__ = 'lecturers'

    lecturer_id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.user_id'))
    full_name = db.Column(db.String(120))
    phone = db.Column(db.String(20))
    qualification = db.Column(db.String(200))
    department_id = db.Column(db.Integer, db.ForeignKey('departments.department_id'))
    office = db.Column(db.String(100))

    # Primary program
    program_id = db.Column(db.Integer, db.ForeignKey('programs.id'))

    user = db.relationship('User', backref='lecturer_profile')
    program = db.relationship('Program', backref='primary_lecturers')
    department = db.relationship('Department', backref='lecturers')

    # ----------------------------
    # PROGRAM HELPERS
    # ----------------------------

    @property
    def programs(self):
        """Get all programs this lecturer teaches"""
        assignments = LecturerProgram.query.filter_by(
            lecturer_id=self.lecturer_id
        ).all()
        return [Program.query.get(a.program_id) for a in assignments]

    @property
    def primary_program(self):
        """Get the lecturer's primary program"""
        assignment = LecturerProgram.query.filter_by(
            lecturer_id=self.lecturer_id,
            is_primary=True
        ).first()
        return Program.query.get(assignment.program_id) if assignment else None

    @property
    def all_subject_ids(self):
        """Get all subject IDs across all programs"""
        assignments = LecturerProgram.query.filter_by(
            lecturer_id=self.lecturer_id
        ).all()

        program_ids = [a.program_id for a in assignments]

        if not program_ids:
            return []

        program_subjects = ProgramSubject.query.filter(
            ProgramSubject.program_id.in_(program_ids)
        ).all()

        return [ps.subject_id for ps in program_subjects]

    # ----------------------------
    # PROGRAM MANAGEMENT
    # ----------------------------

    def add_program(self, program_id, assigned_by_id=None):
        """Add a program to this lecturer's teaching assignments"""

        existing = LecturerProgram.query.filter_by(
            lecturer_id=self.lecturer_id,
            program_id=program_id
        ).first()

        if existing:
            return False, "Already assigned to this program"

        assignment = LecturerProgram(
            lecturer_id=self.lecturer_id,
            program_id=program_id,
            is_primary=False,
            assigned_by_id=assigned_by_id
        )

        db.session.add(assignment)
        db.session.commit()
        return True, "Program added successfully"

    def remove_program(self, program_id):
        """Remove a program from this lecturer's teaching assignments"""

        assignment = LecturerProgram.query.filter_by(
            lecturer_id=self.lecturer_id,
            program_id=program_id
        ).first()

        if not assignment:
            return False, "Not assigned to this program"

        if assignment.is_primary:
            return False, "Cannot remove primary program"

        db.session.delete(assignment)
        db.session.commit()
        return True, "Program removed successfully"

class LecturerProgram(db.Model):
    """Junction table for many-to-many relationship between lecturers and programs"""
    __tablename__ = 'lecturer_programs'
    
    id = db.Column(db.Integer, primary_key=True)
    lecturer_id = db.Column(db.Integer, db.ForeignKey('lecturers.lecturer_id'), nullable=False)
    program_id = db.Column(db.Integer, db.ForeignKey('programs.id'), nullable=False)
    is_primary = db.Column(db.Boolean, default=False)
    assigned_date = db.Column(db.DateTime, default=datetime.utcnow)
    assigned_by_id = db.Column(db.Integer, db.ForeignKey('users.user_id'))
    
    # Relationships
    lecturer = db.relationship('Lecturer', backref='program_assignments')
    program = db.relationship('Program', backref='lecturer_assignments')
    assigned_by = db.relationship('User', foreign_keys=[assigned_by_id])
    
    __table_args__ = (
        db.UniqueConstraint('lecturer_id', 'program_id', name='unique_lecturer_program'),
    )

class Admin(db.Model):
    __tablename__ = 'admins'
    admin_id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.user_id'))
    full_name = db.Column(db.String(120))
    office = db.Column(db.String(100))
    user = db.relationship('User', backref='admin_profile')


class Subject(db.Model):
    __tablename__ = 'subjects'
    id = db.Column(db.Integer, primary_key=True)
    subject_id = db.Column(db.String(50), unique=True, nullable=True)  # Make nullable
    subject_name = db.Column(db.String(120), nullable=False)
    subject_code = db.Column(db.String(50), unique=True)
    credits = db.Column(db.Integer)
    is_common = db.Column(db.Boolean, default=False)
    description = db.Column(db.Text)
    program_id = db.Column(db.Integer, db.ForeignKey('programs.id'), nullable=True)
    
    # Note: 'program' relationship comes from backref in Program model


class ProgramSubject(db.Model):
    __tablename__ = 'program_subjects'
    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey('programs.id'))
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'))
    year = db.Column(db.Integer)  # Changed from String to Integer
    semester = db.Column(db.Integer)  # Changed from String to Integer
    is_core = db.Column(db.Boolean, default=False)

    # Use the relationship directly instead of backref
    program = db.relationship('Program', overlaps='program_subjects,program_ref')
    subject = db.relationship('Subject', backref='program_subject_links')


class Enrollment(db.Model):
    __tablename__ = 'enrollments'
    enrollment_id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'))
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'))
    enrollment_date = db.Column(db.Date, default=datetime.utcnow)
    status = db.Column(db.Enum('enrolled', 'completed', 'dropped'), default='enrolled')

    student = db.relationship('Student', backref='enrollments', lazy=True)
    subject = db.relationship('Subject', backref='enrollments', lazy=True)


class LecturerSubject(db.Model):
    """Association between Lecturer and Subject"""
    __tablename__ = 'lecturer_subjects'
    
    id = db.Column(db.Integer, primary_key=True)
    lecturer_id = db.Column(db.Integer, db.ForeignKey('lecturers.lecturer_id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)  # or 'subjects.subject_id'
    
    # ✅ ADD THESE RELATIONSHIPS IF MISSING
    lecturer = db.relationship('Lecturer', backref='lecturer_subjects')
    subject = db.relationship('Subject', backref='lecturer_subjects')
    
    def __repr__(self):
        return f'<LecturerSubject Lecturer:{self.lecturer_id} Subject:{self.subject_id}>'

class Result(db.Model):
    __tablename__ = 'results'
    result_id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'))  # Changed to Integer
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)
    lecturer_id = db.Column(db.Integer, db.ForeignKey('lecturers.lecturer_id'), nullable=False)
    score = db.Column(db.Numeric(5, 2))
    grade = db.Column(db.String(5))
    exam_date = db.Column(db.Date)
    comments = db.Column(db.Text, nullable=True)

    student = db.relationship('Student', backref='results', lazy=True)
    subject = db.relationship('Subject', backref='results', lazy=True)
    lecturer = db.relationship('Lecturer', backref='results', lazy=True)


# Hostel Model
class Hostel(db.Model):
    __tablename__ = 'hostels'
    hostel_id = db.Column(db.Integer, primary_key=True)
    hostel_name = db.Column(db.String(120), unique=True, nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    available_rooms = db.Column(db.Integer, default=0)
    location = db.Column(db.String(200))
    description = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    monthly_fee = db.Column(db.Numeric(10,2), nullable=False, default=0.00)
    
    # Relationships
    rooms = db.relationship('Room', backref='hostel', lazy=True, cascade='all, delete-orphan')


class Room(db.Model):
    __tablename__ = 'rooms'
    room_id = db.Column(db.Integer, primary_key=True)
    hostel_id = db.Column(db.Integer, db.ForeignKey('hostels.hostel_id'), nullable=False)
    room_number = db.Column(db.String(50), nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    occupants = db.Column(db.Integer, default=0)
    room_type = db.Column(db.String(50))
    floor = db.Column(db.String(50))
    
    # Relationships
    student_rooms = db.relationship('StudentRoom', backref='room', lazy=True)


class StudentRoom(db.Model):
    __tablename__ = 'student_rooms'
    id = db.Column(db.Integer, primary_key=True)

    student_id = db.Column(db.String(50), db.ForeignKey('students.student_id'))  # MUST be VARCHAR
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.room_id'), nullable=False)

    check_in_date = db.Column(db.DateTime, default=datetime.utcnow)
    check_out_date = db.Column(db.DateTime, nullable=True)

    student = db.relationship('Student', backref='student_rooms', lazy=True)

    # ✅ ADD THIS
    @property
    def days_stayed(self):
        if not self.check_in_date:
            return 0
        end_date = self.check_out_date or datetime.utcnow()
        return (end_date - self.check_in_date).days


class Invoice(db.Model):
    __tablename__ = 'invoices'
    
    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(50), unique=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    invoice_type = db.Column(db.String(20))  # 'academic', 'hostel', 'other'
    description = db.Column(db.Text)
    total_amount = db.Column(db.Numeric(10, 2), default=0.00)
    paid_amount = db.Column(db.Numeric(10, 2), default=0.00)
    balance = db.Column(db.Numeric(10, 2), default=0.00)
    issue_date = db.Column(db.Date, default=datetime.utcnow)
    due_date = db.Column(db.Date)
    academic_year = db.Column(db.String(20))
    semester = db.Column(db.String(10))
    status = db.Column(db.String(20), default='unpaid')  # 'unpaid', 'partial', 'paid'
    
    # NEW: Hostel date fields
    hostel_from_date = db.Column(db.Date, nullable=True)
    hostel_to_date = db.Column(db.Date, nullable=True)
    
    # Track who recorded this invoice
    recorded_by_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=True)
    recorded_by_name = db.Column(db.String(100), nullable=True)  # Store name for easy display
    recorded_by_role = db.Column(db.String(50), nullable=True)   # Store role for reference
    
    # NEW: Track if this invoice supersedes an older one
    supersedes_invoice_id = db.Column(db.Integer, db.ForeignKey('invoices.id'), nullable=True)
    is_superseded = db.Column(db.Boolean, default=False)  # Mark old invoices as superseded
    
    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    student = db.relationship('Student', backref='invoices')
    recorded_by = db.relationship('User', foreign_keys=[recorded_by_id], backref='invoices_created')
    
    # Self-referential relationship for superseded invoices
    supersedes = db.relationship('Invoice', 
                                 remote_side=[id],
                                 foreign_keys=[supersedes_invoice_id],
                                 backref='superseded_by')
    
    def __init__(self, **kwargs):
        super(Invoice, self).__init__(**kwargs)
        if not self.invoice_number:
            self.invoice_number = self.generate_invoice_number()
    
    def generate_invoice_number(self):
        """Generate unique invoice number"""
        import random
        import string
        prefix = "INV"
        timestamp = datetime.now().strftime('%Y%m%d')
        random_suffix = ''.join(random.choices(string.digits, k=4))
        return f"{prefix}{timestamp}{random_suffix}"
    
    def __repr__(self):
        return f'<Invoice {self.invoice_number}>'

class FeeItem(db.Model):
    __tablename__ = 'fee_items'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(255))  # <--- ADD THIS LINE
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    
class Payment(db.Model):
    __tablename__ = 'payments'
    payment_id = db.Column(db.Integer, primary_key=True)
    payment_number = db.Column(db.String(50), unique=True, nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'))
    invoice_id = db.Column(db.Integer, db.ForeignKey('invoices.id'))
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    payment_date = db.Column(db.DateTime, default=datetime.utcnow)
    payment_method = db.Column(db.String(50))
    reference_number = db.Column(db.String(100))
    description = db.Column(db.String(255))
    from_date_to_date = db.Column(db.String(100))
    status = db.Column(db.Enum('pending', 'completed', 'failed'), default='completed')
    recorded_by_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=True)
    
    # Relationships
    student = db.relationship('Student', backref='payments', lazy=True)
    invoice = db.relationship('Invoice', backref='payments', lazy=True)
    recorded_by = db.relationship('User', foreign_keys=[recorded_by_id], lazy=True)  # ADD THIS LINE
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if not self.payment_number:
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            self.payment_number = f"PAY{timestamp}"
            
class RelationshipType(db.Model):
    __tablename__ = 'relationship_types'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)


class PaymentAccount(db.Model):
    __tablename__ = 'payment_accounts'
    id = db.Column(db.Integer, primary_key=True)
    account_name = db.Column(db.String(150), nullable=False)
    account_number = db.Column(db.String(100), nullable=False)
    provider = db.Column(db.String(100), nullable=False)


class AccommodationStatus(db.Model):
    __tablename__ = 'accommodation_status'
    id = db.Column(db.Integer, primary_key=True)
    status_name = db.Column(db.String(100), unique=True, nullable=False)


class StudentStatus(db.Model):
    __tablename__ = 'student_status'
    id = db.Column(db.Integer, primary_key=True)
    status_name = db.Column(db.String(100), unique=True, nullable=False)


class SettingAmount(db.Model):
    __tablename__ = 'setting_amounts'
    
    id = db.Column(db.Integer, primary_key=True)
    amount = db.Column(Numeric(10, 2), nullable=False)
    description = db.Column(db.String(255), nullable=False)  # NEW
    
    def __repr__(self):
        return f"<SettingAmount amount={self.amount} desc={self.description}>"

class Timetable(db.Model):
    __tablename__ = 'timetable'
    
    timetable_id = db.Column(db.Integer, primary_key=True)
    lecturer_id = db.Column(db.Integer, db.ForeignKey('lecturers.lecturer_id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)  # FIXED
    day_of_week = db.Column(db.String(20), nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    room = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    lecturer = db.relationship('Lecturer', backref='timetable_entries')
    subject = db.relationship('Subject', backref='timetable_entries')

class ExpenseCategory(db.Model):
    """Categories for expenses (managed in settings)"""
    __tablename__ = 'expense_categories'
    
    id = db.Column(db.Integer, primary_key=True)
    category_name = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # FIX: use back_populates (NO backref)
    expenses = db.relationship(
        'Expense',
        back_populates='category',
        lazy=True
    )
    
    def __repr__(self):
        return f'<ExpenseCategory {self.category_name}>'

class Expense(db.Model):
    __tablename__ = 'expenses'
    
    id = db.Column(db.Integer, primary_key=True)
    expense_number = db.Column(db.String(50), unique=True)
    category_id = db.Column(db.Integer, db.ForeignKey('expense_categories.id'), nullable=False)

    description = db.Column(db.Text, nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    expense_date = db.Column(db.Date, nullable=False)
    payment_method = db.Column(db.String(50))
    reference_number = db.Column(db.String(100))
    paid_to = db.Column(db.String(200))
    notes = db.Column(db.Text)
    document_files = db.Column(db.Text)
    status = db.Column(db.String(20), default='pending')

    # Approval tracking
    approved_by_id = db.Column(db.Integer, db.ForeignKey('users.user_id'))
    approval_date = db.Column(db.DateTime)

    recorded_by_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=False)

    # Rejection tracking
    rejection_reason = db.Column(db.Text)
    rejected_by_id = db.Column(db.Integer, db.ForeignKey('users.user_id'))
    rejection_date = db.Column(db.DateTime)

    # Soft delete
    is_deleted = db.Column(db.Boolean, default=False)
    deleted_by_id = db.Column(db.Integer, db.ForeignKey('users.user_id'))
    deleted_at = db.Column(db.DateTime)

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # FIX: explicit relationships with back_populates
    category = db.relationship(
        'ExpenseCategory',
        back_populates='expenses',
        foreign_keys=[category_id]
    )

    approved_by = db.relationship('User', foreign_keys=[approved_by_id])
    recorded_by = db.relationship('User', foreign_keys=[recorded_by_id])
    rejected_by = db.relationship('User', foreign_keys=[rejected_by_id])
    deleted_by = db.relationship('User', foreign_keys=[deleted_by_id])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if not self.expense_number:
            self.expense_number = self.generate_expense_number()

    def generate_expense_number(self):
        import random, string
        prefix = "EXP"
        timestamp = datetime.now().strftime('%Y%m%d')
        random_suffix = ''.join(random.choices(string.digits, k=4))
        return f"{prefix}{timestamp}{random_suffix}"

class FinancialSummary(db.Model):
    """Monthly/yearly financial summaries (optional - for reporting)"""
    __tablename__ = 'financial_summaries'
    
    id = db.Column(db.Integer, primary_key=True)
    period_type = db.Column(db.Enum('monthly', 'yearly', 'custom'), nullable=False)
    period_label = db.Column(db.String(50), nullable=False)  # e.g., "January 2025", "2025"
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    
    # Financial metrics
    total_payments_received = db.Column(Numeric(12, 2), default=0.00)
    total_expenses = db.Column(Numeric(12, 2), default=0.00)
    net_balance = db.Column(Numeric(12, 2), default=0.00)
    
    # Metadata
    generated_at = db.Column(db.DateTime, default=datetime.utcnow)
    generated_by_id = db.Column(db.Integer, db.ForeignKey('users.user_id'))
    
    generated_by = db.relationship('User', backref='financial_summaries')
    
    def __repr__(self):
        return f'<FinancialSummary {self.period_label}: Balance {self.net_balance}>'

class Department(db.Model):
    __tablename__ = 'departments'

    department_id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<Department {self.name}>"

# 1. EDUCATION LEVEL MODEL
class EducationLevel(db.Model):
    """Education levels (e.g., Certificate, Diploma, Degree, Masters)"""
    __tablename__ = 'education_levels'
    
    id = db.Column(db.Integer, primary_key=True)
    level_name = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<EducationLevel {self.level_name}>'


# 2. YEAR OF STUDY MODEL
class YearOfStudy(db.Model):
    """Years of study (e.g., Year 1, Year 2, Year 3, Year 4)"""
    __tablename__ = 'years_of_study'
    
    id = db.Column(db.Integer, primary_key=True)
    year_name = db.Column(db.String(50), unique=True, nullable=False)  # e.g., "Year 1", "Year 2"
    year_number = db.Column(db.Integer, nullable=False)  # e.g., 1, 2, 3, 4
    description = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<YearOfStudy {self.year_name}>'


# 3. PAYMENT METHOD MODEL
class PaymentMethod(db.Model):
    """Payment methods (e.g., Cash, Bank Transfer, Mobile Money, Cheque)"""
    __tablename__ = 'payment_methods'
    
    id = db.Column(db.Integer, primary_key=True)
    method_name = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<PaymentMethod {self.method_name}>'


# 4. SEMESTER MODEL
class Semester(db.Model):
    """Semesters (e.g., Semester 1, Semester 2)"""
    __tablename__ = 'semesters'
    
    id = db.Column(db.Integer, primary_key=True)
    semester_name = db.Column(db.String(50), unique=True, nullable=False)  # e.g., "Semester 1"
    semester_number = db.Column(db.Integer, nullable=False)  # e.g., 1, 2
    description = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<Semester {self.semester_name}>'
