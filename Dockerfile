FROM python:3.11-slim

# Tesseract avec les modèles français et arabe (EF-03, EF-04).
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-fra \
    tesseract-ocr-ara \
    fonts-noto-naskh-arabic \
    fonts-dejavu-core \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml ./
COPY ingestion ./ingestion
COPY ocr ./ocr
COPY extraction ./extraction
COPY validation ./validation
COPY storage ./storage
COPY api ./api
COPY eval ./eval

RUN pip install --no-cache-dir -e .

EXPOSE 8000

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
