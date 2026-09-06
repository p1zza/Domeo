FROM python:3.9-slim

WORKDIR /app

# Системная библиотека для работы pyzbar (чтение QR)
RUN apt-get update && apt-get install -y libzbar0 && rm -rf /var/lib/apt/lists/*

# Копируем requirements ДО копирования кода, чтобы кэш ломался только при изменении зависимостей
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py /app/app.py

RUN mkdir -p /app/logs && chmod 777 /app/logs
RUN mkdir -p /app/qr_codes && chmod 777 /app/qr_codes

EXPOSE 5000

CMD ["python", "app.py"]