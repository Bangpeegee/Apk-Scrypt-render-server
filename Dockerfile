# Server v4.4.2 — Docker + Tesseract lokal untuk OCR captcha WMRFast.
# Railway auto-detect memakai Dockerfile di root (docs resmi:
# docs.railway.com/guides/dockerfiles — "Railway will look for and
# use a Dockerfile at the root of the source directory", harus
# bernama "Dockerfile" huruf D besar). TIDAK perlu railway.json
# (deprecated, berhenti dibaca 1 Jan 2027) dan TIDAK perlu
# railpack.json untuk build ini.
# Base python:3.12-slim-bookworm: tesseract-ocr di bookworm = 5.3.0-2
# (Tesseract 5.x, sama seperti di Termux user) + tesseract-ocr-eng
# (traineddata Inggris) ikut sebagai dependensi paket.
FROM python:3.12-slim-bookworm

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Entrypoint terpisah (v4.4.3): CMD shell-form sebelumnya
# ("--bind 0.0.0.0:$PORT") TIDAK mengembang di runtime Railway —
# gunicorn menerima literal "$PORT" dan crash-loop ("'$PORT' is not
# a valid port number", log Railway 22:57-23:04 WIB 8 Des 2026).
# Exec-form CMD + entrypoint.sh (shell) menjamin ${PORT:-8000}
# mengembang. Satu worker saja — lebih dari satu bisa klaim ganda.
RUN chmod +x /app/entrypoint.sh
CMD ["/entrypoint.sh"]
