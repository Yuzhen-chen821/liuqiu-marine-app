FROM python:3.12-slim AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python scripts/build_deployment_snapshots.py --optional

FROM python:3.12-slim AS runtime
WORKDIR /app
COPY --from=builder /usr/local/ /usr/local/
COPY --from=builder /app/app.py /app/app.py
COPY --from=builder /app/services/ /app/services/
COPY --from=builder /app/data/processed/ /app/data/processed/
EXPOSE 7860
CMD ["sh", "-c", "exec solara run app.py --host=0.0.0.0 --port=${PORT:-7860} --production"]
