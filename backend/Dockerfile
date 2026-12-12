FROM python:3.12-slim

RUN adduser --disabled-password --gecos "" --home /app --shell /sbin/nologin --uid 10001 appuser
WORKDIR /app

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend /app/backend
# The backend is the source of registered numbers (the agent image no longer carries them).
COPY data /app/data
RUN chown -R appuser:appuser /app
USER appuser

ENV PORT=8000
EXPOSE 8000

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
