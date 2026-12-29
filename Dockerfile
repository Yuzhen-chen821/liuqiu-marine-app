FROM python:3.12-slim AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python scripts/build_marine_history_snapshot.py build --optional \
    --csv data/deploy_private/marine_history.csv \
    --manifest data/deploy_private/marine_history_manifest.json \
    --db data/processed/marine_history/marine_history.duckdb \
    --expected-count 721 \
    --expected-valid-wave-direction-count 717 \
    --expected-start 2026-11-27T23:00:00+08:00 \
    --expected-end 2026-12-27T23:00:00+08:00

FROM python:3.12-slim AS runtime
WORKDIR /app
COPY --from=builder /usr/local/ /usr/local/
COPY --from=builder /app/app.py /app/app.py
COPY --from=builder /app/services/ /app/services/
COPY --from=builder /app/data/processed/ /app/data/processed/
EXPOSE 7860
CMD ["sh", "-c", "exec solara run app.py --host=0.0.0.0 --port=${PORT:-7860} --production"]
