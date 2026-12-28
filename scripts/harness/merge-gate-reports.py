def is_closed(entry: dict) -> bool:
    if entry.get("event") == "stop":
        return bool(str(entry.get("reason") or "").strip())
    return entry.get("event") == "finish" and entry.get("report") == "ok"


def open_value(entry: dict) -> object:
    return "stopped without a reason" if entry.get("event") == "stop" else entry.get("report")


def check_latest_records(run_log: list[dict], dispatches: set) -> tuple[bool, str]:
    latest = {entry.get("dispatch"): entry for entry in run_log}
    wrong = {key: open_value(latest[key]) for key in dispatches if not is_closed(latest[key])}
    return not wrong, f"report is not ok: {wrong}" if wrong else f"{len(dispatches)} dispatches ok"
