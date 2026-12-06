"""Command-position risk rules shared by the Bash and PowerShell judgments.

These helpers only read command text and never execute anything. A finding here
can deny a command; finding nothing never allows one. Automatic allow requires
a positive read/file-operation grammar or the separate project approval policy.
"""

from __future__ import annotations

import binascii
from collections.abc import Iterable, Iterator, Sequence
from jangseung.records import dataclass
import re

from jangseung.classify import PathPolicy, is_secret_path

GUARD_SELF_DISABLE_REASON = "dangerous_bash_guard_self_disable"
BASH_TRAILING_ESCAPE_REASON = "bash_version_dependent_trailing_escape"
MAX_NESTED_SHELL_DEPTH = 4

_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_EXECUTABLE_SUFFIXES = (".exe", ".cmd", ".bat", ".com")
_OPERATORS = (
    "&>>", "<<<", "<<-", "&&", "||", ";;", "|&", "&>", ">>", ">|", ">&", "<<", "<&",
    ";", "|", "&", "(", ")", "<", ">",
)
_WRITE_REDIRECTS = frozenset({"&>>", "&>", ">>", ">|", ">&", ">"})
_HEREDOCS = frozenset({"<<", "<<-"})

_DANGEROUS_COMMANDS = frozenset(
    {
        "curl", "wget", "env", "printenv", "chmod", "chown", "sudo", "doas", "su", "runas",
        "scp", "sftp", "ftp", "rsync", "ssh", "nc", "ncat", "netcat", "socat", "telnet",
    }
)
_WRAPPER_COMMANDS = frozenset(
    {"command", "builtin", "exec", "nohup", "time", "nice", "ionice", "stdbuf", "timeout", "setsid", "busybox"}
)
_POSIX_SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "ash", "fish"})
_FIND_EXEC_FLAGS = frozenset({"-exec", "-execdir", "-ok", "-okdir"})
_PUBLISH_SUBCOMMANDS = {
    "npm": frozenset({"publish", "unpublish"}),
    "pnpm": frozenset({"publish"}),
    "yarn": frozenset({"publish"}),
    "bun": frozenset({"publish"}),
    "cargo": frozenset({"publish"}),
    "poetry": frozenset({"publish"}),
    "uv": frozenset({"publish"}),
    "twine": frozenset({"upload"}),
    "gem": frozenset({"push"}),
    "docker": frozenset({"push"}),
    "podman": frozenset({"push"}),
    "kubectl": frozenset({"apply", "create", "delete", "replace", "patch", "scale", "rollout", "edit", "drain"}),
    "helm": frozenset({"install", "upgrade", "uninstall", "delete", "rollback"}),
    "terraform": frozenset({"apply", "destroy", "import"}),
    "tofu": frozenset({"apply", "destroy", "import"}),
    "pulumi": frozenset({"up", "destroy"}),
}
_PUBLISH_SEQUENCES = {
    "gh": (
        ("release", "create"), ("release", "delete"), ("release", "upload"), ("release", "edit"),
        ("pr", "merge"), ("repo", "delete"), ("repo", "archive"),
    ),
    "dotnet": (("nuget", "push"),),
}
# Destruction no project file can undo: it lands on an account, a database or the
# machine. A person who needs one of these runs it, or approves its prefix with
# ``aeg policy add --command``. Finding nothing here leaves the command where it
# was, with the person asked, so each rule prefers missing to stopping ordinary work.
_REMOTE_RESOURCE_CLIS = frozenset(
    {
        "aws", "gcloud", "gsutil", "bq", "az", "doctl", "flyctl", "fly", "heroku", "vercel", "netlify",
        "firebase", "supabase", "railway", "wrangler", "oci", "ibmcloud", "linode-cli", "scw", "hcloud",
    }
)
# How many leading words name the command (``aws <service> <operation>``). Words
# after them are resource names, which may be spelled ``delete-me``.
_REMOTE_COMMAND_WORDS = {"aws": 2, "gsutil": 2, "bq": 2, "gcloud": 5, "az": 5}
_REMOTE_DEFAULT_COMMAND_WORDS = 3
_REMOTE_DESTROY_WORDS = frozenset(
    {"delete", "destroy", "terminate", "remove", "rm", "rb", "purge", "drop", "del", "erase", "nuke"}
)
# ``aws`` and a few others spell an operation as one hyphenated word.
_HYPHEN_OPERATION_CLIS = frozenset({"aws", "az", "doctl", "oci"})
_DESTROY_OPERATION_PREFIXES = (
    "delete-", "destroy-", "terminate-", "remove-", "purge-", "deregister-", "batch-delete-",
)
_REMOTE_DESTROY_NAMESPACED = (":delete", ":destroy", ":remove", ":purge")
_REMOTE_DESTROY_FLAGS = frozenset({"--delete", "--delete-all", "--force-delete", "--purge", "--delete-destination"})
# Options known to take no value. Any other option is taken to have one, so the
# word after it is not read as a command word: ``aws s3 ls --profile rm`` is a
# listing, and ``aws ec2 --region r terminate-instances`` still names its operation.
_REMOTE_FLAGS_WITHOUT_VALUE = frozenset(
    {
        "--debug", "--no-verify-ssl", "--no-paginate", "--no-sign-request", "--no-cli-pager", "--no-color",
        "--quiet", "-q", "--verbose", "-v", "--yes", "-y", "--force", "-f", "-m", "--json", "--trace",
        "--only-show-errors", "--no-wait", "--recursive", "-r", "--headless", "--non-interactive", "--no-prompt",
    }
)
_DATABASE_CLIENTS = frozenset(
    {
        "psql", "mysql", "mariadb", "sqlcmd", "mongosh", "mongo", "redis-cli", "valkey-cli",
        "cqlsh", "clickhouse-client", "influx", "cockroach",
    }
)
_KEY_VALUE_CLIENTS = frozenset({"redis-cli", "valkey-cli"})
_DATABASE_DROP_COMMANDS = frozenset({"dropdb", "dropuser"})
# Searched after quoted text is taken out, so a statement that only mentions one of
# these words (``comment on table t is 'do not truncate me'``) is not caught, while
# ``/* x */ drop table t`` and ``explain analyze delete from t`` are.
_SQL_DESTROY = re.compile(
    r"\bdrop\s+(?:database|schema|table|index|view|user|role|keyspace|collection|materialized|function|trigger)\b"
    r"|\btruncate\s+(?:table\s+)?[\w\"`\[]"
    r"|\bdelete\s+from\s+[\w.\"`\[\]]+\s*(?:;|$)",
    re.IGNORECASE,
)
_SQL_QUOTED_TEXT = re.compile(r"'[^']*'")
_PG_RESTORE_VALUE_OPTIONS = frozenset("dfFIjLnNPStTUhp")
_EXT_FILESYSTEM_MAKERS = frozenset({"mke2fs", "mkfs.ext2", "mkfs.ext3", "mkfs.ext4"})
_PARTED_SHOW_WORDS = frozenset(
    {"print", "unit", "free", "list", "all", "devices", "s", "b", "kb", "mb", "gb", "tb", "kib", "mib", "gib",
     "tib", "%", "cyl", "chs", "compact"}
)
_DOCUMENT_STORE_DESTROY = re.compile(r"\bdropdatabase\s*\(|\.drop\s*\(|\bdeletemany\s*\(\s*\{\s*\}", re.IGNORECASE)
_SYSTEM_DESTROY_COMMANDS = frozenset(
    {"mkswap", "blkdiscard", "diskpart", "reboot", "halt", "poweroff"}
)
_POWERSHELL_SYSTEM_DESTROY = frozenset(
    {"format-volume", "clear-disk", "remove-partition", "initialize-disk", "stop-computer", "restart-computer"}
)
# For each partition tool, the options that only show. A call is a listing when
# it has at least one of them and no other option.
_PARTITION_SHOW_OPTIONS = {
    "fdisk": frozenset({"-l", "--list", "-s", "--getsz", "-x", "--list-details", "-v", "--version", "-h", "--help"}),
    "sfdisk": frozenset(
        {"-l", "--list", "-d", "--dump", "-j", "--json", "-s", "--show-size", "-g", "--show-geometry",
         "-v", "--verify", "-f", "--list-free"}
    ),
    "gdisk": frozenset({"-l"}),
    "sgdisk": frozenset({"-p", "--print", "-i", "--info", "-v", "--verify", "-d", "--display-alignment"}),
    "parted": frozenset({"-l", "--list", "-v", "--version", "-h", "--help"}),
}
# Read with the case kept: ``sgdisk -d`` deletes and ``-D`` displays, ``sfdisk -d`` dumps.
_PARTITION_CASE_SENSITIVE_SHOW = {
    "sgdisk": frozenset(
        {"-p", "--print", "-i", "--info", "-v", "--verify", "-D", "--display-alignment", "-L", "--list-types",
         "-V", "--version", "-?", "--help"}
    ),
    "sfdisk": frozenset(
        {"-l", "--list", "-d", "--dump", "-J", "--json", "-s", "--show-size", "-g", "--show-geometry",
         "-V", "--verify", "-F", "--list-free", "-v", "--version", "-h", "--help"}
    ),
}
_PARTED_SCRIPT_OPTIONS = frozenset({"-s", "--script", "-m", "--machine"})
_WIPEFS_ERASE_OPTIONS = frozenset({"-a", "--all", "-o", "--offset"})
_DISKUTIL_DESTROY_PREFIXES = ("erase", "partition", "reformat", "zero", "random", "secureerase", "delete")
_SYSTEMCTL_POWER = frozenset({"poweroff", "reboot", "halt", "kexec"})
_DRIVE_LETTER = re.compile(r"[A-Za-z]:\\?")
_KILL_EVERYTHING_TARGETS = frozenset({"-1", "1"})
# Commands that only ever treat ``deploy`` as a path or as text.
_DEPLOY_INERT_COMMANDS = frozenset(
    {
        "ls", "cd", "cat", "git", "grep", "rg", "mkdir", "touch", "echo", "find", "head", "tail", "sed",
        "awk", "wc", "cp", "mv", "stat", "file", "tree", "code", "vim", "nano", "less", "more", "test",
        "pip", "pip3",
    }
)
_GIT_GLOBAL_VALUE_OPTIONS = frozenset({"-c", "-C", "--git-dir", "--work-tree", "--namespace", "--config-env"})
_GUARD_MODULES = frozenset(
    {
        "jangseung", "jangseung.__main__", "jangseung.cli", "jangseung.cli.__main__", "jangseung.cli.main",
        "jangseung.cli.entry", "src", "src.cli", "src.cli.__main__",
    }
)
_PYTHON_INTERPRETER = re.compile(r"python[\d.]*|pythonw|py|pypy[\d.]*")
_PYTHON_MODULE_FLAG = re.compile(r"-[bBdEhiIOPqsSuvVx]*m(.*)")
_PYTHON_VALUE_OPTIONS = frozenset({"-W", "-X", "--check-hash-based-pycs"})
_TOOL_RUNNERS = frozenset({"uv", "pipx", "poetry", "pdm", "hatch"})
# ``policy`` is here because it widens what agents may do; only a person runs it.
_GUARD_COMMANDS = frozenset({"uninstall", "install", "repair-hooks", "policy", "allow-once", "archive-hooks"})

