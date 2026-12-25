"""Security, matching and resume checks. Needs no database or AI model. Run: python -m unittest test_app"""
import io
import sys
import time
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

sys.modules['sentence_transformers'] = MagicMock()  # avoids loading the AI model
import numpy as np
import app as webapp
import resume
import utils
from bson.objectid import ObjectId
from pymongo.errors import DuplicateKeyError
from pypdf import PdfWriter
from werkzeug.security import check_password_hash, generate_password_hash

USER_ID = '0' * 24
JOB_ID = '1' * 24
OTHER_ID = '2' * 24
SIGNUP = {'email': ' A@b.c ', 'password': 'long-enough', 'confirm_password': 'long-enough'}


def mock_database():
    for name in ('students_col', 'employers_col', 'internships_col', 'applications_col'):
        setattr(webapp, name, MagicMock())


class SecurityTest(unittest.TestCase):
    def setUp(self):
        mock_database()
        webapp.app.config['WTF_CSRF_ENABLED'] = False
        self.client = webapp.app.test_client()

    def test_signup_stores_only_a_hash(self):
        for path, col, name in (('/student/signup', webapp.students_col, 'name'),
                                ('/employer/signup', webapp.employers_col, 'company_name')):
            self.client.post(path, data={**SIGNUP, name: 'A'})
            stored = col.insert_one.call_args[0][0]
            self.assertEqual((stored[name], stored['email']), ('A', 'a@b.c'))
            self.assertNotEqual(stored['password'], SIGNUP['password'])
            self.assertTrue(check_password_hash(stored['password'], SIGNUP['password']))

    def test_signup_rejects_bad_details(self):
        for bad, message in (({'name': '  '}, 'All fields are required.'),
                             ({'email': 'not-an-email'}, 'Enter a valid email address.'),
                             ({'password': 'short', 'confirm_password': 'short'}, 'at least 8 characters.'),
                             ({'confirm_password': 'different1'}, 'Passwords do not match.')):
            html = self.client.post('/student/signup', data={**SIGNUP, 'name': 'A', **bad}).get_data(as_text=True)
            self.assertIn(message, html)
        webapp.students_col.insert_one.assert_not_called()

        webapp.students_col.insert_one.side_effect = DuplicateKeyError('duplicate')
        html = self.client.post('/student/signup', data={**SIGNUP, 'name': 'A'}).get_data(as_text=True)
        self.assertIn('already registered', html)

    def test_student_profile_is_checked_and_keeps_what_was_typed(self):
        with self.client.session_transaction() as session:
            session['student_id'] = USER_ID
        good = {'phone': '9876543210', 'location': 'Delhi (NCR) - 110001', 'skills': 'Python'}
        for bad in ({'phone': '12345'}, {'phone': '98765abcde'}, {'location': ' '}, {'skills': ' , '}):
            html = self.client.post('/student/profile', data={**good, 'interests': 'Kept text', **bad}).get_data(as_text=True)
            self.assertIn('Kept text', html)
        webapp.students_col.update_one.assert_not_called()
        self.assertEqual(self.client.post('/student/profile', data=good).status_code, 302)
        webapp.students_col.update_one.assert_called_once()

    def test_home_page_sends_logged_in_users_to_their_own_page(self):
        self.assertIn('Find internships', self.client.get('/').get_data(as_text=True))
        for key, page in (('student_id', '/student/matches'), ('employer_id', '/employer/profile')):
            with self.client.session_transaction() as session:
                session.clear()
                session[key] = USER_ID
            self.assertEqual(self.client.get('/').location, page)

    def test_login_needs_the_right_password(self):
        account = {'_id': USER_ID, 'password': generate_password_hash('pw')}
        listing = {'_id': USER_ID}  # sample employers have no password
        for path, col in (('/student/login', webapp.students_col), ('/employer/login', webapp.employers_col)):
            for stored, password, status in ((account, 'pw', 302), (account, 'bad', 200),
                                             (listing, '', 200), (listing, 'pw', 200), (None, 'pw', 200)):
                col.find_one.return_value = stored
                response = self.client.post(path, data={'email': 'a@b.c', 'password': password})
                self.assertEqual(response.status_code, status, (path, stored, password))

    def test_post_without_csrf_token_is_rejected(self):
        webapp.app.config['WTF_CSRF_ENABLED'] = True
        with self.client.session_transaction() as session:
            session['student_id'] = USER_ID
        for path in ('/student/delete', '/student/resume'):
            self.assertEqual(self.client.post(path).status_code, 400, path)
        webapp.students_col.delete_one.assert_not_called()

    def test_every_form_has_a_csrf_token(self):
        with self.client.session_transaction() as session:
            session['student_id'] = session['employer_id'] = USER_ID
        application = {'student_id': ObjectId(USER_ID), 'internship_id': ObjectId(JOB_ID), 'applied_at': datetime.now()}
        found = webapp.applications_col.find.return_value
        found.__iter__.return_value = found.sort.return_value = [application]
        webapp.internships_col.find_one.return_value = {'_id': ObjectId(JOB_ID)}
        webapp.students_col.find.return_value = [{'_id': ObjectId(USER_ID)}]
        for path in ('/student/signup', '/student/login', '/student/profile', '/student/resume', '/student/applications',
                     '/employer/signup', '/employer/login', '/employer/profile', '/employer/internships/new',
                     f'/employer/internships/{JOB_ID}/applicants'):
            html = self.client.get(path).get_data(as_text=True)
            self.assertGreater(html.count('<form'), 0, path)
            self.assertEqual(html.count('<form'), html.count('name="csrf_token"'), path)

    def test_employers_only_reach_their_own_internships(self):
        job = {'_id': ObjectId(JOB_ID), 'employer_id': ObjectId(USER_ID)}
        webapp.internships_col.find_one.side_effect = lambda query: job if query.items() <= job.items() else None
        url = f'/employer/internships/{JOB_ID}'
        for employer, status in ((USER_ID, 200), (OTHER_ID, 404)):
            with self.client.session_transaction() as session:
                session['employer_id'] = employer
            for path in ('/applicants', '/edit'):
                self.assertEqual(self.client.get(url + path).status_code, status, (employer, path))
        self.assertEqual(self.client.post(url + '/edit', data={}).status_code, 404)
        self.assertEqual(self.client.post(url + '/delete').status_code, 404)
        self.assertEqual(self.client.get('/employer/internships/not-an-id/edit').status_code, 404)
        webapp.internships_col.delete_one.assert_not_called()

    def test_only_the_employer_can_set_an_allowed_status(self):
        job = {'_id': ObjectId(JOB_ID), 'employer_id': ObjectId(USER_ID)}
        webapp.internships_col.find_one.side_effect = lambda query: job if query.items() <= job.items() else None
        update = webapp.applications_col.update_one
        url = f'/employer/internships/{JOB_ID}/applicants/{OTHER_ID}/status'
        for employer, status, expected in ((OTHER_ID, 'Accepted', 404), (USER_ID, 'Hired', 400),
                                           (USER_ID, 'Applied', 400), (USER_ID, None, 400)):
            with self.client.session_transaction() as session:
                session['employer_id'] = employer
            data = {'status': status} if status else {}
            self.assertEqual(self.client.post(url, data=data).status_code, expected, (employer, status))
        update.assert_not_called()

        for matched, expected in ((0, 404), (1, 302)):
            update.return_value.matched_count = matched
            self.assertEqual(self.client.post(url, data={'status': 'Accepted'}).status_code, expected)
            # Called without upsert, so a missing application is never created
            update.assert_called_with({'_id': f'{OTHER_ID}:{JOB_ID}'}, {'$set': {'status': 'Accepted'}})

    def test_students_withdraw_only_their_own_unrejected_applications(self):
        with self.client.session_transaction() as session:
            session['student_id'] = USER_ID
        delete = webapp.applications_col.delete_one
        for deleted, message in ((1, 'Application withdrawn.'), (0, 'can no longer be withdrawn')):
            delete.return_value.deleted_count = deleted
            html = self.client.post(f'/student/applications/{JOB_ID}/withdraw', follow_redirects=True).get_data(as_text=True)
            self.assertIn(message, html)
            delete.assert_called_with({'_id': f'{USER_ID}:{JOB_ID}', 'status': {'$ne': 'Rejected'}})

    def test_applying_again_reuses_the_same_application(self):
        with self.client.session_transaction() as session:
            session['student_id'] = USER_ID
        job_id = 'ab' * 12
        for spelling in (job_id, job_id.upper()):
            self.client.post(f'/student/apply/{spelling}')
            query, change = webapp.applications_col.update_one.call_args[0]
            self.assertEqual(query, {'_id': f'{USER_ID}:{job_id}'})
            self.assertEqual((list(change), change['$setOnInsert']['status']), (['$setOnInsert'], 'Applied'))

    def test_my_applications_page(self):
        with self.client.session_transaction() as session:
            session['student_id'] = USER_ID
        self.assertIn("You haven't applied", self.client.get('/student/applications').get_data(as_text=True))

        # An old application without a status, a rejected one, and one whose internship is gone
        webapp.applications_col.find.return_value.sort.return_value = [
            {'internship_id': 1, 'applied_at': datetime(2026, 12, 25)},
            {'internship_id': 2, 'applied_at': datetime(2026, 12, 24), 'status': 'Rejected'},
            {'internship_id': 3, 'applied_at': datetime(2026, 12, 23), 'status': 'Accepted'}]
        webapp.internships_col.find.return_value = [{'_id': 1, 'position_offered': 'Dev', 'employer_id': 9},
                                                    {'_id': 2, 'position_offered': 'Tester', 'employer_id': 8}]
        webapp.employers_col.find.return_value = [{'_id': 9, 'company_name': 'Acme'}]
        html = self.client.get('/student/applications').get_data(as_text=True)
        for text in ('Acme', 'Unknown', '25 Dec 2026', '>Applied</span>', '>Rejected</span>', 'Internship no longer available'):
            self.assertIn(text, html)
        self.assertIn('/student/applications/1/withdraw', html)
        self.assertNotIn('/student/applications/2/withdraw', html)
        self.assertIn('/student/applications/3/withdraw', html)
        webapp.applications_col.find.assert_called_with({'student_id': ObjectId(USER_ID)})
        webapp.applications_col.find.return_value.sort.assert_called_with('applied_at', -1)

    def test_internship_needs_position_skills_and_location(self):
        with self.client.session_transaction() as session:
            session['employer_id'] = USER_ID
        form = {'position_offered': 'Dev', 'required_skills': 'Python', 'location_of_work': 'Pune'}
        for field, blank in (('position_offered', ' '), ('required_skills', ' , '), ('location_of_work', '')):
            self.client.post('/employer/internships/new', data={**form, field: blank})
        webapp.internships_col.insert_one.assert_not_called()
        self.client.post('/employer/internships/new', data=form)
        self.assertEqual(webapp.internships_col.insert_one.call_args[0][0]['employer_id'], ObjectId(USER_ID))


