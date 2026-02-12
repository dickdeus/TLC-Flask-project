from app import create_app
from flask_login import current_user

app = create_app()

# Context processor to inject student into all templates
@app.context_processor
def inject_student():
    from app.models import Student
    student = None
    if current_user.is_authenticated and hasattr(current_user, 'role') and current_user.role == 'student':
        student = Student.query.filter_by(user_id=current_user.user_id).first()
    return dict(student=student)

if __name__ == '__main__':
    app.run(debug=True)