#!/bin/sh
# Entrypoint server v4.4.3 — Railway injects $PORT saat runtime.
# Dipakai sebagai exec-form CMD di Dockerfile supaya $PORT mengembang
# di shell ini (bukan di CMD Docker). Tanpa PORT, jatuh ke 8000.
# Satu worker saja — lebih dari satu bisa klaim ganda.
exec gunicorn server:app --bind "0.0.0.0:${PORT:-8000}" --workers 1 --timeout 120
