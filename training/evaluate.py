"""Compares models with the scores in test_pairs.csv: python training/evaluate.py [model ...]"""
import csv
import os
import sys
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr
from sentence_transformers import SentenceTransformer
from sklearn.metrics import roc_auc_score

# Use PyTorch's own GPU code; otherwise transformers downloads and runs compiled code from the internet
os.environ['USE_HUB_KERNELS'] = 'NO'

HERE = Path(__file__).parent
TEST_PAIRS = HERE / 'test_pairs.csv'
# extra_pairs.csv has typos and personality words. They are kept apart because resume.py uses the names
# in train_pairs.csv as its list of known skills.
TRAIN_FILES = HERE / 'train_pairs.csv', HERE / 'extra_pairs.csv'
SKILLMATCH = HERE / 'skillmatch-1k' / 'test.csv'
MODEL_DIR = HERE / 'skill-model'
BASE_MODEL = 'all-mpnet-base-v2'
CUTOFF = 0.60  # copy of SKILL_CUTOFF in utils.py; importing it from there would load the app's model


def read_rows(path, columns):
    """Returns one list per row: the row's number in Excel, then the text of each wanted column."""
    with open(path, encoding='utf-8-sig', newline='') as file:  # Excel puts a BOM in its UTF-8 files
        reader = csv.DictReader(file)
        missing = [column for column in columns if column not in (reader.fieldnames or [])]
        if missing:
            sys.exit(f'{path.name} has no column called: {", ".join(missing)}')
        return [[reader.line_num, *((row[column] or '').strip() for column in columns)]
                for row in reader if any(row.values())]


def is_score(text):
    try:
        return 0 <= float(text) <= 1
    except ValueError:
        return False


def read_scored_pairs(path):
    rows = read_rows(path, ['skill_a', 'skill_b', 'score'])
    bad = [f'{number} ({score})' if score else str(number)
           for number, skill_a, skill_b, score in rows if not (skill_a and skill_b and is_score(score))]
    if bad or not rows:
        sys.exit(f'{path.name}: {len(bad)} of {len(rows)} rows are not ready. '
                 f'Each row needs two skills and a score from 0 to 1.\nRows to fix: {", ".join(bad)}')
    return [(skill_a, skill_b, float(score)) for _, skill_a, skill_b, score in rows]


def read_training_pairs():
    return [pair for path in TRAIN_FILES for pair in read_scored_pairs(path)]


def pair_key(skill_a, skill_b):
    return frozenset((skill_a.lower(), skill_b.lower()))


def compare(model, pairs):
    """Returns the scores and the model's cosine similarities for the pairs."""
    skills_a, skills_b, scores = zip(*pairs)
    vectors_a = model.encode(list(skills_a), normalize_embeddings=True)
    vectors_b = model.encode(list(skills_b), normalize_embeddings=True)
    return np.array(scores), (vectors_a * vectors_b).sum(axis=1)


def skillmatch_auc(model):
    """A second check on real job-ad pairs, to see whether training damaged the model's general knowledge."""
    trained_on = {pair_key(a, b) for a, b, _ in read_training_pairs()}
    pairs = [(a, b, related == 'True') for _, a, b, related in read_rows(SKILLMATCH, ['skill_a', 'skill_b', 'related'])
             if pair_key(a, b) not in trained_on]
    return roc_auc_score(*compare(model, pairs))


def report(name, pairs):
    model = SentenceTransformer(name)
    scores, similarities = compare(model, pairs)
    errors = np.abs(similarities - scores)
    same_side = (scores >= CUTOFF) == (similarities >= CUTOFF)

    print(f'\n=== {name} ({len(pairs)} pairs) ===')
    print(f'Spearman correlation:      {spearmanr(scores, similarities).statistic:.3f}  (1 is best)')
    print(f'Mean absolute error:       {errors.mean():.3f}  (0 is best)')
    print(f'Right side of {CUTOFF:.2f}:        {same_side.mean():.1%}')
    print(f'ROC AUC (any cut-off):     {roc_auc_score(scores >= CUTOFF, similarities):.3f}  (1 is best, 0.5 is guessing)')
    print(f'SkillMatch-1K ROC AUC:     {skillmatch_auc(model):.3f}  (should not drop much after training)')
    print('Largest errors:\n  sheet  model  pair')
    for i in np.argsort(-errors)[:10]:
        print(f'  {scores[i]:5.2f}  {similarities[i]:5.2f}  {pairs[i][0]} / {pairs[i][1]}')


if __name__ == '__main__':
    test_pairs = read_scored_pairs(TEST_PAIRS)
    models = sys.argv[1:] or [BASE_MODEL] + ([str(MODEL_DIR)] if MODEL_DIR.exists() else [])
    for model_name in models:
        report(model_name, test_pairs)
