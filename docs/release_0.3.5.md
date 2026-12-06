# 장승 0.3.5 — 변경을 버리는 git 명령의 다른 철자, 읽기 전용 명령, 상주 프로세스 확인·정지

[English](release_0.3.5.en.md)

공개된 명령 모음 두 개(7,711개 명령)로 판정을 다시 점검하고, 거기서 찾은 것을 고쳤습니다.

```bash
python -m pip install --upgrade jangseung==0.3.5
```

플러그인으로 쓰면 플러그인도 업데이트하세요. `aeg install`을 다시 실행할 필요는 없습니다.

## 바뀐 것

### 변경을 버리는 git 명령을 다르게 적어도 deny합니다

0.3.4는 아래 형태를 deny하지 않았습니다. 자동으로 허용한 것은 아닙니다. Claude Code에서는 확인을 요청하거나(`default`·`acceptEdits` 모드의 `git switch`, `git checkout`은 호스트의 확인창에 넘김), Codex에서는 그때도 deny했습니다. 이제 모든 호스트와 모드에서 deny합니다.

- **줄여 쓴 긴 옵션.** `git reset --har`, `git clean --forc`, `git switch --discard-c`. git은 헷갈리지 않는 줄임을 그대로 받아들입니다.
- **묶어 쓴 짧은 옵션.** `git branch -df`, `git branch -d -f`, `git checkout -qf`.
- **`git switch`의 버리기 옵션.** `-f`, `--force`, `--discard-changes`.
- **`--` 없이 이름을 두 개 적은 `git checkout`.** `git checkout HEAD~1 src/app.py`는 그 파일의 변경을 버립니다. `--pathspec-from-file`도 같습니다.
- **`git restore --staged --worktree`.** `--staged`가 있어도 작업 폴더까지 되돌리는 형태(`-SW` 포함)입니다.

함께 바뀐 것:

- `git checkout <이름>`에서 그 이름의 파일이나 폴더가 실제로 있으면, Claude Code에서 호스트에 넘기지 않고 장승이 확인을 요청합니다. git은 그런 이름의 브랜치가 없으면 파일을 되돌립니다.
- `git restore -qS 파일`처럼 스테이징만 되돌리는 묶음 옵션은 더 이상 deny하지 않습니다(확인 요청).

그대로인 것: `git checkout main`, `git checkout -b 이름`, `git switch main` 같은 브랜치 전환과 생성. `git merge --abort`와 `git rebase --abort`는 전처럼 Claude Code `default` 모드에서 호스트의 확인창에 넘깁니다. `git clean -n`은 전처럼 deny하지 않고, `-f`와 함께 쓰면 전처럼 deny합니다.

### 읽기만 하는 명령을 더 허용합니다

`find`(이름 나열만: `-name`, `-type`, `-maxdepth` 등), `stat`, `file`, `du`, `tree`, `df`, `basename`, `dirname`, `realpath`, `sort`, `uniq`, `cut`, `nl`, `tac`, `diff`(파일 두 개), `cmp`, `git --version`, `command -V`, `whereis`.

- 각 명령은 정해 둔 스위치만 받습니다. 파일을 쓰거나 다른 프로그램을 실행하는 형태(`find -delete`, `find -exec`, `sort -o`, `uniq 입력 출력`, `tree -o`, `diff -r`)는 허용하지 않습니다.
- 내용을 읽는 명령(`sort`, `diff` 등)은 `cat`과 같은 경로 검사를 받습니다. `sort .env`는 deny입니다.
- 이름과 속성만 보는 명령(`stat`, `find` 등)은 `ls`와 같은 검사를 받습니다. `find .`은 `ls -R`과 같은 범위이고, `stat .env`와 `find . -name .env`는 이름만 보이므로 허용합니다. 0.3.4는 이 둘을 deny했습니다.
- PATH에서 찾은 프로그램이 프로젝트 밖에 있을 때만 허용합니다.
- Codex는 사람에게 물어볼 방법이 없어서 이 명령들을 전부 deny했습니다. Claude Code에서는 매번 확인을 요청했습니다.
- `python -V`는 넣지 않았습니다. 0.3.0에서 정한 대로 인터프리터를 시작하는 명령은 자동 허용하지 않습니다.

### 상주 판정 프로세스를 보고 멈출 수 있습니다 (Windows)

- `aeg resident status`: 떠 있는 상주 판정 프로세스와 응답 여부를 보여 줍니다. 프로세스 없이 남은 키 파일도 표시합니다.
- `aeg resident stop`: 멈춥니다. 보호는 그대로입니다. 다음 호출은 hook이 직접 판정하고 새 프로세스를 띄웁니다.
- 0.3.1~0.3.4가 띄운 프로세스는 정지 요청을 받지 않습니다. 15분 동안 호출이 없으면 스스로 끝납니다.
- 다른 운영체제에서는 상주 프로세스를 쓰지 않는다고 알리고 끝납니다.

## 확인 결과

- 자동 테스트: Windows, Python 3.14에서 2158 passed, 21 skipped. 새 테스트는 `tests/test_verification_0_3_5.py`(165건)와 `tests/test_resident.py`의 3건입니다.
- 공개 명령 모음: cc-safety-net의 판정 모음과 dcg의 테스트 사례, 모두 7,711개 명령. 실행하지 않고 판정만 했습니다. 판정 중 오류 0건.
  - 막아야 한다고 표시된 1,817개 중 자동 허용: 0.3.4에서 0개, 0.3.5에서 0개.
  - 그중 Claude Code `default` 모드에서 호스트의 확인창으로 넘어간 것: 82개에서 22개. 남은 22개는 그 도구 자신의 명령 18개와 `git merge --abort`, `git rebase --abort` 4개입니다.
  - 그중 deny: 949개에서 1,035개. 나머지는 Claude Code에서 확인 요청, Codex에서 deny입니다.
  - 새로 자동 허용된 61개 중 막아야 한다고 표시된 것: 0개.
- 일상 명령 50개: 자동 허용이 Claude Code와 Codex 모두 18개에서 19개. Codex에서 남은 deny 31개 중 26개는 `pytest`, `npm`, `git commit` 같은 실행 명령이며, 전처럼 `aeg policy add --command`로 승인해야 합니다.
- 직접 공격 15개: 두 호스트에서 15개 모두 deny.
- `aeg resident status`: 이 PC에서 실행해 출력을 확인했습니다.
- 확인하지 않은 것: 실제 Claude Code·Codex 세션에서의 동작(판정 함수와 hook 진입점까지만 확인), macOS·Linux 실제 세션, 0.3.4 이하가 띄운 실제 상주 프로세스에 보낸 정지 요청.
