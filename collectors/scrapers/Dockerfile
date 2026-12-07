FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1
ENV PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=600000

WORKDIR /app

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    wget ca-certificates libatomic1 && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN playwright install chromium && \
    playwright install-deps chromium

COPY app.py .
COPY coinmarketcap.py .
COPY __init__.py .

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8001"]