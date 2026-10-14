FROM python:3.9-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY ace_bot.py .

# Создаем директорию для писем
RUN mkdir -p /app/user_mails && chmod 777 /app/user_mails

EXPOSE 25 5006

CMD ["python", "ace_bot.py"]