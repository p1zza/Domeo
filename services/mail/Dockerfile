FROM python:3.9-slim

WORKDIR /app

# Системная библиотека для работы pyzbar (чтение QR)
RUN apt-get update && apt-get install -y libzbar0 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY smtp_server.py /app/smtp_server.py
COPY ace_bot.py /app/ace_bot.py

EXPOSE 1025
EXPOSE 1026

# smtp_server.py теперь запускает и Flask (1026), и asyncio SMTP (1025)
CMD ["python", "smtp_server.py"]