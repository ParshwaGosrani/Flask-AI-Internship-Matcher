import csv
import io
import logging
import re
import time
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import DependencyError, FileNotDecryptedError

MAX_PAGES = 10
MAX_SECONDS = 10
MAX_CHARACTERS = 50_000
MAX_SKILLS = 40

# pypdf's warnings can quote the file, and resume text must not end up in the logs
logging.getLogger('pypdf').setLevel(logging.CRITICAL)


def lookup_key(name):
    return re.sub(r'[\s-]+', ' ', name).strip().lower()


# The skill names in the training data, such as {'react native': 'React Native'}
with open(Path(__file__).parent / 'training' / 'train_pairs.csv', encoding='utf-8-sig', newline='') as pairs:
    KNOWN = {lookup_key(name): name.strip() for row in csv.DictReader(pairs) for name in (row['skill_a'], row['skill_b'])}

# Longest names first, so "React Native" wins over "React". A space also matches a hyphen or a line break.
# The end check stops "C" matching in "C++" and "GitHub" in "github.com".
KNOWN_PATTERN = re.compile(
    r'(?<!\w)(?:' + '|'.join(re.escape(key).replace(r'\ ', r'[\s-]+') for key in sorted(KNOWN, key=len, reverse=True))
    + r')(?![\w+#]|\.\w)', re.IGNORECASE)

SKILLS_HEADING = re.compile(
    r"([\w/&'-]+ ){0,3}(skills|skill ?set|competencies|proficienc(y|ies)|expertise|tech stack)( (&|and) .+| summary| set)?"
    r'|(software|tools|technologies)( (&|and) (software|tools|technologies))?', re.IGNORECASE)
OTHER_HEADING = re.compile(
    r'\b(education|academics?|qualifications?|experience|employment|internships?|projects?|certifications?|certificates|'
    r'courses|coursework|training|workshops|achievements?|accomplishments|awards?|honou?rs|activities|curricular|'
    r'interests?|hobbies|strengths|responsibilit(y|ies)|volunteer(ing)?|publications|references?|declaration|personal|'
    r'contact|profile|summary|objective|about me)\b', re.IGNORECASE)

# In a Skills section: "Databases: " or a table's "Languages " before the skills, and words that only group or rate them
GROUPS = r'([\w&]+ ){0,2}(languages|frameworks|libraries|tools|technologies|platforms|databases|concepts)'
LABEL = re.compile(rf'[^:,]{{1,40}}:|\W*{GROUPS}\s+', re.IGNORECASE)
NOT_SKILLS = re.compile(rf'{GROUPS}|basics?|beginner|intermediate|advanced|expert|proficient|fluent|native|etc|others?', re.IGNORECASE)

# One-word skills that mean something else just as often: "Marketing Club", "Head Chef", "SEM 5", "SPI 8.1".
# Most are subjects, which share a few endings; the rest are whole words.
EVERYDAY = ('ing', 'ion', 'ity', 'ics', 'ship', 'phy', 'ment', 'ance', 'ism', 'work',
            'audit', 'chef', 'databases', 'express', 'maya', 'node', 'prefect', 'sales', 'sem', 'spi')


def read_text(data):
    """Returns the text of a PDF, given its bytes. Raises ValueError with a message for the student."""
    if not data:
        raise ValueError('Choose a PDF file first.')
    if b'%PDF-' not in data[:1024]:
        raise ValueError('That file is not a PDF. Save your resume as a PDF and try again.')

    # A tiny file can be built to keep the server busy for minutes, so the time is checked at every drawing step
    deadline = time.monotonic() + MAX_SECONDS

    def stop_if_slow(*_):
        if time.monotonic() > deadline:
            raise TimeoutError

    text = ''
    try:
        for page in PdfReader(io.BytesIO(data)).pages[:MAX_PAGES]:
            stop_if_slow()
            text += page.extract_text(visitor_operand_before=stop_if_slow) + '\n'
            if len(text) > MAX_CHARACTERS:
                break
    except (FileNotDecryptedError, DependencyError):
        raise ValueError('That PDF is password-protected. Save a copy without a password and try again.') from None
    except Exception:  # a damaged file can fail in almost any way inside pypdf
        raise ValueError('That PDF could not be read. It may be damaged. Try saving it as a PDF again.') from None
    if not text.strip():
        raise ValueError('No text was found in that PDF. It may be a scan or a photo.')
    return text[:MAX_CHARACTERS]


