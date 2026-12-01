FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive

# Tesseract avec les modèles français et arabe (EF-03, EF-04).
# fonts-noto-core fournit NotoNaskhArabic-Regular.ttf, utilisé par
# eval/polices.py pour le rendu PDF des factures synthétiques en arabe.
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-fra \
    tesseract-ocr-ara \
    fonts-noto-core \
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
COPY web ./web
COPY eval ./eval

RUN pip install --no-cache-dir -e .

EXPOSE 8000

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
