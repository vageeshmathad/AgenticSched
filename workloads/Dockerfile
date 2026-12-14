FROM python:3.12-slim

WORKDIR /workloads

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY scenarios.py locustfile.py ./

ENTRYPOINT ["locust", "-f", "/workloads/locustfile.py", "--headless"]
