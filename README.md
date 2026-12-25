# InternMatch: AI Internship Matcher

A full-stack web app that matches students to internships by what their skills **mean**, not only by matching words. It shows students why each internship fits and which skills to learn next, and gives companies a ranked list of applicants.

The first version used a pre-trained language model as it was. This version uses a model **fine-tuned on 2,803 scored skill pairs**, which raised its ranking score on a 100-pair test set from **0.50 to 0.86**.

**Built with:** Python, Flask, MongoDB, PyTorch, Sentence Transformers, Bootstrap 5

![Internship matches, showing the skills a student has and the ones to learn](docs/matches.png)

## Contents

- [Features](#features)
- [How the matching works](#how-the-matching-works)
- [From a pre-trained model to a fine-tuned one](#from-a-pre-trained-model-to-a-fine-tuned-one)
- [Results](#results)
- [First version and now](#first-version-and-now)
- [Tech stack](#tech-stack)
- [Run it yourself](#run-it-yourself)
- [Project structure](#project-structure)
- [Security](#security)
- [Limits and next steps](#limits-and-next-steps)

## Features

**For students**
- Up to five matching internships, each with a score, the skills they have and the skills to learn
- Resume upload: the app reads a PDF and suggests skills, and nothing is saved until the student checks them
- Apply with one click, follow the status of each application, or withdraw it

**For companies**
- Post, edit and delete several internships
- See applicants ranked by match, with matching and missing skills
- Shortlist, accept or reject each applicant

| Home page | Profile, with skills as tags | Applicants, best match first |
|---|---|---|
| ![Home page](docs/home.png) | ![Profile page](docs/profile.png) | ![Applicants page](docs/applicants.png) |

## How the matching works

```mermaid
flowchart LR
    A[Student skills] --> C[Fine-tuned model]
    B[Required skills] --> C
    C --> D[Compare each required skill<br>with the closest student skill]
    E[Interests, goals, education] --> F[Compare with the<br>job description]
    D -->|70%| G[Match score]
    F -->|30%| G
    G --> H[Ranked list, with skills<br>you have and skills to learn]
```

1. The model turns each skill into a list of 768 numbers that stands for its meaning. Similar meanings get similar numbers.
2. Each required skill is compared with the student's closest skill, using cosine similarity. From 0.60 it counts as a match, so "Networking" can match "Network Routing".
3. The student's interests, goals and education are compared with the job title and description.
4. The score is 70% skills and 30% interests. Scores under 30% are hidden.

**Example:** the demo student and an Embedded Systems internship.

| Required skill | Closest student skill | Similarity |
|---|---|---|
| Embedded C | Embedded C | 1.00 |
| Microcontrollers | Embedded C | 0.82 |
| Arduino | Arduino | 1.00 |
| Python | Python | 1.00 |

Skills average 0.955 and interests score 0.629, so the match is 0.955 × 70 + 0.629 × 30 = **86%**.

## From a pre-trained model to a fine-tuned one

The first version used [all-mpnet-base-v2](https://huggingface.co/sentence-transformers/all-mpnet-base-v2) without any training. It knows general English well, but it had clear problems with skills: it didn't understand common short forms, and it thought Python was as close to Excel as Arduino is to microcontrollers.

So the model was trained further (fine-tuned) on skill pairs with a score from 0 (unrelated) to 1 (the same skill). Training uses a plain PyTorch loop that lowers the squared error between the model's cosine similarity and the score. It takes about a minute and a half on a laptop RTX 4050.

| Skill pair | Pre-trained | Fine-tuned |
|---|---|---|
| OOPs / Object Oriented Programming | 0.10 | **0.84** |
| DSA / Data Structures and Algorithms | 0.22 | **0.80** |
| Arduino / Microcontrollers | 0.53 | **0.77** |
| Python / Excel | 0.53 | **0.30** |

The first two pairs come from the test set, so the model never trained on them. The last two were training examples.

**It took three rounds:**

1. **Round 1** scored well on the test set, but testing real matches showed that it thought all well-known software tools were alike. It rated Metasploit (security) and HubSpot (marketing) 0.86.
2. **Round 2** added 450 pairs of tools from different fields, which fixed that.
3. **Round 3** added 600 pairs for typos, personality words and engineering tools from different branches.

The full story, data and scripts are in [training/README.md](training/README.md).

## Results

| Check | Pre-trained | Fine-tuned |
|---|---|---|
| Ranks 100 test skill pairs in the right order (Spearman, 1 is best) | 0.50 | **0.86** |
| Average error per pair (0 is best) | 0.26 | **0.14** |
| Agrees with the test set on "match" or "not a match" | 76% | **88%** |
| Separates related from unrelated skills in real job ads (SkillMatch-1K, ROC AUC) | 0.854 | 0.851 |
| 44 test students: the right internship is shown | 36 of 41 | **40 of 41** |
| 44 test students: the right internship comes first | 32 of 41 | 34 of 41 |
| 44 test students: shown a clearly wrong internship | 6 of 44 | 5 of 44 |

Three of the 44 students should get no match, so some rows are out of 41.

**What this means:** the fine-tuned model understands skills much better and leaves fewer students without a match, and it kept its general knowledge. It is **not** clearly better at choosing the first result, because a lead of 2 students could be chance.

**How far to trust it:** an AI (Claude) wrote the training pairs, the test students and most of the test scores. I adjusted 22 of the 100 test scores. Good results therefore partly mean that the model agrees with that AI. SkillMatch-1K is independent, because it comes from real job ads.

## First version and now

| | First version | Now |
|---|---|---|
| Model | Pre-trained, used as it was | Fine-tuned on 2,803 skill pairs |
| Matching | All skills blended into one text | Each required skill compared on its own |
| Explains the match | No | Skills you have and skills to learn |
| Speed | Processed every profile again on each save | Remembers skills it has already processed |
| Internships | One per company | Several per company |
| Applications | None | Apply, track, withdraw, shortlist, accept, reject |
| Resume upload | None | Reads skills from a PDF |
| Security | Basic login | Hashed passwords, CSRF protection, ownership checks |
| Design | Bootstrap template look | Redesigned pages that also fit phones |
| Tests | None | 24 automated tests |

## Tech stack

| Part | Used for |
|---|---|
| Python, Flask, Jinja | Web server and pages |
| MongoDB (PyMongo) | Students, companies, internships and applications |
| PyTorch, Sentence Transformers | Fine-tuning and running the model |
| scikit-learn, SciPy | Measuring the model |
| pypdf | Reading resumes |
| Bootstrap 5, JavaScript | Page design and skill tags |

## Run it yourself

You need Python (built with 3.12), Git, and [MongoDB Community Server](https://www.mongodb.com/try/download/community) running on its default port, 27017.

```powershell
git clone https://github.com/ParshwaGosrani/Flask-AI-Internship-Matcher.git
cd Flask-AI-Internship-Matcher
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python seed.py
python app.py
```

On Mac or Linux, use `source .venv/bin/activate` instead of the `Activate.ps1` line.

Then open http://127.0.0.1:5000. The first start downloads the pre-trained model (about 400 MB).

- **Demo data:** `seed.py` **clears the database**, then adds one demo student and ten sample internships. The demo login is in that file. To try the company side, sign up as a new employer.
- **Fine-tuned model:** it is about 420 MB, too big for GitHub, so a fresh copy of the project uses the pre-trained one. Run `python training/train.py` to make your own; the app then uses it automatically.

| Setting (environment variable) | What it does |
|---|---|
| `SECRET_KEY` | Keeps people logged in after a restart. Without it, a random key is used each time. |
| `FLASK_DEBUG=1` | Reloads the app when the code changes. Only for your own computer. |

**Tests** need no database or AI model:

```powershell
python -m unittest test_app
```

**Measure the models** with `python training/evaluate.py` (skill pairs) and `python training/evaluate_matching.py` (whole matching).

## Project structure

| File or folder | What it is |
|---|---|
| `app.py` | Pages, logins, internships and applications |
| `utils.py` | The matching |
| `resume.py` | Finds skills in a resume PDF |
| `seed.py` | Demo data |
| `test_app.py` | Automated tests |
| `templates/`, `static/` | Pages, styles and script |
| `training/` | Training data, scripts, tests and results for the model |
| `docs/` | Screenshots |

## Security

- Passwords are stored as hashes, and no keys are kept in the code.
- Every form has CSRF protection, and input is checked on the server.
- Companies can only open and change their own internships and applicants.
- Resumes are never stored. Uploads are limited in size, pages and reading time.

Before putting it online, add a limit on login attempts, set `SECRET_KEY`, keep the database address out of the code, and use a production web server.

## Limits and next steps

- **No skill levels.** "Python" counts the same for a beginner and an expert. Next step: beginner, intermediate and advanced.
- **No filters.** Location and stipend are shown but don't affect the matches.
- **Sometimes too generous.** In the screenshot above, knowing Python gives partial credit for Scikit-Learn.
- **Close fields still get mixed up,** such as civil and mechanical engineering.
- **Resumes:** scanned PDFs can't be read, and the reader was only tested on made-up resumes.

## Credits

- [all-mpnet-base-v2](https://huggingface.co/sentence-transformers/all-mpnet-base-v2) by the Sentence Transformers team, the model this one was trained from
- [SkillMatch-1K](https://huggingface.co/datasets/jensjorisdecorte/SkillMatch-1K) (MIT licence) by Decorte et al., [*SkillMatch: Evaluating Self-supervised Learning of Skill Relatedness*](https://arxiv.org/abs/2410.05006), 2024
- The new version was built with help from Claude Code
