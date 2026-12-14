FROM python:3.12.16-alpine3.23

# tzdata: a scheduled publication is given in Kyiv time
RUN apk add --no-cache ffmpeg tzdata \
    && adduser -D -u 1000 app

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
