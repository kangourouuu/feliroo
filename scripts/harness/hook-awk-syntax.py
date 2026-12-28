import re

SYSTEM_CALL = re.compile(r"\bsystem\s*\(")
SIMPLE_REGEX = re.compile(r"""((?:^|[{};(,~!&|\n])[ \t]*)/[^/\s"'#;{}]*/""")


def awk_runs_command(text: str) -> bool:
    if SYSTEM_CALL.search(text):
        return True
    remaining = SIMPLE_REGEX.sub(r"\1", text).replace("||", "")
    return "|" in remaining