# Stand-in for the AI model: Linux and Linux Administration are 0.8 similar, everything else is unrelated
VECTORS = {'python': [1, 0, 0], 'linux': [0, 1, 0], 'linux administration': [0, 0.8, 0.6]}


@patch('utils.embed', lambda text: np.array(VECTORS.get(text.lower(), [0, 0, 0]), dtype='float32'))
class MatchingTest(unittest.TestCase):
    student = {'_id': USER_ID, 'skills': 'Python, Linux Administration, ', 'interests': 'AI'}
    internships = [
        {'_id': 1, 'employer_id': 9, 'position_offered': 'Partial', 'required_skills': 'python, Linux, Docker'},
        {'_id': 2, 'employer_id': 9, 'position_offered': 'Best', 'required_skills': 'Python'},
        {'_id': 3, 'employer_id': 9, 'position_offered': 'Unrelated', 'required_skills': 'Cooking'},
    ]

    def test_scores_skills_and_hides_poor_matches(self):
        best, partial = utils.find_top_matches(self.student, self.internships)
        self.assertEqual((best['position_offered'], best['match_percentage']), ('Best', 70.0))
        self.assertEqual((partial['position_offered'], partial['match_percentage']), ('Partial', 42.0))
        self.assertEqual(partial['matched_skills'], [{'skill': 'python', 'similar_to': None},
                                                     {'skill': 'Linux', 'similar_to': 'Linux Administration'}])
        self.assertEqual(partial['missing_skills'], ['Docker'])

    def test_unfinished_student_profiles(self):
        self.assertEqual(utils.find_top_matches({'_id': USER_ID}, self.internships), [])
        self.assertEqual(utils.score_match({}, self.internships[1])['match_percentage'], 0)
        no_interests = utils.find_top_matches({'skills': 'Python'}, self.internships)
        self.assertEqual(no_interests[0]['match_percentage'], 100.0)

    def test_matches_page_shows_what_was_applied_to(self):
        mock_database()
        webapp.app.config['WTF_CSRF_ENABLED'] = False
        webapp.students_col.find_one.return_value = self.student
        webapp.internships_col.find.return_value = self.internships
        webapp.employers_col.find.return_value = [{'_id': 9, 'company_name': 'Acme'}]
        webapp.applications_col.find.return_value = [{'internship_id': 2}]
        client = webapp.app.test_client()
        with client.session_transaction() as session:
            session['student_id'] = USER_ID
        html = client.get('/student/matches').get_data(as_text=True)
        for text in ('Acme', '42% &middot; Fair match', 'Linux (similar to your Linux Administration)', 'Docker'):
            self.assertIn(text, html)
        self.assertNotIn('Unrelated', html)
        self.assertEqual((html.count('Applied</span>'), html.count('>Apply</button>')), (1, 1))


