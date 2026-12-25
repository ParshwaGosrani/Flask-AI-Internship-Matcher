"""Tests the app's whole matching on made-up students: python training/evaluate_matching.py"""
import sys
from pathlib import Path

from sentence_transformers import SentenceTransformer

from evaluate import BASE_MODEL, HERE, MODEL_DIR, read_rows

sys.path.insert(0, str(HERE.parent))  # utils.py is in the main project folder
import utils

INTERNSHIPS = HERE / 'match_internships.csv'
STUDENTS = HERE / 'match_students.csv'
INTERNSHIP_COLUMNS = ['id', 'position_offered', 'description', 'required_skills']
ANSWER_COLUMNS = ['best', 'acceptable', 'wrong']
STUDENT_COLUMNS = ['name', 'skills', 'interests', 'aspirations', 'academic_background', *ANSWER_COLUMNS, 'note']


def read_cases():
    internships = [dict(zip(INTERNSHIP_COLUMNS, row)) for _, *row in read_rows(INTERNSHIPS, INTERNSHIP_COLUMNS)]
    ids = [internship['id'] for internship in internships]
    problems = [f'{INTERNSHIPS.name}: the id "{id}" is used more than once' for id in set(ids) if ids.count(id) > 1]

    students = []
    for number, *row in read_rows(STUDENTS, STUDENT_COLUMNS):
        student = dict(zip(STUDENT_COLUMNS, row))
        for column in ANSWER_COLUMNS:
            student[column] = student[column].split()
        answers = [id for column in ANSWER_COLUMNS for id in student[column]]
        where = f'{STUDENTS.name}, row {number} ({student["name"]})'
        problems += [f'{where}: no internship has the id "{id}"' for id in answers if id not in ids]
        problems += [f'{where}: "{id}" is listed more than once in best, acceptable and wrong'
                     for id in set(answers) if answers.count(id) > 1]
        students.append(student)

    if problems or not internships or not students:
        sys.exit('\n'.join(problems) or 'Both CSV files need at least one row.')
    return internships, students


def show(matches):
    return ', '.join(f'{match["id"]} ({match["match_percentage"]:.1f}%)' for match in matches) or 'nothing'


def is_right(student, matches):
    if not student['best']:
        return not matches
    return bool(matches) and matches[0]['id'] in student['best']


def report(name, internships, students):
    """Prints the results of the model utils is using now and returns each student's matches."""
    results = [utils.find_top_matches(student, internships) for student in students]
    fitting = [(student, matches) for student, matches in zip(students, results) if student['best']]
    right_first = sum(is_right(student, matches) for student, matches in fitting)
    right_shown = sum(any(match['id'] in student['best'] for match in matches) for student, matches in fitting)
    wrong = [sum(match['id'] in student['wrong'] for match in matches) for student, matches in zip(students, results)]
    unwanted = sum(bool(matches) for student, matches in zip(students, results) if not student['best'])

    print(f'\n=== {name} (hides matches under {utils.MIN_PERCENTAGE}%) ===')
    print(f'Right internship first:           {right_first} of {len(fitting)} ({right_first / max(len(fitting), 1):.0%})')
    print(f'Right internship shown at all:    {right_shown} of {len(fitting)} ({right_shown / max(len(fitting), 1):.0%})')
    print(f'Shown a clearly wrong internship: {sum(map(bool, wrong))} of {len(students)} students, {sum(wrong)} in total')
    print(f'Should get nothing but did:       {unwanted} of {len(students) - len(fitting)}')
    print(f'Should get some but got nothing:  {sum(not matches for _, matches in fitting)} of {len(fitting)}')
    print('Students it got wrong:')
    for student, matches in zip(students, results):
        if not is_right(student, matches):
            expected = [{**internship, **utils.score_match(student, internship)}
                        for internship in internships if internship['id'] in student['best']]
            print(f'  {student["name"]}: expected {show(expected)}, got {show(matches[:1])}. {student["note"]}')
    return results


if __name__ == '__main__':
    internships, students = read_cases()
    own = None
    if MODEL_DIR.exists():
        own = report('Our own model', internships, students)
        # utils chooses its model and limit once, when imported, so swap both here. Its saved vectors
        # are looked up by text only, so without the clearing the old model's vectors would be reused.
        utils.model = SentenceTransformer(BASE_MODEL)
        utils.MIN_PERCENTAGE = 20  # copy of the original model's limit in utils.py
        utils.embed.cache_clear()
    original = report(f'Original model, {BASE_MODEL}', internships, students)

    if own:
        print('\n=== Students where the two models put a different internship first ===')
        for student, ours, theirs in zip(students, own, original):
            if [match['id'] for match in ours[:1]] != [match['id'] for match in theirs[:1]]:
                print(f'  {student["name"]}: expected {" or ".join(student["best"]) or "nothing"}, '
                      f'ours {show(ours[:1])}, original {show(theirs[:1])}')
