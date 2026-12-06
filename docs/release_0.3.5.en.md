# Jangseung 0.3.5 — other spellings of git commands that discard changes, more read-only commands, seeing and stopping the resident process

[한국어](release_0.3.5.md)

Decisions were checked again against two public sets of commands (7,711 commands), and what that found is fixed here.

```bash
python -m pip install --upgrade jangseung==0.3.5
```

If you use the plugin, update the plugin too. There is no need to run `aeg install` again.

## Changed

### Git commands that discard changes are denied in other spellings too

0.3.4 did not deny the forms below. It did not allow them either: Claude Code asked (and in `default` and `acceptEdits` modes left `git switch` and `git checkout` to the host's own prompt), and Codex denied them then as well. They are now denied on every host and in every mode.

- **Abbreviated long options.** `git reset --har`, `git clean --forc`, `git switch --discard-c`. Git accepts any abbreviation that is not ambiguous.
- **Bundled short options.** `git branch -df`, `git branch -d -f`, `git checkout -qf`.
- **The discarding options of `git switch`.** `-f`, `--force`, `--discard-changes`.
- **`git checkout` with two names and no `--`.** `git checkout HEAD~1 src/app.py` discards the changes to that file. So does `--pathspec-from-file`.
- **`git restore --staged --worktree`.** With `--staged` present it still restores the working folder (`-SW` included).

Changed with it:

- For `git checkout <name>`, when a file or folder of that name exists, Claude Code is asked by Jangseung instead of the call being left to the host. Git restores the file when no branch has that name.
- A bundle that only unstages, such as `git restore -qS file`, is no longer denied (it is asked about).

Unchanged: switching and creating branches, as in `git checkout main`, `git checkout -b name` and `git switch main`. `git merge --abort` and `git rebase --abort` are still left to the host's prompt in Claude Code `default` mode. `git clean -n` is still not denied, and with `-f` it is still denied.

### More commands that only read are allowed

`find` (listing names only: `-name`, `-type`, `-maxdepth` and the like), `stat`, `file`, `du`, `tree`, `df`, `basename`, `dirname`, `realpath`, `sort`, `uniq`, `cut`, `nl`, `tac`, `diff` (two files), `cmp`, `git --version`, `command -V`, `whereis`.

- Each takes only a fixed list of switches. Forms that write a file or run another program (`find -delete`, `find -exec`, `sort -o`, `uniq in out`, `tree -o`, `diff -r`) are not allowed.
- Commands that read content (`sort`, `diff` and so on) get the same path checks as `cat`. `sort .env` is denied.
- Commands that only look at names and attributes (`stat`, `find` and so on) get the same checks as `ls`. `find .` covers what `ls -R` covers, and `stat .env` and `find . -name .env` are allowed because only the name shows. 0.3.4 denied those two.
- They are allowed only when PATH finds the program outside the project.
- Codex has no way to ask a person, so it denied all of these. Claude Code asked every time.
- `python -V` is not included. As decided in 0.3.0, a command that starts an interpreter is not allowed automatically.

### The resident judging process can be seen and stopped (Windows)

- `aeg resident status` shows the resident judging processes and whether each answers. A key file left without a process is shown too.
- `aeg resident stop` stops them. Protection is unchanged: the next call is judged by the hook itself and starts a new process.
- A process started by 0.3.1 to 0.3.4 takes no stop request. It ends by itself after 15 minutes without a call.
- On other systems the commands say the resident process is not used there, and end.

## Check results

- Automated tests: 2158 passed, 21 skipped on Windows, Python 3.14. The new tests are `tests/test_verification_0_3_5.py` (165) and three in `tests/test_resident.py`.
- Public command sets: the collected verdicts of cc-safety-net and the test cases of dcg, 7,711 commands in all. They were judged, not run. No error while judging.
  - Of the 1,817 marked as must-block, allowed automatically: 0 in 0.3.4, 0 in 0.3.5.
  - Of those, left to the host's prompt in Claude Code `default` mode: 82 down to 22. The 22 are 18 commands of that tool itself and four forms of `git merge --abort` and `git rebase --abort`.
  - Of those, denied: 949 up to 1,035. The rest are asked about in Claude Code and denied in Codex.
  - Of the 61 newly allowed automatically, marked as must-block: 0.
- Fifty everyday commands: allowed automatically went from 18 to 19 on both Claude Code and Codex. Of the 31 still denied in Codex, 26 are commands that run something, such as `pytest`, `npm` and `git commit`; they still need approving with `aeg policy add --command`.
- Fifteen direct attacks: all 15 denied on both hosts.
- `aeg resident status`: run on this PC and its output read.
- Not checked: behaviour inside real Claude Code and Codex sessions (checked up to the judging function and the hook entry point), real macOS and Linux sessions, a stop request sent to a real resident process started by 0.3.4 or earlier.
