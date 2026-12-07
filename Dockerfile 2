FROM python:3.12-alpine

RUN pip install --no-cache-dir flask pymysql waitress

WORKDIR /app
COPY app.py index.html /app/

EXPOSE 8099
CMD ["python", "/app/app.py"]