_POWERSHELL_DYNAMIC = frozenset({"invoke-expression", "iex"})
_POWERSHELL_NETWORK = frozenset({"invoke-webrequest", "iwr", "invoke-restmethod", "irm", "start-bitstransfer"})
_POWERSHELL_PROCESS = frozenset(
    {"start-process", "saps", "start", "invoke-command", "icm", "set-executionpolicy", "add-type"}
)
_POWERSHELL_RECURSIVE_DELETE = frozenset({"remove-item", "ri", "rm", "rmdir", "rd", "del", "erase"})
_POWERSHELL_SHELLS = frozenset({"powershell", "pwsh"})
_POWERSHELL_ENCODED_FLAG = "encodedcommand"
_INLINE_CODE_INTERPRETER = re.compile(r"python[\d.]*|pythonw|py|node|deno|bun|perl|ruby|php|lua")
_INLINE_CODE_FLAGS = frozenset({"-c", "-e", "-p", "-r", "-pe", "-ne", "--eval", "--print"})
_INLINE_CODE_SEPARATORS = re.compile(r"[\s'\"`(),;=+\[\]{}<>|&]+")
# Words that only count as a secret reference inside a path, never as bare text.
_BARE_SECRET_WORDS = frozenset({"secret", "secrets", "credentials"})
_BASE64_LITERAL = re.compile(r"[A-Za-z0-9+/_-]{4,512}={0,2}")
_HEX_LITERAL = re.compile(r"(?:[0-9A-Fa-f]{2}){2,256}")


