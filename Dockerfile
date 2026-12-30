FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a

WORKDIR /src
COPY pyproject.toml requirements.txt README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir --require-hashes -r requirements.txt \
    && pip install --no-cache-dir --no-deps --no-build-isolation . \
    && useradd --system --uid 10001 wakegate \
    && install -d -o wakegate /data /data/logs

WORKDIR /data
USER wakegate
VOLUME /data/logs
ENTRYPOINT ["python", "-m", "wakegate"]
