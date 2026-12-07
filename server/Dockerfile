FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY __init__.py app.py jobs.py llm.py asr.py auth.py /app/server/
USER 65532:65532
EXPOSE 8765
CMD ["python", "-m", "server.app"]