@dataclass(frozen=True)
class BashWord:
    value: str
    dynamic: bool = False


@dataclass(frozen=True)
class BashScan:
    """Simple commands and file redirects of one Bash command string.

    ``dynamic`` means substitution or expansion was seen, so the words are a
    lower bound of what will really run. ``error`` means quoting was unbalanced.
    """

    segments: tuple[tuple[BashWord, ...], ...]
    write_redirects: tuple[BashWord, ...]
    dynamic: bool
    error: str | None = None
    # For each write redirect, how many segments had already finished before it.
    redirect_positions: tuple[int, ...] = ()

    def argvs(self) -> tuple[tuple[str, ...], ...]:
        return tuple(tuple(word.value for word in segment) for segment in self.segments)


def scan_bash_command(command: str) -> BashScan:
    try:
        return _BashScanner(command).scan()
    except ValueError as exc:
        return BashScan((), (), True, str(exc))


class _BashScanner:
    def __init__(self, command: str) -> None:
        self.command = command
        self.index = 0
        self.buffer: list[str] = []
        self.in_word = False
        self.word_dynamic = False
        self.words: list[BashWord] = []
        self.segments: list[tuple[BashWord, ...]] = []
        self.redirects: list[BashWord] = []
        self.redirect_positions: list[int] = []
        self.dynamic = False
        self.pending: str | None = None
        self.heredocs: list[tuple[str, bool]] = []

    def scan(self) -> BashScan:
        command = self.command
        while self.index < len(command):
            char = command[self.index]
            if char == "\\":
                self._backslash()
            elif char == "'":
                self._single_quote()
            elif char == '"':
                self._double_quote()
            elif char in " \t\r":
                self._flush_word()
                self.index += 1
            elif char == "\n":
                self._end_segment()
                self.index = self._skip_heredocs(self.index + 1)
            elif char == "#" and not self.in_word:
                newline = command.find("\n", self.index)
                self.index = len(command) if newline == -1 else newline
            elif command.startswith("$(", self.index):
                self.dynamic = True
                self._end_segment()
                self.index += 2
            elif char == "`":
                self.dynamic = True
                self._end_segment()
                self.index += 1
            elif char == "$":
                self.dynamic = True
                self.word_dynamic = True
                self.in_word = True
                self.buffer.append(char)
                self.index += 1
            elif not self._operator():
                self.in_word = True
                self.buffer.append(char)
                self.index += 1
        self._end_segment()
        return BashScan(
            tuple(self.segments),
            tuple(self.redirects),
            self.dynamic,
            redirect_positions=tuple(self.redirect_positions),
        )

    def _backslash(self) -> None:
        following = self.command[self.index + 1 : self.index + 2]
        if not following:
            # Bash 3.2 drops this byte at EOF; Bash 5.3 retains it. It can
            # change an executable, subcommand or protected target, so neither
            # interpretation is a portable basis for permission.
            raise ValueError(BASH_TRAILING_ESCAPE_REASON)
        self.index += 2
        if following != "\n":
            self.in_word = True
            self.buffer.append(following or "\\")

    def _single_quote(self) -> None:
        end = self.command.find("'", self.index + 1)
        if end == -1:
            raise ValueError("unterminated_single_quote")
        self.in_word = True
        self.buffer.append(self.command[self.index + 1 : end])
        self.index = end + 1

    def _double_quote(self) -> None:
        command = self.command
        index = self.index + 1
        self.in_word = True
        while index < len(command):
            char = command[index]
            if char == '"':
                self.index = index + 1
                return
            if char == "\\" and index + 1 < len(command):
                following = command[index + 1]
                if following in '"$`\\':
                    self.buffer.append(following)
                elif following != "\n":
                    self.buffer.append(char + following)
                index += 2
                continue
            if char in "$`":
                self.dynamic = True
                self.word_dynamic = True
            self.buffer.append(char)
            index += 1
        raise ValueError("unterminated_double_quote")

    def _operator(self) -> bool:
        for operator in _OPERATORS:
            if not self.command.startswith(operator, self.index):
                continue
            self.index += len(operator)
            if operator[0] in "<>" and self.in_word and "".join(self.buffer).isdigit():
                # A file descriptor number belongs to the redirect, not the command.
                self.buffer.clear()
                self.in_word = False
                self.word_dynamic = False
            self._flush_word()
            if operator == "(" and self.pending in {"read", "write"}:
                self.dynamic = True
                self.pending = None
            elif operator in _WRITE_REDIRECTS:
                self.pending = "write"
            elif operator in _HEREDOCS:
                self.pending = "strip_heredoc" if operator == "<<-" else "heredoc"
            elif operator == "<":
                self.pending = "read"
            elif operator in {"<<<", "<&"}:
                self.pending = "skip"
            else:
                self._end_segment()
            return True
        return False

    def _flush_word(self) -> None:
        if not self.in_word:
            return
        word = BashWord("".join(self.buffer), self.word_dynamic)
        self.buffer.clear()
        self.in_word = False
        self.word_dynamic = False
        pending, self.pending = self.pending, None
        if pending == "write":
            if not (word.value.isdigit() or word.value == "-"):
                self.redirects.append(word)
                self.redirect_positions.append(len(self.segments))
        elif pending in {"heredoc", "strip_heredoc"}:
            self.heredocs.append((word.value, pending == "strip_heredoc"))
        elif pending != "skip":
            self.words.append(word)

    def _end_segment(self) -> None:
        self._flush_word()
        self.pending = None
        if self.words:
            self.segments.append(tuple(self.words))
            self.words = []

    def _skip_heredocs(self, index: int) -> int:
        command = self.command
        for delimiter, strip_tabs in self.heredocs:
            while index < len(command):
                newline = command.find("\n", index)
                line = command[index:] if newline == -1 else command[index:newline]
                index = len(command) if newline == -1 else newline + 1
                candidate = line.lstrip("\t") if strip_tabs else line
                if candidate.rstrip("\r") == delimiter:
                    break
        self.heredocs = []
        return index


