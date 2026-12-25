import os
import re
import secrets
from datetime import datetime
from functools import wraps
from flask import Flask, abort, render_template, request, url_for, redirect, flash, session
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError
from bson.objectid import ObjectId
import resume
import utils
import sys

# --- Application Setup ---
app = Flask(__name__)
# Without SECRET_KEY set, a random key is used, so a restart logs everyone out.
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024  # 5 MB, for resumes
CSRFProtect(app)

# --- Database Connection Management ---
MONGO_URI = "mongodb://localhost:27017/"
client = MongoClient(MONGO_URI)
db = client['internship_matching_db']

students_col = db['students']
employers_col = db['employers']
internships_col = db['internships']
applications_col = db['applications']

# --- Access Control Decorators ---
def student_login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if 'student_id' not in session:
            flash("You need to be logged in to access this page.", "warning")
            return redirect(url_for('student_login'))
        return view(**kwargs)
    return wrapped_view

def employer_login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if 'employer_id' not in session:
            flash("You need to be logged in to access this page.", "warning")
            return redirect(url_for('employer_login'))
        return view(**kwargs)
    return wrapped_view

# --- General Routes ---
@app.route('/')
def index():
    if 'student_id' in session:
        return redirect(url_for('student_matches'))
    if 'employer_id' in session:
        return redirect(url_for('employer_profile'))
    return render_template('home.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'success')
    return redirect(url_for('index'))

@app.errorhandler(413)
def upload_too_big(error):
    flash('That file is too big. The limit is 5 MB.', 'danger')
    return redirect(url_for('student_profile'))

def create_account(collection, **details):
    """Checks the signup form and adds the account. Returns an error message, or None if it worked."""
    email = request.form['email'].strip().lower()
    password = request.form['password']

    if not all([*details.values(), email, password]):
        return 'All fields are required.'
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        return 'Enter a valid email address.'
    if len(password) < 8:
        return 'Password must be at least 8 characters.'
    if password != request.form['confirm_password']:
        return 'Passwords do not match.'

    # The database itself refuses duplicates, even if two people sign up at the same moment
    collection.create_index('email', unique=True)
    try:
        collection.insert_one({**details, 'email': email, 'password': generate_password_hash(password)})
    except DuplicateKeyError:
        return f'Email {email} is already registered.'

# --- Student Routes ---
@app.route('/student/signup', methods=('GET', 'POST'))
def student_signup():
    if request.method == 'POST':
        error = create_account(students_col, name=request.form['name'].strip())
        if error is None:
            flash('Signup successful! Please log in.', 'success')
            return redirect(url_for('student_login'))
        flash(error, 'danger')
    return render_template('student_signup.html')

@app.route('/student/login', methods=('GET', 'POST'))
def student_login():
    if request.method == 'POST':
        # FIX: Clean the email input
        email = request.form['email'].strip().lower()
        password = request.form['password']
        
        student = students_col.find_one({'email': email})

        if student is None or not check_password_hash(student.get('password', ''), password):
            flash('Incorrect email or password.', 'danger')
        else:
            session.clear()
            session['student_id'] = str(student['_id'])
            return redirect(url_for('student_profile'))

    return render_template('student_login.html')

@app.route('/student/profile', methods=('GET', 'POST'))
@student_login_required
def student_profile():
    student_id = ObjectId(session['student_id'])

    if request.method == 'POST':
        fields = ('phone', 'location', 'skills', 'interests', 'aspirations', 'academic_background')
        profile = {field: request.form.get(field, '').strip() for field in fields}

        if not re.fullmatch(r'[0-9]{10}', profile['phone']):
            flash('Phone number must be 10 digits.', 'danger')
        elif not profile['location'] or not utils.split_skills(profile['skills']):
            flash('Location and skills are required.', 'danger')
        else:
            students_col.update_one({'_id': student_id}, {'$set': profile})
            flash('Profile updated successfully!', 'success')
            return redirect(url_for('student_matches'))
    else:
        profile = students_col.find_one({'_id': student_id})

    return render_template('student_profile.html', profile=profile)

# GET shows the page too, in case someone reloads it from the address bar
@app.route('/student/resume', methods=('GET', 'POST'))
@student_login_required
def upload_resume():
    """Fills in the Skills box from a resume. Nothing is saved until the student checks it and presses Save."""
    profile = students_col.find_one({'_id': ObjectId(session['student_id'])}) or {}
    new_skills = []
    file = request.files.get('resume')
    try:
        text = resume.read_text(file.read() if file else b'')
    except ValueError as error:
        flash(str(error), 'danger')
    else:
        skills = utils.split_skills(profile.get('skills'))
        existing = {skill.lower() for skill in skills}
        found = resume.find_skills(text)
        new_skills = [skill for skill in found if skill.lower() not in existing]
        profile['skills'] = ', '.join(skills + new_skills)
        if new_skills:
            flash('We added skills from your resume to the Skills box. Nothing is saved yet: '
                  'check the list, remove anything wrong, then press Save.', 'info')
        elif found:
            flash('All the skills we found in your resume are already in your profile.', 'info')
        else:
            flash('We found no skills in your resume. Please type them in the Skills box.', 'warning')
    return render_template('student_profile.html', profile=profile, new_skills=new_skills)

@app.route('/student/matches')
@student_login_required
def student_matches():
    student_id = ObjectId(session['student_id'])
    student = students_col.find_one({'_id': student_id}) or {}
    matches = utils.find_top_matches(student, internships_col.find())
    company_names = {e['_id']: e.get('company_name') for e in employers_col.find({}, {'company_name': 1})}
    applied = {a['internship_id'] for a in applications_col.find({'student_id': student_id})}
    return render_template('student_matches.html', student=student, matches=matches,
                           company_names=company_names, applied=applied)

@app.route('/student/apply/<internship_id>', methods=['POST'])
@student_login_required
def apply_to_internship(internship_id):
    if not ObjectId.is_valid(internship_id) or not internships_col.find_one({'_id': ObjectId(internship_id)}):
        abort(404)
    student_id = session['student_id']
    # The _id combines both ids, so applying twice can't create a second application.
    # ObjectId() makes the id lowercase, so capitals in the URL can't get around that.
    applications_col.update_one(
        {'_id': f'{student_id}:{ObjectId(internship_id)}'},
        {'$setOnInsert': {'student_id': ObjectId(student_id), 'internship_id': ObjectId(internship_id),
                          'applied_at': datetime.now(), 'status': 'Applied'}},
        upsert=True)
    flash('Application sent!', 'success')
    return redirect(url_for('student_matches'))

@app.route('/student/applications')
@student_login_required
def student_applications():
    applications = list(applications_col.find({'student_id': ObjectId(session['student_id'])}).sort('applied_at', -1))
    internships = {i['_id']: i for i in internships_col.find({'_id': {'$in': [a['internship_id'] for a in applications]}})}
    company_names = {e['_id']: e.get('company_name') for e in employers_col.find({}, {'company_name': 1})}
    return render_template('student_applications.html', applications=applications, internships=internships,
                           company_names=company_names)

@app.route('/student/applications/<internship_id>/withdraw', methods=['POST'])
@student_login_required
def withdraw_application(internship_id):
    # A rejected application stays, or withdrawing and applying again would erase the rejection
    result = applications_col.delete_one(
        {'_id': f"{session['student_id']}:{internship_id}", 'status': {'$ne': 'Rejected'}})
    if result.deleted_count:
        flash('Application withdrawn.', 'info')
    else:
        flash('This application can no longer be withdrawn.', 'warning')
    return redirect(url_for('student_applications'))

@app.route('/student/delete', methods=['POST'])
@student_login_required
def delete_student_account():
    student_id = session['student_id']
    applications_col.delete_many({'student_id': ObjectId(student_id)})
    students_col.delete_one({'_id': ObjectId(student_id)})
    session.clear()
    flash('Your account and profile have been permanently deleted.', 'info')
    return redirect(url_for('index'))

# --- Employer Routes ---
@app.route('/employer/signup', methods=('GET', 'POST'))
def employer_signup():
    if request.method == 'POST':
        error = create_account(employers_col, company_name=request.form['company_name'].strip())
        if error is None:
            flash('Signup successful! Please log in.', 'success')
            return redirect(url_for('employer_login'))
        flash(error, 'danger')
    return render_template('employer_signup.html')

@app.route('/employer/login', methods=('GET', 'POST'))
def employer_login():
    if request.method == 'POST':
        # FIX: Clean the email input
        email = request.form['email'].strip().lower()
        password = request.form['password']
        
        employer = employers_col.find_one({'email': email})
        
        if employer is None or not check_password_hash(employer.get('password', ''), password):
            flash('Incorrect email or password.', 'danger')
        else:
            session.clear()
            session['employer_id'] = str(employer['_id'])
            return redirect(url_for('employer_profile'))
            
    return render_template('employer_login.html')

@app.route('/employer/profile', methods=('GET', 'POST'))
@employer_login_required
def employer_profile():
    employer_id = ObjectId(session['employer_id'])

    if request.method == 'POST':
        company_name = request.form['company_name'].strip()
        if company_name:
            employers_col.update_one({'_id': employer_id}, {'$set': {'company_name': company_name}})
            flash('Company name updated.', 'success')
        else:
            flash('Company name is required.', 'danger')
        return redirect(url_for('employer_profile'))

    internships = list(internships_col.find({'employer_id': employer_id}))
    for internship in internships:
        internship['applicants'] = applications_col.count_documents({'internship_id': internship['_id']})
    return render_template('employer_profile.html', employer=employers_col.find_one({'_id': employer_id}),
                           internships=internships)

def own_internship_or_404(internship_id):
    """Employers may only see and change their own internships."""
    internship = ObjectId.is_valid(internship_id) and internships_col.find_one(
        {'_id': ObjectId(internship_id), 'employer_id': ObjectId(session['employer_id'])})
    return internship or abort(404)

@app.route('/employer/internships/new', methods=('GET', 'POST'))
@app.route('/employer/internships/<internship_id>/edit', methods=('GET', 'POST'))
@employer_login_required
def edit_internship(internship_id=None):
    internship = own_internship_or_404(internship_id) if internship_id else {}

    if request.method == 'POST':
        fields = ('position_offered', 'description', 'required_skills', 'location_of_work', 'stipend')
        form = {field: request.form.get(field, '').strip() for field in fields}
        if form['position_offered'] and form['location_of_work'] and utils.split_skills(form['required_skills']):
            if internship:
                internships_col.update_one({'_id': internship['_id']}, {'$set': form})
            else:
                internships_col.insert_one({**form, 'employer_id': ObjectId(session['employer_id'])})
            flash('Internship saved.', 'success')
            return redirect(url_for('employer_profile'))
        flash('Position, required skills and location are required.', 'danger')
        internship = {**internship, **form}

    return render_template('internship_form.html', internship=internship)

@app.route('/employer/internships/<internship_id>/delete', methods=['POST'])
@employer_login_required
def delete_internship(internship_id):
    internship = own_internship_or_404(internship_id)
    internships_col.delete_one({'_id': internship['_id']})
    applications_col.delete_many({'internship_id': internship['_id']})
    flash('Internship deleted.', 'info')
    return redirect(url_for('employer_profile'))

@app.route('/employer/internships/<internship_id>/applicants')
@employer_login_required
def internship_applicants(internship_id):
    internship = own_internship_or_404(internship_id)
    applications = {a['student_id']: a for a in applications_col.find({'internship_id': internship['_id']})}
    students = students_col.find({'_id': {'$in': list(applications)}}, {'password': 0})
    applicants = [{**student, **utils.score_match(student, internship), 'application': applications[student['_id']]}
                  for student in students]
    applicants.sort(key=lambda applicant: applicant['match_percentage'], reverse=True)
    return render_template('applicants.html', internship=internship, applicants=applicants)

@app.route('/employer/internships/<internship_id>/applicants/<student_id>/status', methods=['POST'])
@employer_login_required
def set_application_status(internship_id, student_id):
    internship = own_internship_or_404(internship_id)
    status = request.form.get('status')
    if status not in ('Shortlisted', 'Accepted', 'Rejected'):
        abort(400)
    result = applications_col.update_one({'_id': f"{student_id}:{internship['_id']}"}, {'$set': {'status': status}})
    if not result.matched_count:
        abort(404)
    flash(f'Application marked as {status}.', 'success')
    return redirect(url_for('internship_applicants', internship_id=internship['_id']))

if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'initdb':
        print("Initializing the database (dropping existing collections)...")
        for name in ('students', 'employers', 'internships', 'applications'):
            db.drop_collection(name)
        print("Collections cleared. MongoDB will auto-create them on the first insertion.")
    else:
        app.run(debug=os.environ.get('FLASK_DEBUG') == '1')