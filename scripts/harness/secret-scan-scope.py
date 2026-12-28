BASELINE = ".secrets.baseline"
EXCLUDED_PREFIX = "data/snapshots/"


def files_to_scan_for_secrets(names: list[str]) -> list[str]:
    return [name for name in names if name != BASELINE and not name.startswith(EXCLUDED_PREFIX)]
