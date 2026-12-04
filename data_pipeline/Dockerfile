# Image du pipeline ETL (Dott + météo -> PostgreSQL + Cassandra). Build depuis la racine :
#   docker build -f data_pipeline/Dockerfile -t urban-mobility-etl .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    RUN_EVERY_SECONDS=60

WORKDIR /app

COPY data_pipeline/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

COPY starter/__init__.py ./starter/
COPY starter/api/ ./starter/api/
COPY database/ ./database/
COPY data_pipeline/ ./data_pipeline/

RUN useradd --create-home --uid 10001 app
USER app

CMD ["python", "-m", "data_pipeline.run"]
