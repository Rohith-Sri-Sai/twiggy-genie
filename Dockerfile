FROM python:3.13-slim
WORKDIR /app
ENV PYTHONPATH=/app/backend PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt /app/backend/requirements.txt
RUN python -m pip install --no-cache-dir -r backend/requirements.txt
COPY backend /app/backend
COPY agent /app/agent
COPY mcp_server /app/mcp_server
COPY data /app/data
COPY alembic.ini /app/alembic.ini
COPY scripts/start_service.sh /app/scripts/start_service.sh
RUN useradd --create-home twiggy
USER twiggy
EXPOSE 8000 8001
CMD ["sh", "/app/scripts/start_service.sh"]
