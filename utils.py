import os
from functools import lru_cache
from pathlib import Path

from sentence_transformers import SentenceTransformer

# Use PyTorch's own GPU code; otherwise transformers downloads and runs compiled code from the internet
os.environ['USE_HUB_KERNELS'] = 'NO'

SKILL_CUTOFF = 0.60  # below this, a required skill counts as missing

# Our own model, made by training/train.py. It is too big for GitHub, so a fresh copy of the project
# uses the model it was trained from. Each limit was set from what clearly wrong internships scored.
OWN_MODEL = Path(__file__).parent / 'training' / 'skill-model'
if OWN_MODEL.exists():
    model, MIN_PERCENTAGE = SentenceTransformer(str(OWN_MODEL)), 30
else:
    model, MIN_PERCENTAGE = SentenceTransformer('all-mpnet-base-v2'), 20


# shortcut: vectors live in memory, so the first matches after a restart are slower;
# store them in MongoDB once there are thousands of companies.
@lru_cache(maxsize=10_000)
def embed(text):
    return model.encode(text, normalize_embeddings=True)


def split_skills(text):
    return [skill.strip() for skill in (text or '').split(',') if skill.strip()]


def join_fields(profile, *fields):
    return ' '.join(profile.get(field) or '' for field in fields).strip()


def score_match(student, internship):
    """Scores 70% on required skills the student has, 30% on interests vs. the job description."""
    student_skills = split_skills(student.get('skills'))
    required_skills = split_skills(internship.get('required_skills'))

    matched, missing, credit = [], [], 0
    for required in required_skills:
        # Vectors are normalized, so the dot product is the cosine similarity
        similarity, closest = max(((float(embed(skill) @ embed(required)), skill) for skill in student_skills),
                                  default=(0, None))
        if similarity < SKILL_CUTOFF:
            missing.append(required)
            continue
        credit += similarity
        matched.append({'skill': required, 'similar_to': closest if closest.lower() != required.lower() else None})

    score = credit / max(len(required_skills), 1)
    interests = join_fields(student, 'interests', 'aspirations', 'academic_background')
    if interests:
        job_text = join_fields(internship, 'position_offered', 'description')
        score = score * 0.70 + float(embed(interests) @ embed(job_text)) * 0.30

    return {
        'match_percentage': round(min(max(score, 0), 1) * 100, 2),
        'matched_skills': matched,
        'missing_skills': missing,
    }


def find_top_matches(student, internships, top_n=5):
    if not split_skills(student.get('skills')):
        return []
    matches = [{**internship, **score_match(student, internship)} for internship in internships]
    matches = [match for match in matches if match['match_percentage'] >= MIN_PERCENTAGE]
    return sorted(matches, key=lambda match: match['match_percentage'], reverse=True)[:top_n]