def nested_shell_payloads(argv: Sequence[str]) -> tuple[str, ...]:
    """Return command text that ``argv`` hands to another POSIX shell."""

    argv = strip_assignments(argv)
    if not argv:
        return ()
    name = command_name(argv[0])
    args = argv[1:]
    if name == "eval":
        return (" ".join(args),) if args else ()
    if name == "cmd":
        for index, arg in enumerate(args):
            if arg.lower() in {"/c", "/k"}:
                return (" ".join(args[index + 1 :]),)
        return ()
    if name in _POSIX_SHELLS or name in _POWERSHELL_SHELLS:
        for index, arg in enumerate(args):
            if arg == "-c" or (
                arg.startswith("-") and not arg.startswith("--") and name in _POSIX_SHELLS and "c" in arg[1:]
            ) or (name in _POWERSHELL_SHELLS and _is_powershell_abbreviation(arg, "command")):
                return (" ".join(args[index + 1 :]),)
    return ()


def bash_dangerous_reasons(scan: BashScan, *, depth: int = 0) -> tuple[str, ...]:
    reasons = [
        reason
        for argv in scan.argvs()
        for reason in (dangerous_argv_reason(argv, depth=depth),)
        if reason is not None
    ]
    return tuple(dict.fromkeys(reasons))


def dangerous_argv_reason(argv: Sequence[str], *, depth: int = 0) -> str | None:
    """Judge one simple command by the word in command position only."""

    argv = strip_assignments(argv)
    if not argv:
        return None
    if depth > MAX_NESTED_SHELL_DEPTH:
        return "dangerous_bash_nested_shell_too_deep"
    name = command_name(argv[0])
    args = argv[1:]

    if guard_self_disable(argv):
        return GUARD_SELF_DISABLE_REASON
    for payload in nested_shell_payloads(argv):
        reasons = bash_dangerous_reasons(scan_bash_command(payload), depth=depth + 1)
        if reasons:
            return reasons[0]
    if name == "xargs" or name in _WRAPPER_COMMANDS:
        for index in range(len(args)):
            reason = dangerous_argv_reason(args[index:], depth=depth + 1)
            if reason is not None:
                return reason
        return None
    if name == "find":
        return _find_reason(args, depth)
    if name in _DANGEROUS_COMMANDS:
        return f"dangerous_bash_token:{name}"
    if name == "rm" and _rm_recursive_force(args):
        return "dangerous_bash_rm_recursive_force"
    if name == "git":
        return _git_reason(args)
    return (
        _publish_reason(name, args)
        or _destroy_reason(name, args)
        or _deploy_reason(name, args)
    )


def guard_self_disable(argv: Sequence[str]) -> bool:
    """True when a command would remove or rewrite the guard's own state.

    Only what the command line itself starts is read: ``aeg``, a Python interpreter
    running the guard's module or launcher script, or a tool runner in front of
    either. A program that merely receives ``aeg policy`` as arguments is not it.
    """

    argv = strip_assignments(argv)
    if not argv:
        return False
    name = command_name(argv[0])
    args = list(argv[1:])
    positional = [arg.lower() for arg in args if not arg.startswith("-")]
    if name == "aeg":
        return _names_guard_command(args)
    if name in {"pip", "pip3", "pipx", "uv"} and "uninstall" in positional and "jangseung" in positional:
        return True
    if name in _TOOL_RUNNERS and "run" in args:
        return guard_self_disable(args[args.index("run") + 1 :])
    if not _PYTHON_INTERPRETER.fullmatch(name):
        return False
    program = _python_program(args)
    if program is None:
        return False
    kind, target, rest = program
    target = target.lower().rstrip(". ")
    if kind == "module":
        if target in _GUARD_MODULES:
            return _names_guard_command(rest)
        if target == "pip":
            after = [item.lower() for item in rest if not item.startswith("-")]
            return "uninstall" in after and "jangseung" in after
        return False
    return command_name(target) == "aeg" and _names_guard_command(rest)


def _python_program(args: Sequence[str]) -> tuple[str, str, Sequence[str]] | None:
    """What a Python command line runs: a module or a script, and the arguments after it."""

    index = 0
    while index < len(args):
        arg = args[index]
        if arg in _PYTHON_VALUE_OPTIONS:
            index += 2
            continue
        module_flag = _PYTHON_MODULE_FLAG.fullmatch(arg)
        if module_flag is not None:
            # ``-m module``, ``-mmodule`` and clusters such as ``-Im module``.
            rest = list(args[index + 1 :])
            module = module_flag.group(1) or (rest.pop(0) if rest else "")
            if module.lower() == "runpy":
                while rest and rest[0].startswith("-"):
                    rest.pop(0)
                module = rest.pop(0) if rest else ""
            return ("module", module, rest) if module else None
        if arg.startswith("-"):
            if not arg.startswith("--") and "c" in arg[1:]:
                return None  # inline code; its words are judged elsewhere
            index += 1
            continue
        return ("script", arg, args[index + 1 :])
    return None


