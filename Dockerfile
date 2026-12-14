# ---- build: install dependencies into a virtualenv (compilers stay in this stage) ----
FROM python:3.12-slim AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends gcc g++ python3-dev \
    && rm -rf /var/lib/apt/lists/*
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock

# ---- runtime ----
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PATH=/opt/venv/bin:$PATH
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN adduser --disabled-password --gecos "" --home /app --shell /sbin/nologin --uid 10001 appuser
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY src ./src
COPY connectors ./connectors
# Profiles are data the worker reads at start; real transfer numbers come from the environment, never from these files.
COPY profiles ./profiles
# No data/ here: in production registered numbers come from the backend (API_BASE_URL).
RUN chown -R appuser:appuser /app
USER appuser
RUN python src/agent.py download-files
CMD ["python", "src/agent.py", "start"]
