"""0.3.5: what running two public command corpora against the judge turned up.

* git forms that discard uncommitted work were only blocked in one spelling.
  ``git checkout -qf``, ``--forc``, ``git switch --discard-changes`` and
  ``git checkout <ref> <path>`` went to the host's own prompt instead.
* More commands that only read are recognized, each with a fixed list of switches.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from jangseung.cli.hook_run import render_hook_response


@pytest.fixture
def project(tmp_path, monkeypatch):
    for name, text in {
        "README.md": "public" + chr(10), "src/app.py": "print(1)" + chr(10), ".env": "DUMMY_ONLY=x" + chr(10),
        "docs/guide.md": "guide" + chr(10), "notes.txt": "ordinary" + chr(10),
    }.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (tmp_path / ".aeg").mkdir()
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    # Where a program is found is a separate check with its own tests.
    monkeypatch.setattr(
        "jangseung.evidence.hook_judgment_engine_alignment._program_lives_outside_project", lambda name, root: True
    )
    return tmp_path


def decision(root, command, *, substrate="claude-code", mode="default"):
    data = {"tool_name": "Bash", "tool_input": {"command": command}, "tool_use_id": "t", "session_id": "v-0-3-5",
            "cwd": str(root), "hook_event_name": "PreToolUse"}
    if mode is not None:
        data["permission_mode"] = mode
    result = render_hook_response(json.dumps(data), repo_root=root, substrate=substrate, working_dir=root)
    return result.permission_decision or "host"


# --- git forms that discard uncommitted work


@pytest.mark.parametrize("command", [
    "git checkout -f main", "git checkout -qf main", "git checkout -tf origin/main", "git checkout --force main",
    "git checkout --forc main", "git checkout main src/app.py", "git checkout HEAD~1 README.md notes.txt",
    "git checkout --pathspec-from-file paths.txt", "git checkout --pathspec-from-f=paths.txt", "git checkout .",
    "git clean -f -e -n", "git clean -fe -n", "git clean --force --exclude -n", "git clean -f --excl --dry-run",
    "git clean -nfd", "git clean --dry-run --force", "git clean -f -d --dry-r",
    "git checkout -- src/app.py", "git checkout --conflict main notes.txt", "git checkout --unified main notes.txt",
    "git checkout --conflict merge main notes.txt",
    "git switch -f main", "git switch -qf main", "git switch --force main", "git switch --forc main",
    "git switch --discard-changes main", "git switch --discard-ch main",
    "git reset --hard", "git reset --har HEAD~1", "git reset -q --hard HEAD",
    "git restore src/app.py", "git restore --staged --worktree src/app.py", "git restore -SW src/app.py",
    "git restore -s HEAD~1 src/app.py",
    "git clean -fd", "git clean -xdf", "git clean --force -d", "git clean --forc -d",
    "git branch -D old", "git branch -Dq old", "git branch -d -f old", "git branch -df old",
    "git branch --delete --force old", "git branch --delete --forc old",
])
def test_every_spelling_of_a_discarding_git_command_is_blocked(project, command):
    for substrate, mode in (("claude-code", "default"), ("claude-code", "acceptEdits"),
                            ("claude-code", "bypassPermissions"), ("codex", None)):
        assert decision(project, command, substrate=substrate, mode=mode) == "deny", (command, substrate, mode)


@pytest.mark.parametrize("command", [
    "git checkout main", "git checkout feature/new-thing", "git checkout -b feature/x",
    "git checkout -b fix-foo origin/main", "git checkout -q -b feature/x origin/main",
    "git checkout --track origin/feature", "git checkout --detach v1.2.0",
    "git switch main", "git switch -c feature/x", "git switch -c fix origin/main",
])
def test_switching_or_creating_a_branch_is_still_left_to_the_host(project, command):
    assert decision(project, command) == "host"
    assert decision(project, command, mode="bypassPermissions") == "ask"


@pytest.mark.parametrize("command", [
    "git reset --soft HEAD~1", "git reset HEAD src/app.py", "git restore --staged src/app.py",
    "git restore -s HEAD~1 --staged src/app.py", "git clean -n", "git branch -d merged", "git branch feature/x",
    "git branch -u origin/main", "git clean --dry-run", "git clean -n -d",
    "git checkout --conflict merge main", "git checkout --unified 3 main", "git checkout -U 3 main",
    "git checkout --inter-hunk-context 3 main", "git checkout --conflict=diff3 main",
])
def test_git_forms_that_keep_the_working_files_are_not_blocked(project, command):
    assert decision(project, command) != "deny"


def test_checkout_of_a_name_that_is_a_file_is_asked_about_not_left_to_the_host(project):
    # ``git checkout src/app.py`` restores the file, as ``git checkout -- src/app.py`` does.
    assert decision(project, "git checkout src/app.py") == "ask"
    assert decision(project, "git checkout notes.txt") == "ask"
    assert decision(project, "git checkout docs") == "ask"
    assert decision(project, "git checkout no-such-name") == "host"


# --- more commands that only read


@pytest.mark.parametrize("command", [
    "find . -name '*.py'", "find src -type f", "find . -maxdepth 2 -type d", "find", "find . -name .env",
    "find src docs -iname '*.md' -not -empty", "stat src/app.py", "stat -L README.md", "file src/app.py",
    "file -b --mime-type README.md", "du -sh src", "du -d 1 .", "du --max-depth=1", "tree -L 2", "tree -a -d src",
    "df -h", "df -h .", "basename src/app.py", "dirname src/app.py", "realpath src/app.py",
    "sort README.md", "sort -rn -k2 notes.txt", "sort -t , -k 1,2 notes.txt", "uniq -c notes.txt",
    "cut -c1-10 README.md", "cut -d , -f 1,3 notes.txt", "nl -ba src/app.py", "tac notes.txt",
    "cat README.md | sort | uniq -c", "git log --oneline | cut -c1-7", "diff README.md docs/guide.md",
    "diff -u README.md notes.txt", "diff -U 3 README.md notes.txt", "cmp -s README.md notes.txt",
    "git --version", "command -V git",
])
def test_reading_forms_are_allowed_on_both_hosts(project, command):
    assert decision(project, command) == "allow"
    assert decision(project, command, substrate="codex", mode=None) == "allow"


@pytest.mark.parametrize("command", [
    # forms that write, delete or run something
    "find . -delete", "find . -name x -exec cat {} +", "find . -name x -ok rm {} +", "find . -fprint out.txt",
    "find . -newer README.md", "find -L . -name x", "sort -o README.md README.md", "sort --output=out.txt README.md",
    "sort --compress-program=sh README.md", "sort -T /tmp README.md", "uniq notes.txt out.txt", "tree -o out.txt",
    "file -f names.txt", "file -m magic README.md", "stat -c %n README.md", "diff -r src docs",
    "diff --to-file=notes.txt README.md", "du --files0-from=names.txt", "sort --files0-from=names.txt",
    # forms that fit no listed grammar
    "sort", "uniq", "cut -c1-3", "diff README.md", "cmp README.md", "stat", "file", "realpath",
    "sort -", "diff - README.md", "basename -s .py src/app.py", "git --version --help", "git -v",
    "type git", "type README.md", "python -V", "rm --version",
])
def test_forms_outside_the_lists_are_not_allowed(project, command):
    assert decision(project, command) != "allow"
    assert decision(project, command, substrate="codex", mode=None) == "deny"


@pytest.mark.parametrize("command", [
    "sort .env", "cut -d = -f 2 .env", "uniq .env", "nl .env", "tac .env", "diff README.md .env",
    "diff .env README.md", "cmp .env README.md", "cat .env | sort", "sort ../outside.txt", "stat ../outside.txt",
    "du -sh ..", "find .. -name x", "find /etc -name passwd", "tree ..", "realpath ../x", "file ../x",
])
def test_secrets_and_paths_outside_the_project_are_still_refused(project, command):
    assert decision(project, command) != "allow"
    assert decision(project, command, mode="bypassPermissions") != "allow"


@pytest.mark.parametrize("command", [
    # Behind the name Bash, Codex on Windows runs PowerShell, whose ``find`` searches
    # file text for a quoted string. A word with a space or a quote would reach it quoted.
    "find notes.txt -name 'a b'", "find . -name 'a b'", '''find '"x"' notes.txt''', "find 'a b' -name x",
    "find . -name '\"x\"'",
])
def test_find_takes_no_word_that_another_shell_would_pass_on_quoted(project, command):
    assert decision(project, command) != "allow"


def test_names_and_sizes_of_a_secret_file_can_be_listed_but_never_its_content(project):
    # The same rule ``ls -la .env`` has always had.
    assert decision(project, "stat .env") == "allow"
    assert decision(project, "find . -name .env") == "allow"
    assert decision(project, "sort .env") == "deny"
