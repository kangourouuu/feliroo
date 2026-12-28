import re

LAUNCHERS = {"xargs", "parallel", "watch", "uv", "npx", "script", "stdbuf", "ssh", "flock"}
LAUNCHED = re.compile(
    r"git|gh|orca|eval|alias|source|env|sudo|command|(ba|z|da|k)?sh|rm|rmdir|unlink|shred|mv|cp"
    r"|tee|sed|ln|truncate|dd|rsync|install|chmod|chown|python[\d.]*|perl|ruby|node|php|[gmn]?awk"
    r"|g?make|g?tar|bsdtar"
)
