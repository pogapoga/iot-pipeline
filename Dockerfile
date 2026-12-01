FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY iot iot
# the compose file chooses the command: simulator, collector, api or the one-shot migration
CMD ["uvicorn", "iot.api:app", "--host", "0.0.0.0", "--port", "8000"]