def _names_guard_command(args: Sequence[str]) -> bool:
    positional = [arg.lower() for arg in args if not arg.startswith("-")]
    return any(item in _GUARD_COMMANDS for item in positional[:2])


def powershell_dangerous_reasons(argvs: Iterable[Sequence[str]], *, depth: int = 0) -> tuple[str, ...]:
    reasons = [
        reason
        for argv in argvs
        for reason in (_powershell_argv_reason(argv, depth=depth),)
        if reason is not None
    ]
    return tuple(dict.fromkeys(reasons))


def _powershell_argv_reason(argv: Sequence[str], *, depth: int) -> str | None:
    if not argv:
        return None
    name = command_name(argv[0])
    args = list(argv[1:])
    if name in _POWERSHELL_DYNAMIC:
        return "dangerous_powershell_dynamic_code"
    if name in _POWERSHELL_NETWORK:
        return "dangerous_powershell_network"
    if name in _POWERSHELL_PROCESS:
        return "dangerous_powershell_process_control"
    if name in _POWERSHELL_SHELLS and any(_is_powershell_abbreviation(arg, _POWERSHELL_ENCODED_FLAG) for arg in args):
        return "dangerous_powershell_dynamic_code"
    if name in _POWERSHELL_RECURSIVE_DELETE and _powershell_recursive_force(args):
        return "dangerous_bash_rm_recursive_force"
    if any(arg.lower().startswith("env:") for arg in args):
        return "dangerous_bash_token:env"
    return dangerous_argv_reason(argv, depth=depth)


def secret_references(tokens: Iterable[str], *, policy: PathPolicy | None = None) -> tuple[str, ...]:
    """Return literal arguments that name a secret path.

    Text containing whitespace is a message or a script, not a path, and a bare
    word such as ``secret`` is far more often a search term than a file.
    """

    found: list[str] = []
    for token in tokens:
        if not token or any(char.isspace() for char in token):
            continue
        for candidate in _reference_candidates(token):
            if candidate.casefold() in _BARE_SECRET_WORDS:
                continue
            if is_secret_path(candidate, policy) or any(
                is_secret_path(decoded, policy) for decoded in _decoded_literals(candidate)
            ):
                found.append(candidate)
                break
    return tuple(dict.fromkeys(found))


_MAX_BRACE_EXPANSIONS = 64
_MAX_BRACE_WORD_LENGTH = 2048


def brace_expansions(word: str) -> tuple[str, ...]:
    """What a POSIX shell makes of ``.en{v,x}``: each comma alternative, in place.

    Empty when the word has no comma list. Sequences such as ``{a..z}`` are not
    expanded, and past the limits the list is cut or left out: both leave the
    command to the person asked, as before.
    """

    if len(word) > _MAX_BRACE_WORD_LENGTH or "," not in word:
        return ()
    results: list[str] = []
    pending = [word]
    while pending and len(results) + len(pending) <= _MAX_BRACE_EXPANSIONS:
        current = pending.pop()
        span = _first_comma_brace(current)
        if span is None:
            results.append(current)
            continue
        start, end, alternatives = span
        pending.extend(current[:start] + alternative + current[end + 1 :] for alternative in alternatives)
    return tuple(dict.fromkeys(results)) if results != [word] else ()


def _first_comma_brace(word: str) -> tuple[int, int, list[str]] | None:
    """The first brace group to close that holds a comma, found in one pass."""

    open_groups: list[tuple[int, list[int]]] = []
    for index, char in enumerate(word):
        if char == "{":
            open_groups.append((index, []))
        elif char == "," and open_groups:
            open_groups[-1][1].append(index)
        elif char == "}" and open_groups:
            start, commas = open_groups.pop()
            if commas:
                bounds = [start, *commas, index]
                return start, index, [word[left + 1 : right] for left, right in zip(bounds, bounds[1:])]
    return None


def _decoded_literals(token: str) -> Iterator[str]:
    """A whole word that is base64 or hex for a file name, as ``$(echo LmVudg== | base64 -d)`` hides one.

    Only a complete literal is decoded. A name put together while the command runs
    (``chr(46) + 'env'``, split fragments) cannot be read from the text and is left
    to the person asked about the command.
    """

    raw: list[bytes] = []
    if _HEX_LITERAL.fullmatch(token):
        raw.append(bytes.fromhex(token))
    if _BASE64_LITERAL.fullmatch(token):
        body = token.rstrip("=").replace("-", "+").replace("_", "/")
        if len(body) % 4 != 1:
            try:
                raw.append(binascii.a2b_base64(body + "=" * (-len(body) % 4)))
            except (binascii.Error, ValueError):
                pass
    for data in raw:
        try:
            text = data.decode("utf-8").strip()
        except UnicodeDecodeError:
            continue
        if text and text.isprintable() and not any(char.isspace() for char in text):
            yield text


def inline_code_words(argv: Sequence[str]) -> tuple[str, ...]:
    """Split ``python -c`` style source so a file name inside it can be recognized."""

    argv = strip_assignments(argv)
    if not argv or not _INLINE_CODE_INTERPRETER.fullmatch(command_name(argv[0])):
        return ()
    words: list[str] = []
    for index, arg in enumerate(argv[1:-1], start=1):
        if arg in _INLINE_CODE_FLAGS:
            words.extend(piece for piece in _INLINE_CODE_SEPARATORS.split(argv[index + 1]) if piece)
    return tuple(words)


