import urllib.robotparser

RULE_KEYS = frozenset(("allow", "disallow", "crawl-delay", "request-rate"))


def _key_value(line: str) -> tuple[str, str] | None:
    key, sep, value = line.split("#", 1)[0].partition(":")
    return (key.strip().lower(), value.strip()) if sep else None


def _groups(lines: list[str]) -> list[tuple[list[str], list[str]]]:
    groups: list[tuple[list[str], list[str]]] = []
    agents: list[str] = []
    delays: list[str] = []
    state = 0
    for line in lines:
        if (pair := _key_value(line)) is None:
            continue
        key, value = pair
        if key == "user-agent":
            if state == 2:
                groups.append((agents, delays))
                agents, delays = [], []
            agents.append(value)
            state = 1
        elif key in RULE_KEYS and state != 0:
            state = 2
            if key == "crawl-delay":
                delays.append(value)
    if state != 0:
        groups.append((agents, delays))
    return groups


def _applicable_delays(groups: list[tuple[list[str], list[str]]], agent: str) -> list[str]:
    name = agent.lower()
    keys = list(dict.fromkeys(token.lower() for agents, _ in groups for token in agents))
    if name in keys:
        key = name
    else:
        key = next((k for k in keys if k != "*" and k in name), "*")
    return [
        delay
        for agents, delays in groups
        if key in {token.lower() for token in agents}
        for delay in delays
    ]


def crawl_delay_for(lines: list[str], agent: str) -> int:
    delay = 0
    for raw in _applicable_delays(_groups(lines), agent):
        if not raw.isdecimal():
            raise ValueError(f"unusable Crawl-delay value {raw!r}")
        delay = int(raw)
    return delay


def _neutralize_delay(line: str) -> str:
    pair = _key_value(line)
    return "Crawl-delay:" if pair is not None and pair[0] == "crawl-delay" else line


def parse_robots(
    lines: list[str], agent: str, max_delay: float
) -> tuple[urllib.robotparser.RobotFileParser | None, int, str | None]:
    try:
        crawl = crawl_delay_for(lines, agent)
        if crawl > max_delay:
            raise ValueError(f"Crawl-delay of {crawl} seconds is longer than {max_delay:g}")
        parser = urllib.robotparser.RobotFileParser()
        parser.parse([_neutralize_delay(line) for line in lines])
    except ValueError as err:
        return None, 0, str(err)
    return parser, crawl, None
