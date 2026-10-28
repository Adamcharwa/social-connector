FROM mcr.microsoft.com/playwright/python:v1.55.0-noble
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py .
ENV SESSIONS_DIR=/app/sessions PORT=8000
CMD ["python", "server.py"]
