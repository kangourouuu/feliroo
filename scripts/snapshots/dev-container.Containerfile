FROM python:3.14-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates gh git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-snapshots.txt /tmp/requirements-snapshots.txt
RUN python3 -m pip install --no-cache-dir --require-hashes -r /tmp/requirements-snapshots.txt \
    && rm -f /tmp/requirements-snapshots.txt

RUN useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin snapshot-fetch

COPY scripts/snapshots/dev-container-run.py /usr/local/bin/dev-container-run.py

ENTRYPOINT ["python3", "/usr/local/bin/dev-container-run.py"]
