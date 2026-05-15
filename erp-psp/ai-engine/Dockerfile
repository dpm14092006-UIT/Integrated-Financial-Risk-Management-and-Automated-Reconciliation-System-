FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
    fastapi==0.111.0 \
    uvicorn[standard]==0.29.0 \
    bentoml==1.2.13 \
    duckdb==1.1.3 \
    polars==0.20.18 \
    numpy==1.26.4 \
    scikit-learn==1.4.2 \
    joblib==1.4.2 \
    pyyaml==6.0.1 \
    lightgbm==4.3.0 \
    catboost==1.2.8 \
    shap==0.47.2 \
    pyod==1.1.3 \
    matplotlib==3.8.4

COPY src ./src
COPY bentofile.yaml .
COPY config.yaml .
COPY models ./models
COPY reports ./reports

EXPOSE 3000

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3000/health', timeout=3).read()" || exit 1

CMD ["uvicorn", "src.service:app", "--host", "0.0.0.0", "--port", "3000"]
