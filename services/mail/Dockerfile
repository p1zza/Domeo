FROM python:3.9-slim

WORKDIR /app

# Системная библиотека для работы pyzbar (чтение QR)
RUN apt-get update && apt-get install -y libzbar0 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY ace_bot.py /app/ace_bot.py

EXPOSE 1025 5006

# Запускаем SMTP сервер и веб-интерфейс
CMD ["python", "ace_bot.py"]