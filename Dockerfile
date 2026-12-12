FROM python:3.11-slim
WORKDIR /app
RUN groupadd -g 10001 gradepulse && useradd -u 10001 -g gradepulse -M gradepulse && mkdir -p /app/data && chown -R gradepulse:gradepulse /app
COPY pyproject.toml ./
COPY gradepulse ./gradepulse
RUN pip install --no-cache-dir .
USER gradepulse
ENV PYTHONUNBUFFERED=1 GRADEPULSE_DB=/app/data/grades.db GRADEPULSE_SOURCE=/app/data/demo.json
CMD ["uvicorn", "gradepulse.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
