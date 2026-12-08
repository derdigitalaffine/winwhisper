FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app:/opt/engine
RUN pip install --no-cache-dir --only-binary=:all: numpy==2.5.4
COPY --from=engine whisperx_studio /opt/engine/whisperx_studio
WORKDIR /app
COPY __init__.py app.py jobs.py llm.py asr.py auth.py report.py /app/server/
USER 65532:65532
EXPOSE 8765
CMD ["python", "-m", "server.app"]