def find_skills(text):
    """Lists the skills in a resume: the Skills section first, then known skills named anywhere else."""
    # Rejoin items that were split over two lines, such as "Machine / Learning" and "Research and / Development"
    text = KNOWN_PATTERN.sub(lambda match: ' '.join(match[0].split()), text)
    lines = re.sub(r'(&|\b(?:and|for|of|with|in)) *\n', r'\1 ', text).splitlines()

    listed, other_lines, inside, one_line = [], [], False, False
    for number, line in enumerate(lines):
        title, _, rest = line.strip().partition(':')
        if is_skills_heading(title, rest):
            inside, one_line, line = True, bool(rest.strip()) and not inside, rest
        elif is_other_heading(title, ' '.join(lines[number:number + 2])):
            inside = False
        items = split_items(line) if inside else []
        listed += items
        if not items:
            other_lines.append(line)
        if one_line and not line.rstrip().endswith(','):
            inside = one_line = False  # "Skills: Python, SQL" is the whole section

    found = {}
    for skill in listed + known_skills('\n'.join(other_lines)):
        found.setdefault(lookup_key(skill), skill)
    return list(found.values())[:MAX_SKILLS]


def is_skills_heading(title, rest):
    return (title[:1].isupper() and SKILLS_HEADING.fullmatch(title.strip()) and lookup_key(title) not in KNOWN
            and (not rest.strip() or 'skill' in title.lower()))


def is_other_heading(title, nearby):
    if not title[:1].isupper() or ',' in title or lookup_key(title) in KNOWN:
        return False
    words = len(title.split())
    if words <= 5 and OTHER_HEADING.search(title):
        return True
    # "Languages" can be a group of skills (Python, Java) or a new section (English, Hindi)
    if 'language' in title.lower():
        return not KNOWN_PATTERN.search(nearby)
    # A long line without a comma or a known skill isn't a skill, so it must be a heading we don't know, or a sentence
    return words > (1 if title.isupper() else 3) and not KNOWN_PATTERN.search(title)


def split_items(line):
    """Splits a line of a Skills section into skills. Returns none if the line is a sentence."""
    label = LABEL.match(line)
    items = []
    # Splits on anything that can't be in a skill name, such as commas, bullets, pipes, brackets and "80%".
    # At most 3 digits, or a file full of digits would keep the server busy for a very long time.
    for item in re.split(r"[^\w\s.+#&'/-]+|\s-\s|(?<!\d)\d{1,3}\s*%", line[label.end():] if label else line):
        item = ' '.join(item.split()).lstrip('-/ ').rstrip('.-/ ')
        parts = re.split(r'/| and | & ', item)
        # "HTML/CSS" is two skills, but "CI/CD" and "Health and Safety" are one
        split = lookup_key(item) not in KNOWN and any(lookup_key(part) in KNOWN for part in parts)
        items += parts if split else [item]
    if any(len(item.split()) > 4 for item in items):
        return []
    return [KNOWN.get(lookup_key(item), item.strip()) for item in items
            if lookup_key(item) in KNOWN or (1 < len(item) <= 50 and re.search(r'[^\W\d_]', item)
                                            and not NOT_SKILLS.fullmatch(item))]


def known_skills(text):
    """Finds known skills in ordinary sentences, leaving out names that are everyday words."""
    # A name of several words, or with a symbol, digit or capital inside it (C++, MySQL), can't be anything else.
    # Any other name must be spelled exactly like the skill, so "react to" and "excel at" don't count,
    # and must have at least 3 letters.
    found = []
    for match in KNOWN_PATTERN.finditer(text):
        name = KNOWN.get(lookup_key(match[0]), '')  # a few foreign letters match but aren't the same, such as K (Kelvin)
        if not name or re.search(r'^excellent |skills$', name, re.IGNORECASE):
            continue  # most resumes say "excellent communication skills" somewhere
        unmistakable = not name.isalpha() or (len(name) > 3 and not name.istitle())
        if unmistakable or (match[0] == name and len(name) > 2 and not name.lower().endswith(EVERYDAY)):
            found.append(name)
    return found