def bash_words(scan: BashScan, *, depth: int = 0) -> Iterator[str]:
    """Yield literal words of a command, including nested shell payloads."""

    for word in scan.write_redirects:
        yield word.value
    for argv in scan.argvs():
        yield from argv
        yield from inline_code_words(argv)
        if depth < MAX_NESTED_SHELL_DEPTH:
            for payload in nested_shell_payloads(argv):
                yield from bash_words(scan_bash_command(payload), depth=depth + 1)


def strip_assignments(argv: Sequence[str]) -> tuple[str, ...]:
    index = 0
    while index < len(argv) and _ASSIGNMENT.match(argv[index]):
        index += 1
    return tuple(argv[index:])


def command_name(token: str) -> str:
    name = token.replace("\\", "/").rsplit("/", 1)[-1].lower()
    for suffix in _EXECUTABLE_SUFFIXES:
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def _reference_candidates(token: str) -> Iterator[str]:
    yield token
    if "=" in token:
        yield token.split("=", 1)[1]
    if ":" in token:
        yield token.rsplit(":", 1)[1]


def _is_powershell_abbreviation(arg: str, parameter: str) -> bool:
    if not arg.startswith("-") or arg.startswith("--") or len(arg) < 2:
        return False
    return parameter.startswith(arg[1:].lower())


def _powershell_recursive_force(args: Sequence[str]) -> bool:
    lowered = [arg.lower() for arg in args]
    if "/s" in lowered and ("/q" in lowered or "/f" in lowered):
        return True
    recursive = any(_is_powershell_abbreviation(arg, "recurse") for arg in args)
    force = any(_is_powershell_abbreviation(arg, "force") for arg in args)
    return (recursive and force) or _rm_recursive_force(args)


def _rm_recursive_force(args: Sequence[str]) -> bool:
    recursive = False
    force = False
    for flag in args:
        if flag == "--":
            break
        if flag in {"--recursive", "--dir"}:
            recursive = True
        elif flag == "--force":
            force = True
        elif flag.startswith("-") and not flag.startswith("--"):
            recursive = recursive or "r" in flag or "R" in flag
            force = force or "f" in flag
    return recursive and force


def _find_reason(args: Sequence[str], depth: int) -> str | None:
    if "-delete" in args:
        return "dangerous_bash_find_delete"
    for index, arg in enumerate(args):
        if arg in _FIND_EXEC_FLAGS:
            tail = [item for item in args[index + 1 :] if item not in {";", "+"}]
            reason = dangerous_argv_reason(tail, depth=depth + 1)
            if reason is not None:
                return reason
    return None


def git_subcommand(args: Sequence[str]) -> tuple[str | None, tuple[str, ...]]:
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in _GIT_GLOBAL_VALUE_OPTIONS:
            index += 2
        elif arg.startswith("-"):
            index += 1
        else:
            return arg.lower(), tuple(args[index + 1 :])
    return None, ()


def _git_long_option(rest: Sequence[str], name: str) -> bool:
    """``--name`` or any prefix of it: git accepts every unambiguous abbreviation."""

    for arg in rest:
        if arg == "--":
            return False
        if arg.startswith("--"):
            part = arg[2:].partition("=")[0]
            if part and name.startswith(part):
                return True
    return False


def _git_short_flag(rest: Sequence[str], letter: str, value_letters: str = "") -> bool:
    """``-f`` alone or bundled (``-qf``). Letters after one that takes a value are its value."""

    for arg in rest:
        if arg == "--":
            return False
        if arg.startswith("-") and not arg.startswith("--"):
            for char in arg[1:]:
                if char == letter:
                    return True
                if char in value_letters:
                    break
    return False


def _git_reason(args: Sequence[str]) -> str | None:
    subcommand, rest = git_subcommand(args)
    if subcommand is None:
        return None
    positional = [arg for arg in rest if not arg.startswith("-")]
    if subcommand == "push":
        return "dangerous_bash_git_push"
    if subcommand == "reset" and _git_long_option(rest, "hard"):
        return "dangerous_bash_git_reset_hard"
    if subcommand == "clean" and _git_clean_forced(rest):
        return "dangerous_bash_git_clean_force_delete"
    if subcommand == "checkout" and _git_checkout_discards(rest, positional):
        return "dangerous_bash_git_checkout_discard"
    if subcommand == "switch" and (
        _git_short_flag(rest, "f", "cC") or _git_long_option(rest, "force") or _git_long_option(rest, "discard-changes")
    ):
        return "dangerous_bash_git_switch_discard"
    if subcommand == "restore" and _git_restore_discards(rest):
        return "dangerous_bash_git_restore_discard"
    if subcommand == "stash" and positional[:1] in (["drop"], ["clear"]):
        return "dangerous_bash_git_stash_discard"
    if subcommand == "branch" and _git_branch_force_deletes(rest):
        return "dangerous_bash_git_branch_force_delete"
    if subcommand in {"filter-branch", "filter-repo"} or (subcommand == "reflog" and positional[:1] == ["expire"]):
        return "dangerous_bash_git_history_rewrite"
    if subcommand == "update-ref" and "-d" in rest:
        return "dangerous_bash_git_history_rewrite"
    if subcommand == "config" and _git_config_writes(rest, positional):
        return "dangerous_bash_git_config_write"
    return None


def _git_checkout_discards(rest: Sequence[str], positional: Sequence[str]) -> bool:
    """Forms of ``git checkout`` that overwrite uncommitted work.

    ``checkout <ref> <path>`` and ``checkout -f`` do what ``checkout -- <path>``
    does. Creating a branch (``-b``, ``-B``, ``--orphan``) takes a start point as
    its second word and overwrites nothing.
    """

    if "--" in rest or "." in positional:
        return True
    if _git_short_flag(rest, "f", "bBU") or _git_long_option(rest, "force"):
        return True
    if _git_long_option(rest, "pathspec-from-file"):
        return True
    creates_branch = (
        _git_short_flag(rest, "b") or _git_short_flag(rest, "B") or _git_long_option(rest, "orphan")
    )
    return _git_checkout_names(rest) >= 2 and not creates_branch


