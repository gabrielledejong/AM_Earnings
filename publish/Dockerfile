FROM python:3.13-slim

# Runs as an unprivileged user (uid 1000, as Hugging Face Spaces requires)
RUN useradd -m -u 1000 appuser
WORKDIR /home/appuser/app
COPY --chown=appuser:appuser requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=appuser:appuser app ./app
COPY --chown=appuser:appuser static ./static
COPY --chown=appuser:appuser data/history ./data/history
COPY --chown=appuser:appuser data/example ./data/example
COPY --chown=appuser:appuser data/ai/cached ./data/ai/cached
COPY --chown=appuser:appuser data/ai/texts ./data/ai/texts
RUN mkdir -p data/cache && chown -R appuser:appuser data
USER appuser
ENV PYTHONUNBUFFERED=1
EXPOSE 7860
# Render sets $PORT; Hugging Face Spaces uses 7860
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860} --workers 1"]
