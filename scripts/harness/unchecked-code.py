from pathlib import PurePosixPath

CODE_DIR = ("scripts", "backend")
SQL_DIR = PurePosixPath("backend/db")
SKIPPED_FOLDERS = {"site-packages", "node_modules", "__pycache__", "CVS"}
UNCHECKED_SUFFIXES = (
    ".pyi",
    ".pyw",
    ".ipynb",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".mts",
    ".cts",
    ".vue",
    ".svelte",
    ".sh",
    ".bash",
    ".ps1",
    ".bat",
    ".cmd",
)


def is_checked_python(name: str) -> bool:
    *folders, file_name = name.split("/")
    return (
        bool(folders)
        and folders[0] in CODE_DIR
        and file_name.endswith(".py")
        and not any(part.startswith(".") for part in (*folders, file_name))
        and SKIPPED_FOLDERS.isdisjoint(folders)
    )


def is_checked_sql(name: str) -> bool:
    return PurePosixPath(name).parent == SQL_DIR and name.endswith(".sql")


def find_unchecked_code(names: list[str]) -> list[str]:
    return [
        name
        for name in names
        if name.lower().endswith(UNCHECKED_SUFFIXES)
        or (name.lower().endswith(".py") and not is_checked_python(name))
        or (name.lower().endswith(".sql") and not is_checked_sql(name))
    ]


def report_unchecked_code(names: list[str]) -> bool:
    unchecked = find_unchecked_code(names)
    result = "FAIL" if unchecked else "pass"
    print(f"unchecked-code: {result if names else 'not applicable'}")
    for name in unchecked:
        print(f"{name}: no check covers this code; extend the gate first")
    return not unchecked
