# Public demo image. Build from the repository root:  docker build -f backend/Dockerfile -t stockadvisor .
FROM python:3.11-slim
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app app
# Public mode: per-visitor sessions, rate limits, simulated prices. Data lives in /tmp and is wiped on every restart.
ENV SA_PUBLIC=1 SA_DEMO=always SA_DATA_DIR=/tmp/stockadvisor MPLCONFIGDIR=/tmp/mpl PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
