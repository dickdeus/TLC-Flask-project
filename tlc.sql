CREATE DATABASE IF NOT EXISTS `TLC_db` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `TLC_db`;  

CREATE TABLE users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(80) UNIQUE NOT NULL,
    email VARCHAR(120) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('super_admin', 'admin', 'lecturer', 'student') NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    date_created TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE students (
    student_id INTEGER NOT NULL AUTO_INCREMENT,
    user_id INTEGER,
    reg_number VARCHAR(50),
    full_name VARCHAR(120),
    program_id INTEGER,
    year_of_study INTEGER,
    hostel_id INTEGER,
    balance NUMERIC(10, 2),
    PRIMARY KEY (student_id),
    FOREIGN KEY(hostel_id) REFERENCES hostels (hostel_id),
    FOREIGN KEY(program_id) REFERENCES programs (program_id),
    FOREIGN KEY(user_id) REFERENCES users (user_id),
    UNIQUE (reg_number)
)

CREATE TABLE lecturers (
    lecturer_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT UNIQUE,
    full_name VARCHAR(120),
    department VARCHAR(100),
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE TABLE admins (
    admin_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT UNIQUE,
    full_name VARCHAR(120),
    office VARCHAR(100),
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);
CREATE TABLE programs (
    program_id INT AUTO_INCREMENT PRIMARY KEY,
    program_name VARCHAR(120) NOT NULL,
    department VARCHAR(100),
    duration_years INT,
    duration_months INT,
    description TEXT
);

CREATE TABLE subjects (
    subject_id INT AUTO_INCREMENT PRIMARY KEY,
    subject_name VARCHAR(120) NOT NULL,
    code VARCHAR(50) UNIQUE,
    is_common BOOLEAN DEFAULT FALSE,
    description TEXT
);

CREATE TABLE program_subjects (
    id INT AUTO_INCREMENT PRIMARY KEY,
    program_id INT,
    subject_id INT,
    semester INT,
    year INT,
    FOREIGN KEY (program_id) REFERENCES programs(program_id),
    FOREIGN KEY (subject_id) REFERENCES subjects(subject_id)
);
CREATE TABLE enrollments (
    enrollment_id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT,
    subject_id INT,
    enrollment_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status ENUM('enrolled', 'completed', 'dropped') DEFAULT 'enrolled',
    FOREIGN KEY (student_id) REFERENCES students(student_id),
    FOREIGN KEY (subject_id) REFERENCES subjects(subject_id)
);

CREATE TABLE lecturer_subjects (
    id INT AUTO_INCREMENT PRIMARY KEY,
    lecturer_id INT,
    subject_id INT,
    program_id INT,
    FOREIGN KEY (lecturer_id) REFERENCES lecturers(lecturer_id),
    FOREIGN KEY (subject_id) REFERENCES subjects(subject_id),
    FOREIGN KEY (program_id) REFERENCES programs(program_id)
);

CREATE TABLE results (
    result_id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT,
    subject_id INT,
    lecturer_id INT,
    score DECIMAL(5,2),
    grade VARCHAR(5),
    exam_date DATE,
    FOREIGN KEY (student_id) REFERENCES students(student_id),
    FOREIGN KEY (subject_id) REFERENCES subjects(subject_id),
    FOREIGN KEY (lecturer_id) REFERENCES lecturers(lecturer_id)
);

CREATE TABLE hostels (
    hostel_id INT AUTO_INCREMENT PRIMARY KEY,
    hostel_name VARCHAR(120),
    capacity INT,
    available_rooms INT
);

CREATE TABLE rooms (
    room_id INT AUTO_INCREMENT PRIMARY KEY,
    hostel_id INT,
    room_number VARCHAR(50),
    capacity INT,
    occupants INT DEFAULT 0,
    FOREIGN KEY (hostel_id) REFERENCES hostels(hostel_id)
);

CREATE TABLE student_rooms (
    id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT,
    room_id INT,
    check_in_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    check_out_date TIMESTAMP NULL,
    FOREIGN KEY (student_id) REFERENCES students(student_id),
    FOREIGN KEY (room_id) REFERENCES rooms(room_id)
);

CREATE TABLE payments (
    payment_id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT,
    amount DECIMAL(10,2),
    payment_date DATE,
    description VARCHAR(200),
    FOREIGN KEY (student_id) REFERENCES students(student_id)
);

CREATE TABLE invoices (
    id INT AUTO_INCREMENT PRIMARY KEY,       -- Unique invoice ID
    student_id INT NOT NULL,                 -- Mwanafunzi anayelipia
    invoice_type ENUM('accademic','hostel','other') NOT NULL,  -- Aina ya malipo
    total_amount DECIMAL(10,2) NOT NULL,    -- Kiasi cha kulipa
    paid_amount DECIMAL(10,2) DEFAULT 0.00, -- Kiasi kilicholipwa
    balance DECIMAL(10,2) NOT NULL,         -- Kiasi kilichobaki (total - paid)
    issue_date DATE DEFAULT CURRENT_DATE,   -- Tarehe invoice ilitolewa
    due_date DATE,                           -- Tarehe ya mwisho ya kulipa
    status ENUM('paid','partial','unpaid') DEFAULT 'unpaid',  -- Hali ya malipo
    FOREIGN KEY (student_id) REFERENCES users(id)
);

CREATE TABLE lecturer_programs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    lecturer_id INT NOT NULL,
    program_id INT NOT NULL,
    is_primary BOOLEAN DEFAULT FALSE,
    assigned_date DATETIME DEFAULT CURRENT_TIMESTAMP,
    assigned_by_id INT,
    FOREIGN KEY (lecturer_id) REFERENCES lecturers(lecturer_id) ON DELETE CASCADE,
    FOREIGN KEY (program_id) REFERENCES programs(id) ON DELETE CASCADE,
    FOREIGN KEY (assigned_by_id) REFERENCES users(user_id) ON DELETE SET NULL,
    UNIQUE KEY unique_lecturer_program (lecturer_id, program_id)
);