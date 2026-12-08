FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY static ./static
RUN useradd --create-home appuser && mkdir /app/data && chown appuser:appuser /app/data
USER appuser
ENV STORY_LUNA_DB=/app/data/story-luna.db
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
