WAIVERS: dict[tuple[int, str], str] = {
    (83, "ctx_063665bb287a"): (
        "finish recorded report missing: the report was never saved at finish"
    ),
    (83, "ctx_cb99ab085f5f"): (
        "finish recorded report missing: the report was never saved at finish; "
        "the dispatch has no PR number"
    ),
    (83, "ctx_e3bf3cc9ba13"): (
        "finish recorded report missing: the report was in a different folder "
        "from the worktree recorded at dispatch"
    ),
}


def is_closed(entry: dict) -> bool:
    if entry.get("event") == "stop":
        return bool(str(entry.get("reason") or "").strip())
    return entry.get("event") == "finish" and entry.get("report") == "ok"


def open_value(entry: dict) -> object:
    return "stopped without a reason" if entry.get("event") == "stop" else entry.get("report")


def is_waived(number: int, dispatch: str) -> bool:
    return bool(WAIVERS.get((number, dispatch), "").strip())


def check_latest_records(run_log: list[dict], dispatches: set, number: int) -> tuple[bool, str]:
    latest = {entry.get("dispatch"): entry for entry in run_log}
    wrong = {
        key: open_value(latest[key])
        for key in dispatches
        if not is_closed(latest[key]) and not is_waived(number, key)
    }
    return not wrong, f"report is not ok: {wrong}" if wrong else f"{len(dispatches)} dispatches ok"