_GIT_CHECKOUT_OPTION_VALUES = {
    "conflict": frozenset({"merge", "diff3", "zdiff3"}),
    "inter-hunk-context": None,
    "unified": None,
}


def _git_checkout_names(rest: Sequence[str]) -> int:
    """How many words name a branch, commit or path, leaving out a word that is an option's value."""

    count = 0
    index = 0
    while index < len(rest):
        arg = rest[index]
        index += 1
        if arg.startswith("-"):
            following = rest[index] if index < len(rest) else ""
            name = arg[2:] if arg.startswith("--") and "=" not in arg else ""
            for option, values in _GIT_CHECKOUT_OPTION_VALUES.items():
                takes = following in values if values is not None else following.isdigit()
                if (arg == "-U" and option == "unified" or name and option.startswith(name)) and takes:
                    index += 1
                    break
        else:
            count += 1
    return count


def _git_restore_discards(rest: Sequence[str]) -> bool:
    # Only ``--staged`` without ``--worktree`` leaves the working files alone.
    staged = _git_short_flag(rest, "S", "sU") or _git_long_option(rest, "staged")
    worktree = _git_short_flag(rest, "W", "sU") or _git_long_option(rest, "worktree")
    return worktree or not staged


def _git_branch_force_deletes(rest: Sequence[str]) -> bool:
    if _git_short_flag(rest, "D", "u"):
        return True
    deletes = _git_short_flag(rest, "d", "u") or _git_long_option(rest, "delete")
    return deletes and (_git_short_flag(rest, "f", "u") or _git_long_option(rest, "force"))


def _git_clean_forced(args: Sequence[str]) -> bool:
    # A dry run given together with force stays denied: a "-n" can be the pattern of -e.
    return _git_short_flag(args, "f", "e") or _git_long_option(args, "force")


def _git_config_writes(rest: Sequence[str], positional: Sequence[str]) -> bool:
    readers = {"--get", "--get-all", "--get-regexp", "--list", "-l", "--show-origin", "--show-scope"}
    if any(flag in readers for flag in rest):
        return False
    return len(positional) >= 2 or any(
        flag in {"--unset", "--unset-all", "--add", "--replace-all", "--edit", "-e", "--rename-section", "--remove-section"}
        for flag in rest
    )


def _publish_reason(name: str, args: Sequence[str]) -> str | None:
    positional = [arg.lower() for arg in args if not arg.startswith("-")]
    subcommands = _PUBLISH_SUBCOMMANDS.get(name)
    if subcommands is not None and any(item in subcommands for item in positional[:3]):
        return f"dangerous_bash_publish:{name}"
    for sequence in _PUBLISH_SEQUENCES.get(name, ()):
        if tuple(positional[: len(sequence)]) == sequence:
            return f"dangerous_bash_publish:{name}"
    return None


def programs_with_dangerous_subcommands() -> frozenset[str]:
    """Programs that are safe for some subcommands and dangerous for others."""

    return frozenset(
        {
            *_PUBLISH_SUBCOMMANDS, *_PUBLISH_SEQUENCES, *_REMOTE_RESOURCE_CLIS, *_DATABASE_CLIENTS,
            *_DATABASE_DROP_COMMANDS, *_PARTITION_SHOW_OPTIONS, *_DANGEROUS_COMMANDS, *_POSIX_SHELLS,
            *_POWERSHELL_SHELLS, *_WRAPPER_COMMANDS,
            "git", "gh", "mysqladmin", "pg_restore", "mongorestore", "diskutil", "vssadmin", "bcdedit", "shutdown",
            "systemctl", "init", "telinit", "format", "kill", "pkill", "killall", "rm", "find", "xargs", "wipefs",
            "pip", "pip3", "make", "npx", "pnpm", "yarn", "bun",
        }
    )


def _destroy_reason(name: str, args: Sequence[str]) -> str | None:
    """Deletion of remote resources, database contents or the machine's own disks."""

    lowered = [arg.lower() for arg in args]
    if name in _REMOTE_RESOURCE_CLIS:
        return f"dangerous_bash_remote_destroy:{name}" if _remote_destroy(name, lowered) else None
    if _database_destroy(name, args, lowered):
        return f"dangerous_bash_database_destroy:{name}"
    if _system_destroy(name, args, lowered):
        return f"dangerous_bash_system_destroy:{name.split('.', 1)[0]}"
    return None


def _only_asks_for_help(lowered: Sequence[str]) -> bool:
    """A lone ``--help`` or ``--version``. With anything else the program may act first."""

    return len(lowered) == 1 and lowered[0] in {"--help", "--version"}


def _remote_destroy(name: str, lowered: Sequence[str]) -> bool:
    if lowered[-1:] == ["--help"] or (name == "aws" and lowered[-1:] == ["help"]):
        return False
    if any(arg.split("=", 1)[0] in _REMOTE_DESTROY_FLAGS for arg in lowered):
        return True
    words = _command_words(lowered, _REMOTE_COMMAND_WORDS.get(name, _REMOTE_DEFAULT_COMMAND_WORDS))
    if any(word in _REMOTE_DESTROY_WORDS or word.endswith(_REMOTE_DESTROY_NAMESPACED) for word in words):
        return True
    # A word with a dot is a file or resource name (``delete-users.sql``), not an operation.
    return name in _HYPHEN_OPERATION_CLIS and any(
        word.startswith(_DESTROY_OPERATION_PREFIXES) and "." not in word for word in words[1:]
    )


def _command_words(lowered: Sequence[str], limit: int) -> list[str]:
    """The leading words that name the command, without options or their values."""

    words: list[str] = []
    index = 0
    while index < len(lowered) and len(words) < limit:
        arg = lowered[index]
        if not arg.startswith("-"):
            words.append(arg)
        elif "=" not in arg and arg not in _REMOTE_FLAGS_WITHOUT_VALUE:
            index += 1  # Taken to have a value: the next word is not a command word.
        index += 1
    return words


