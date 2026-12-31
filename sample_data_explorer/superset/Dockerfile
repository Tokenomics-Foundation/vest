FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chmod=755 *.py start.sh ./
RUN useradd --uid 10001 --create-home explorer && mkdir -p /warehouse /state && chown explorer /warehouse /state
USER explorer
ENV SUPERSET_HOME=/state DUCKDB_FILE=/warehouse/explorer.duckdb PYTHONUNBUFFERED=1
EXPOSE 8088
CMD ["/app/start.sh"]
