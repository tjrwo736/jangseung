# Jangseung 0.3.4 — package information and a way to send feedback

[한국어](release_0.3.4.md)

Decisions, hooks and installation behave as before. There is no code change, so there is no hurry to update from 0.3.3.

```bash
python -m pip install --upgrade jangseung==0.3.4
```

There is no need to run `aeg install` again.

## What changed

- **PyPI package information.** 12 keywords, classifiers (Python 3.10 to 3.14, security and quality topics), and links to the release list and the English README. Before, there were no keywords and four classifiers.
- **Three issue forms.** Quick feedback, blocked when it should not have been, and install or runtime problems. Ways around a decision are sent to a private report instead of a public issue. Blank issues can still be opened.
- **A "Feedback" section in the README.** Jangseung sends no usage data anywhere, so we only learn what gets in the way when someone writes.

## Check results

- Automated tests: 1990 passed, 21 skipped on Windows, Python 3.14.
- A wheel built from this version carries the 12 keywords, 13 classifiers and 5 links.
- The three issue forms are shown as forms on GitHub.
- No file under `jangseung/`, `hooks/` or `aeg` changed since 0.3.3.