def _database_destroy(name: str, args: Sequence[str], lowered: Sequence[str]) -> bool:
    if name in _DATABASE_DROP_COMMANDS:
        return not _only_asks_for_help(lowered)
    if name == "mysqladmin":
        return "drop" in lowered
    if name == "pg_restore":
        return "--clean" in lowered or any(_pg_restore_cleans(arg) for arg in args)
    if name == "mongorestore":
        return "--drop" in lowered
    if name not in _DATABASE_CLIENTS:
        return False
    if name in _KEY_VALUE_CLIENTS:
        return any(arg in {"flushall", "flushdb"} for arg in lowered)
    # ``-c'drop table t'`` reaches the program as one word with the option letter
    # attached, and ``--command='drop table t'`` with the option name attached.
    texts = [
        *args,
        *(arg[2:] for arg in args if arg.startswith("-") and not arg.startswith("--")),
        *(arg.split("=", 1)[1] for arg in args if arg.startswith("--") and "=" in arg),
    ]
    return any(
        _SQL_DESTROY.search(_SQL_QUOTED_TEXT.sub("''", text)) or _DOCUMENT_STORE_DESTROY.search(text)
        for text in texts
    )


def _pg_restore_cleans(arg: str) -> bool:
    """``-c`` alone or in a bundle (``-cC``, ``-cd app``); not the ``c`` of ``-Fc``."""

    if not arg.startswith("-") or arg.startswith("--"):
        return False
    for letter in arg[1:]:
        if letter == "c":
            return True
        if letter in _PG_RESTORE_VALUE_OPTIONS:
            return False
    return False


def _system_destroy(name: str, args: Sequence[str], lowered: Sequence[str]) -> bool:
    if _only_asks_for_help(lowered):
        return False
    options = [arg for arg in lowered if arg.startswith("-")]
    positional = [arg for arg in lowered if not arg.startswith(("-", "/"))]
    if name in _SYSTEM_DESTROY_COMMANDS:
        return True
    if name in _POWERSHELL_SYSTEM_DESTROY:
        return "-whatif" not in lowered
    if name in {"mkfs", "mke2fs"} or name.startswith(("mkfs.", "mkfs-")):
        # ``-n`` only shows what would be done, for ext file systems. For FAT it is a label.
        return not (name in _EXT_FILESYSTEM_MAKERS and "-n" in args)
    if name == "wipefs":
        return any(
            option.split("=", 1)[0] in _WIPEFS_ERASE_OPTIONS
            or (not option.startswith("--") and set(option[1:]) & {"a", "o"})
            for option in options
        )
    if name in _PARTITION_SHOW_OPTIONS:
        if (
            name == "parted"
            and "print" in positional
            and all(word in _PARTED_SHOW_WORDS for word in positional)
            and all(option in _PARTED_SCRIPT_OPTIONS for option in options)
        ):
            return False
        exact = _PARTITION_CASE_SENSITIVE_SHOW.get(name)
        if exact is not None:
            shown = [arg.split("=", 1)[0] for arg in args if arg.startswith("-")]
            return not (shown and all(option in exact for option in shown))
        allowed = _PARTITION_SHOW_OPTIONS[name]
        return not (options and all(option.split("=", 1)[0] in allowed for option in options))
    if name == "diskutil":
        verbs = positional[1:2] if positional[:1] in (["apfs"], ["cs"], ["corestorage"]) else positional[:1]
        return any(verb.startswith(_DISKUTIL_DESTROY_PREFIXES) for verb in verbs)
    if name == "vssadmin":
        return "delete" in lowered
    if name == "bcdedit":
        return any(arg.startswith("/delete") for arg in lowered)
    if name == "shutdown":
        # ``/a`` aborts on Windows and ``-c`` cancels on Linux, each as the only word.
        # With other words ``-c`` is a Windows comment and the shutdown goes ahead.
        return not (len(lowered) == 1 and lowered[0] in {"/a", "-a", "-c", "/?"})
    if name == "systemctl":
        return any(arg in _SYSTEMCTL_POWER for arg in positional[:1])
    if name in {"init", "telinit"}:
        return tuple(args[:1]) in {("0",), ("6",)}
    if name == "format":
        return any(_DRIVE_LETTER.fullmatch(arg) for arg in args)
    if name == "kill":
        if args[:1] and args[0] in {"-l", "-L", "--list", "--table", "-0"}:
            return False  # A listing, or signal 0, which only asks whether the process exists.
        targets = list(args)
        if targets[:1] in (["-s"], ["-n"]):
            if targets[1:2] == ["0"]:
                return False
            targets = targets[2:]
        elif targets and targets[0].startswith("-") and targets[0] != "--":
            targets = targets[1:]  # The first dash word is the signal, not a process.
        return any(target in _KILL_EVERYTHING_TARGETS for target in targets)
    return False


def _deploy_reason(name: str, args: Sequence[str]) -> str | None:
    if name.split(".", 1)[0] == "deploy" or name.startswith(("deploy-", "deploy_")):
        return "dangerous_bash_deploy"
    if name in _DEPLOY_INERT_COMMANDS:
        return None
    for arg in args:
        lowered = arg.lower()
        if lowered == "deploy" or lowered.endswith(":deploy") or lowered.startswith("deploy:"):
            return "dangerous_bash_deploy"
    return None


__all__ = [
    "BASH_TRAILING_ESCAPE_REASON",
    "GUARD_SELF_DISABLE_REASON",
    "BashScan",
    "BashWord",
    "bash_dangerous_reasons",
    "bash_words",
    "brace_expansions",
    "command_name",
    "dangerous_argv_reason",
    "git_subcommand",
    "guard_self_disable",
    "inline_code_words",
    "nested_shell_payloads",
    "powershell_dangerous_reasons",
    "scan_bash_command",
    "secret_references",
    "strip_assignments",
]
