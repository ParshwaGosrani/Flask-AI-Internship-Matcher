# Training our own skill model

The app uses a ready-made model (`all-mpnet-base-v2`) to decide how similar two skills are.
Here we train that model further on our own skill pairs, then check whether it really got better.

## Files

| File | What it is |
|---|---|
| `train_pairs.csv` | Skill pairs with scores. The model learns from these. `resume.py` also uses the names as its list of known skills. |
| `extra_pairs.csv` | More training pairs: typos and personality words, kept apart so that `resume.py` doesn't treat them as skills. |
| `test_pairs.csv` | 100 other pairs with scores. The model never learns from these. |
| `skillmatch-1k/test.csv` | 2,000 real pairs from job ads, marked related or not. Only used as a second check. |
| `train.py` | Trains the model and saves it in `skill-model/`. |
| `evaluate.py` | Compares the old and new models with the test scores. |
| `match_students.csv`, `match_internships.csv` | 44 made-up students and 26 internships, with the right answer for each student. |
| `evaluate_matching.py` | Runs the app's whole matching on those students with both models. |
| `skill-model/` | The trained model, made by `train.py`. About 420 MB. |

**Do not commit `training/skill-model/`.** It is too large for GitHub. Anyone can make it again with `train.py`.

## Step 1: Score the test sheet

**Who scored it:** the current scores were filled in by an AI (Claude), then the project owner adjusted 22 of the 100. The training pairs were also scored by an AI, so a good result partly means "the model agrees with the AI". For stronger proof, clear the `score` column and have a person fill it in like this:

Do this **before** you look at `train_pairs.csv`. If you see those scores first, they will influence yours.

1. Open `test_pairs.csv` in Excel.
2. For each row, ask: *"If an internship asks for one of these and the student has the other, how much of the requirement is covered?"*
3. Type a number in the `score` column:

| Score | Meaning | Example |
|---|---|---|
| 1 | The same skill | JS / JavaScript |
| 0.5 | Somewhat related | Python / R |
| 0 | Unrelated | Excel / Welding |

You can use numbers in between, like 0.3 or 0.8. A score of 0.6 or more means "the app should count this as a match".

**If it only works one way, give about 0.5.** Someone who knows React also knows JavaScript, but someone who knows JavaScript may not know React.

4. Fill every row, then save. If Excel asks about the format, keep it as **CSV**, not `.xlsx`.

Use your own judgement, and do not ask an AI for the scores.

## Step 2: Run the commands

Run these from the main project folder, in this order:

```
.venv\Scripts\activate
python training/evaluate.py
python training/train.py
python training/evaluate.py
```

- The first `evaluate.py` shows how good the old model is. If some rows are not scored yet, it tells you which ones.
- `train.py` prints a validation score before training and after each epoch (one full pass over the training pairs). It saves only the best epoch. If training did not help, it says so and saves nothing.
- The second `evaluate.py` shows the old and new models one after the other.

For a quick trial first, use `python training/train.py --limit 100 --epochs 1`.
A trial never saves a model.

**GPU:** `train.py` prints `using cuda` when it uses the graphics card. If it prints `using cpu`, it still works, but slower. To use the card, install the CUDA version of PyTorch with the command from https://pytorch.org/get-started/locally/

## Results so far

| Check | Original model | Our model |
|---|---|---|
| Spearman correlation | 0.498 | **0.855** |
| Mean absolute error | 0.264 | **0.144** |
| Right side of 0.60 | 76% | **88%** |
| ROC AUC | 0.740 | **0.932** |
| SkillMatch-1K ROC AUC | 0.854 | 0.851 |

It took three rounds:

1. **Round 1** scored well here but thought that well-known tools were all alike (Metasploit and HubSpot got 0.86).
2. **Round 2** added 450 pairs of tools from different fields, which fixed that.
3. **Round 3** added 600 pairs for mistakes found with the student test below: engineering tools from different branches, personality words ("Quick learner" matched AI jobs) and typos.

Round 3 was checked on 215 more pairs that it never trained on:

| Check | Original | Round 2 | Round 3 |
|---|---|---|---|
| Engineering skills from different branches wrongly accepted | 0% | 5% | 1% |
| Typos matched to the right skill | 49% | 71% | 82% |
| Typos matched to a wrong skill | 0% | 0% | 3% |
| Personality words matched to a technical skill | 0% | 0% | 0% |

Always check the app's real matches too, not only these tables.

### The whole matching

`python training/evaluate_matching.py` tests what students really see. The cases and answers were written by an AI before any model was run, and many are difficult on purpose.

| Check | Original model | Our model |
|---|---|---|
| Right internship first | 32 of 41 | 34 of 41 |
| Right internship shown at all | 36 of 41 | **40 of 41** |
| Should get some but got nothing | 5 of 41 | **1 of 41** |
| Students shown a clearly wrong internship | 6 of 44 | 5 of 44 |
| Should get nothing but did | 0 of 3 | 0 of 3 |

So our model finds the right internship for more students, but it is not clearly better at putting it first: a difference of 2 students could be chance. This test also showed which mistakes to fix in round 3, so it is no longer fully independent.

The app uses `training/skill-model/` by itself when the folder exists, and the original model when it doesn't.

## Reading the results

- **Spearman correlation:** does the model put the pairs in the same order as the test sheet? Closer to 1 is better.
- **Mean absolute error:** how far the model is from the test scores on average. Closer to 0 is better.
- **Right side of 0.60:** how often the model and the test sheet agree on "match" or "not a match" at the app's cut-off.
- **SkillMatch-1K ROC AUC:** the same idea on real job-ad pairs. It should not drop much after training. If it does, the new model has forgotten things the old one knew.
- **ROC AUC:** how well the model separates matches from the rest at any cut-off. 1 is best, 0.5 is guessing.

If the new model has a better ROC AUC but a worse "right side of 0.60", it may just need a different cut-off in the app.

## Credit

SkillMatch-1K (MIT licence) is from Decorte et al., *SkillMatch: Evaluating Self-supervised Learning of Skill Relatedness*, 2024: https://arxiv.org/abs/2410.05006
