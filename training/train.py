"""Fine-tunes the skill model on train_pairs.csv and extra_pairs.csv: python training/train.py [--epochs N] [--batch-size N] [--limit N]"""
import argparse
import math
import random
import sys

import torch
from scipy.stats import spearmanr
from sentence_transformers import SentenceTransformer
from sentence_transformers.util import batch_to_device
from transformers import get_linear_schedule_with_warmup

from evaluate import BASE_MODEL, MODEL_DIR, TEST_PAIRS, compare, pair_key, read_rows, read_training_pairs

LEARNING_RATE = 2e-5
SEED = 42


def load_training_pairs():
    pairs = read_training_pairs()
    # Only the names are read, so the test scores can never influence training
    test_keys = {pair_key(a, b) for _, a, b in read_rows(TEST_PAIRS, ['skill_a', 'skill_b'])}
    shared = [f'{a} / {b}' for a, b, _ in pairs if pair_key(a, b) in test_keys]
    if shared:
        sys.exit(f'{len(shared)} training pairs are also in {TEST_PAIRS.name}, so the test would not be fair. '
                 'Remove them from the training files:\n  ' + '\n  '.join(shared))
    return pairs


def validation_spearman(model, pairs):
    return spearmanr(*compare(model, pairs)).statistic


def train_one_epoch(model, pairs, batch_size, optimizer, scheduler):
    model.train()
    random.shuffle(pairs)
    total_loss = 0
    for start in range(0, len(pairs), batch_size):
        skills_a, skills_b, scores = zip(*pairs[start:start + batch_size])
        features = batch_to_device(model.preprocess([*skills_a, *skills_b]), model.device)
        # bfloat16 needs no gradient scaling, and RTX 40 cards support it
        with torch.autocast(model.device.type, dtype=torch.bfloat16, enabled=model.device.type == 'cuda'):
            vectors_a, vectors_b = model(features)['sentence_embedding'].chunk(2)
        similarities = torch.cosine_similarity(vectors_a.float(), vectors_b.float())
        loss = torch.nn.functional.mse_loss(similarities, torch.tensor(scores, device=model.device))

        optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        scheduler.step()
        total_loss += loss.item() * len(scores)
    return total_loss / len(pairs)


def main():
    parser = argparse.ArgumentParser(description=f'Fine-tunes {BASE_MODEL} on our own skill pairs.')
    parser.add_argument('--epochs', type=int, default=4)
    parser.add_argument('--batch-size', type=int, default=16)
    parser.add_argument('--limit', type=int, help='use only this many pairs, for a quick trial that saves nothing')
    args = parser.parse_args()

    pairs = load_training_pairs()
    random.seed(SEED)
    torch.manual_seed(SEED)
    random.shuffle(pairs)
    pairs = pairs[:args.limit]
    held_back = max(2, round(len(pairs) * 0.10))
    validation, training = pairs[:held_back], pairs[held_back:]

    model = SentenceTransformer(BASE_MODEL)
    print(f'Training on {len(training)} pairs, validating on {len(validation)}, using {model.device.type}')
    best = validation_spearman(model, validation)
    if math.isnan(best):
        sys.exit('The validation pairs all have the same score, so progress cannot be measured. Use more pairs.')
    print(f'Before training: validation Spearman {best:.3f}')

    steps = math.ceil(len(training) / args.batch_size) * args.epochs
    optimizer = torch.optim.AdamW(model.parameters(), lr=LEARNING_RATE)
    scheduler = get_linear_schedule_with_warmup(optimizer, num_warmup_steps=steps // 10, num_training_steps=steps)

    best_epoch = None
    for epoch in range(1, args.epochs + 1):
        loss = train_one_epoch(model, training, args.batch_size, optimizer, scheduler)
        spearman = validation_spearman(model, validation)
        print(f'Epoch {epoch}: training loss {loss:.4f}, validation Spearman {spearman:.3f}')
        if spearman > best:
            best, best_epoch = spearman, epoch
            if not args.limit:
                # The automatic model card would describe the original model, not this one
                model.save_pretrained(str(MODEL_DIR), create_model_card=False)

    if args.limit:
        print('This was a trial with --limit, so nothing was saved.')
    elif best_epoch:
        print(f'Saved epoch {best_epoch} (validation Spearman {best:.3f}) to {MODEL_DIR}')
    else:
        print(f'No epoch beat the starting model, so nothing was saved. If {MODEL_DIR} exists, it is from an earlier run.')


if __name__ == '__main__':
    main()