def make_pdf(text):
    page = b'BT /F 12 Tf (' + text.encode() + b') Tj ET'
    return (b'%%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n'
            b'3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]/Contents 4 0 R'
            b'/Resources<</Font<</F<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>>>>>>>endobj\n'
            b'4 0 obj<</Length %d>>stream\n%s\nendstream endobj\ntrailer<</Root 1 0 R>>\nstartxref\n0\n%%%%EOF' % (len(page), page))


def locked_pdf():
    writer, file = PdfWriter(), io.BytesIO()
    writer.add_blank_page(300, 300)
    writer.encrypt('secret', algorithm='RC4-128')
    writer.write(file)
    return file.getvalue()


class ResumeTest(unittest.TestCase):
    def setUp(self):
        mock_database()
        webapp.app.config['WTF_CSRF_ENABLED'] = False
        webapp.students_col.find_one.return_value = {'phone': '9876543210', 'skills': 'python, Cooking'}
        self.client = webapp.app.test_client()
        with self.client.session_transaction() as session:
            session['student_id'] = USER_ID

    def upload(self, data):
        response = self.client.post('/student/resume', data={'resume': (io.BytesIO(data), 'resume.pdf')}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual({call[0] for call in webapp.students_col.method_calls}, {'find_one'})  # only read, never saved
        return response.get_data(as_text=True)

    def test_finds_skills_in_the_skills_section(self):
        text = """Asha Rao
TECHNICAL SKILLS
Languages: C, R, python, HTML/CSS
Tools | Git; Keil uVision (Basic), CI/CD, Machine
Learning
\u2022 Leadership
EDUCATION
B.Tech, Demo College, First Class"""
        self.assertEqual(resume.find_skills(text), ['C', 'R', 'Python', 'HTML', 'CSS', 'Git', 'Keil uVision', 'CI/CD',
                                                    'Machine Learning', 'Leadership'])
        self.assertEqual(resume.find_skills('Skills: Excel, Sales\nWon a quiz, met people'), ['Excel', 'Sales'])
        self.assertEqual(resume.find_skills('Skills\nPython\nLanguages\nEnglish, Hindi'), ['Python'])
        self.assertEqual(len(resume.find_skills('Skills: ' + ', '.join(f'Tool {n}' for n in range(99)))), 40)

    def test_finds_known_skills_in_other_text(self):
        for text, skills in (('Built an app in React Native.', ['React Native']),
                             ('Built a site in React and an app in react native.', ['React', 'React Native']),
                             ('Used C++, C#, .NET, node.js and CI/CD.', ['C++', 'C#', '.NET', 'Node.js', 'CI/CD']),
                             ('Studied machine\nlearning with Python.', ['Machine Learning', 'Python'])):
            self.assertEqual(resume.find_skills('Projects\n' + text), skills)

    def test_everyday_words_are_not_skills(self):
        for text in ('Sales Executive at American Express, Spring 2024', 'Head Chef, Express delivery', 'Grade C in R and D, SEM 5',
                     'Go to person for Word and AI', 'B.Sc. in Statistics, Diploma in Communication', 'Leadership Award, Marketing Club',
                     'Excellent communication and leadership skills', 'I react well, excel at sport and go on',
                     'github.com/asha, Python.dev@example.com'):
            self.assertEqual(resume.find_skills('Experience\n' + text), [], text)

    def test_upload_fills_in_skills_but_saves_nothing(self):
        html = self.upload(make_pdf('Skills: SQL, Python, Keil, cooking, Docker'))
        self.assertIn('value="python, Cooking, SQL, Keil, Docker"', html)
        self.assertIn('Nothing is saved yet', html)
        self.assertIn('Added from your resume, please check: <strong>SQL, Keil, Docker</strong>', html)
        self.assertIn('value="9876543210"', html)
        self.assertIn('<form method="post" action="/student/profile">', html)  # or Save would upload again

        with patch('resume.find_skills', return_value=['<img src=x>']):
            self.assertNotIn('<img', self.upload(make_pdf('x')))
        self.assertIn('already in your profile', self.upload(make_pdf('Skills: Python')))
        self.assertIn('found no skills', self.upload(make_pdf('Hello there')))

    def test_bad_files_get_a_friendly_message(self):
        with self.assertNoLogs():
            for data, message in ((b'', 'Choose a PDF file first.'), (b'PK Word file', 'not a PDF'),
                                  (b'%PDF-1.4 rubbish', 'could not be read'), (make_pdf('x')[:150], 'could not be read'),
                                  (locked_pdf(), 'password-protected'), (make_pdf(''), 'No text was found'),
                                  (b'%PDF-' + b'x' * 5 * 1024 * 1024, 'The limit is 5 MB')):
                html = self.upload(data)
                self.assertIn(message, html)
                self.assertIn('value="python, Cooking"', html)
        self.assertIn('Choose a PDF file first.', self.client.post('/student/resume').get_data(as_text=True))

    def test_slow_pdf_is_stopped(self):
        with patch('resume.MAX_SECONDS', -1), self.assertRaisesRegex(ValueError, 'could not be read'):
            resume.read_text(make_pdf('Skills: Python'))

    def test_long_row_of_digits_is_not_slow(self):
        start = time.monotonic()
        self.assertEqual(resume.find_skills('Skills\nPython 80%, SQL (100 %)\n' + '1' * resume.MAX_CHARACTERS), ['Python', 'SQL'])
        self.assertLess(time.monotonic() - start, 3)

    def test_upload_needs_a_student_login(self):
        with self.client.session_transaction() as session:
            session.clear()
            session['employer_id'] = USER_ID
        response = self.client.post('/student/resume', data={'resume': (io.BytesIO(make_pdf('Skills: SQL')), 'resume.pdf')})
        self.assertEqual(response.location, '/student/login')
        webapp.students_col.find_one.assert_not_called()


if __name__ == '__main__':
    unittest.main()
