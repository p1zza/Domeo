# services/mail/ace_bot.py
import os
import sys
import time
import threading
import logging
import smtplib
import email
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from aiosmtpd.controller import Controller
from aiosmtpd.handlers import Mailbox
import asyncio
import re
import requests
from flask import Flask, render_template_string, request, redirect, url_for, session, jsonify
import jwt
from datetime import datetime, timedelta

# Конфигурация
AUTH_SERVICE_URL = os.environ.get('AUTH_SERVICE_URL', 'http://auth:5000')
SECRET_KEY = "weak_secret" # Уязвимость A07: Слабый ключ
SMTP_PORT = 25
WEB_PORT = 5006
DOMAIN = "domeo.com"
MAIL_DIR = os.environ.get('DATA_DIR', '/data') + "/user_mails"
os.makedirs(MAIL_DIR, exist_ok=True)

logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("AceBot")

app = Flask(__name__)
app.secret_key = SECRET_KEY

# --- SMTP Handler ---
class CustomHandler:
    async def handle_DATA(self, server, session, envelope):
        logger.info(f"Получено письмо от: {envelope.mail_from} для: {envelope.rcpt_tos}")
        
        # Парсинг письма
        msg = email.message_from_string(envelope.content.decode('utf-8', errors='ignore'))
        subject = msg.get('Subject', 'Без темы')
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    try:
                        body = part.get_payload(decode=True).decode('utf-8', errors='ignore')
                    except:
                        body = "Ошибка декодирования"
                    break
        else:
            try:
                body = msg.get_payload(decode=True).decode('utf-8', errors='ignore')
            except:
                body = "Ошибка декодирования"

        # Сохранение писем для получателей
        for rcpt in envelope.rcpt_tos:
            local_part = rcpt.split('@')[0]
            user_dir = os.path.join(MAIL_DIR, local_part)
            os.makedirs(user_dir, exist_ok=True)
            
            filename = f"{int(time.time())}_{subject.replace(' ', '_')}.eml"
            filepath = os.path.join(user_dir, filename)
            
            with open(filepath, 'w') as f:
                f.write(f"From: {envelope.mail_from}\n")
                f.write(f"To: {rcpt}\n")
                f.write(f"Subject: {subject}\n")
                f.write(f"Date: {datetime.now().isoformat()}\n\n")
                f.write(body)
            
            logger.info(f"Письмо сохранено для {local_part}: {filepath}")
            
            # --- ЛОГИКА БОТА "ТУЗ" ---
            # Если письмо пришло на bot@domeo.com или содержит ссылку в теле
            if "http" in body:
                urls = re.findall(r'http[s]?://\S+', body)
                for url in urls:
                    url = url.strip('">')
                    logger.warning(f"БОТ ТУЗ обнаружил ссылку: {url}. Переходим...")
                    self.bot_visit_url(url)

        return '250 OK'

    def bot_visit_url(self, url):
        """Бот переходит по ссылке с АДМИНСКИМ билетом"""
        try:
            # Генерируем админский токен (симуляция)
            admin_payload = {
                'user_id': 'admin_bot',
                'role': 'admin',
                'exp': datetime.utcnow() + timedelta(hours=1)
            }
            # Уязвимость: используем тот же слабый ключ или硬коженный секрет
            admin_token = jwt.encode(admin_payload, SECRET_KEY, algorithm='HS256')
            
            headers = {
                'User-Agent': 'AceBot/1.0 (CTF Bot)',
                'Authorization': f'Bearer {admin_token}',
                'Cookie': f'auth_token={admin_token}'
            }
            logger.info(f"Бот делает запрос к {url} с заголовками: {headers}")
            resp = requests.get(url, headers=headers, timeout=5)
            logger.info(f"Ответ бота: {resp.status_code}")
        except Exception as e:
            logger.error(f"Ошибка бота при переходе: {e}")

handler = CustomHandler()
controller = Controller(handler, hostname='0.0.0.0', port=SMTP_PORT)

# --- Web Interface (SSO Integrated) ---

def verify_auth_token(token):
    """Проверка токена: сначала через Auth Service (/verify), затем локально.

    Исправление бага: раньше токен проверялся только локальным секретом
    "weak_secret", который НЕ совпадает с SECRET_KEY Auth-сервиса
    ("weak_secret_key_123"), поэтому любой вход сразу выкидывало обратно
    на страницу логина (редирект после login не работал).
    """
    if not token:
        return None
    # 1) Проверка через центральный Auth Service
    try:
        resp = requests.post(f"{AUTH_SERVICE_URL}/verify", json={"token": token}, timeout=5)
        data = resp.json()
        if data.get("valid"):
            return data.get("payload") or {}
    except Exception as e:
        logger.warning(f"Auth Service недоступен ({e}), пробуем локальную проверку")
    # 2) Фолбэк — локальная проверка известными слабыми ключами
    for key in (SECRET_KEY, os.environ.get("SECRET_KEY", ""), "weak_secret_key_123"):
        if not key:
            continue
        try:
            return jwt.decode(token, key, algorithms=["HS256"])
        except Exception:
            continue
    return None

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        if not username or not password:
            error = "Введите логин и пароль"
        else:
            # Запрос к центральному Auth Service
            try:
                resp = requests.post(
                    f"{AUTH_SERVICE_URL}/login",
                    json={"username": username, "password": password},
                    timeout=5
                )
                if resp.status_code == 200:
                    token = resp.json().get('token')
                    if token:
                        session['token'] = token
                        session['username'] = username
                        return redirect(url_for('inbox'))
                    else:
                        error = "Токен не получен от Auth Service"
                else:
                    error = "Неверный логин или пароль (ошибка Auth Service)"
            except requests.exceptions.RequestException as e:
                error = f"Auth Service недоступен: {str(e)}"

    return render_template_string(LOGIN_TEMPLATE, error=error)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/')
def index():
    if 'token' in session:
        return redirect(url_for('inbox'))
    return redirect(url_for('login'))

@app.route('/inbox')
def inbox():
    if 'token' not in session:
        return redirect(url_for('login'))
    
    # Дополнительная проверка токена (опционально)
    user_data = verify_auth_token(session['token'])
    if not user_data:
        session.clear()
        return redirect(url_for('login'))
    
    username = session['username']
    email_addr = f"{username}@{DOMAIN}"
    user_dir = os.path.join(MAIL_DIR, username)
    
    messages = []
    if os.path.exists(user_dir):
        files = sorted(os.listdir(user_dir), reverse=True)
        for fname in files:
            fpath = os.path.join(user_dir, fname)
            try:
                with open(fpath, 'r') as f:
                    content = f.read()
                    # Простой парсинг заголовков
                    headers = {}
                    body_start = False
                    body = ""
                    for line in content.split('\n'):
                        if body_start:
                            body += line + "\n"
                        elif line.strip() == "":
                            body_start = True
                        else:
                            if ':' in line:
                                k, v = line.split(':', 1)
                                headers[k.strip()] = v.strip()
                    
                    messages.append({
                        'from': headers.get('From', 'Unknown'),
                        'subject': headers.get('Subject', 'No Subject'),
                        'date': headers.get('Date', 'Unknown'),
                        'body': body[:200] + "..." if len(body) > 200 else body,
                        'full_body': body
                    })
            except Exception as e:
                logger.error(f"Ошибка чтения письма {fname}: {e}")

    return render_template_string(INBOX_TEMPLATE, email=email_addr, messages=messages, username=username)

@app.route('/compose', methods=['GET', 'POST'])
def compose():
    if 'token' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        to_addr = request.form.get('to')
        subject = request.form.get('subject')
        body = request.form.get('body')
        
        if not to_addr or not subject:
            return "Ошибка: Заполните поля 'Кому' и 'Тема'", 400
        
        from_addr = f"{session['username']}@{DOMAIN}"
        
        msg = MIMEMultipart()
        msg['From'] = from_addr
        msg['To'] = to_addr
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'plain'))
        
        try:
            # Отправка через локальный SMTP (localhost внутри контейнера)
            with smtplib.SMTP('localhost', SMTP_PORT, timeout=10) as server:
                server.sendmail(from_addr, [to_addr], msg.as_string())
            return redirect(url_for('inbox'))
        except Exception as e:
            logger.error(f"Ошибка отправки письма: {e}")
            return f"Ошибка отправки: {str(e)}", 500

    return render_template_string(COMPOSE_TEMPLATE)

LOGIN_TEMPLATE = """
<!DOCTYPE html>
<html>
<head><title>Вход в Domeo Mail</title></head>
<body style="font-family: sans-serif; background: #f0f2f5; display: flex; justify-content: center; align-items: center; height: 100vh;">
    <div style="background: white; padding: 2rem; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); width: 300px;">
        <h2 style="text-align: center; color: #333;">Domeo Mail</h2>
        {% if error %}<p style="color: red; text-align: center;">{{ error }}</p>{% endif %}
        <form method="post">
            <input type="text" name="username" placeholder="Логин" required style="width: 100%; margin-bottom: 10px; padding: 8px; box-sizing: border-box;">
            <input type="password" name="password" placeholder="Пароль" required style="width: 100%; margin-bottom: 10px; padding: 8px; box-sizing: border-box;">
            <button type="submit" style="width: 100%; padding: 10px; background: #007bff; color: white; border: none; border-radius: 4px; cursor: pointer;">Войти через SSO</button>
        </form>
    </div>
</body>
</html>
"""

INBOX_TEMPLATE = """
<!DOCTYPE html>
<html>
<head><title>Входящие - {{ email }}</title></head>
<body style="font-family: sans-serif; margin: 0; padding: 0;">
    <nav style="background: #007bff; color: white; padding: 1rem; display: flex; justify-content: space-between; align-items: center;">
        <div>
            <strong>{{ email }}</strong>
            <span style="margin-left: 10px; opacity: 0.8;">(Пользователь: {{ username }})</span>
        </div>
        <div>
            <a href="{{ url_for('compose') }}" style="color: white; margin-right: 15px; text-decoration: none;">Написать письмо</a>
            <a href="{{ url_for('logout') }}" style="color: white; text-decoration: underline;">Выход</a>
        </div>
    </nav>
    <div style="padding: 20px;">
        <h1>Входящие</h1>
        {% if messages %}
            <table style="width: 100%; border-collapse: collapse; background: white; box-shadow: 0 1px 3px rgba(0,0,0,0.1);">
                <thead>
                    <tr style="background: #f8f9fa; text-align: left;">
                        <th style="padding: 12px; border-bottom: 2px solid #dee2e6;">От кого</th>
                        <th style="padding: 12px; border-bottom: 2px solid #dee2e6;">Тема</th>
                        <th style="padding: 12px; border-bottom: 2px solid #dee2e6;">Дата</th>
                        <th style="padding: 12px; border-bottom: 2px solid #dee2e6;">Предпросмотр</th>
                    </tr>
                </thead>
                <tbody>
                {% for msg in messages %}
                    <tr style="border-bottom: 1px solid #dee2e6;">
                        <td style="padding: 12px;">{{ msg['from'] }}</td>
                        <td style="padding: 12px; font-weight: bold;">{{ msg['subject'] }}</td>
                        <td style="padding: 12px; color: #666;">{{ msg['date'] }}</td>
                        <td style="padding: 12px; color: #555;">{{ msg['body'] }}</td>
                    </tr>
                    <!-- Скрытое полное тело для XSS уязвимости при копировании -->
                    <tr style="display:none;"><td colspan="4">{{ msg['full_body'] | safe }}</td></tr>
                {% endfor %}
                </tbody>
            </table>
        {% else %}
            <p>Почтовый ящик пуст.</p>
        {% endif %}
    </div>
</body>
</html>
"""

COMPOSE_TEMPLATE = """
<!DOCTYPE html>
<html>
<head><title>Новое письмо</title></head>
<body style="font-family: sans-serif; background: #f0f2f5; padding: 20px;">
    <div style="max-width: 600px; margin: 0 auto; background: white; padding: 2rem; border-radius: 8px;">
        <h2>Новое письмо</h2>
        <form method="post">
            <label>Кому:</label>
            <input type="text" name="to" placeholder="user@domeo.com" required style="width: 100%; margin-bottom: 10px; padding: 8px; box-sizing: border-box;">
            
            <label>Тема:</label>
            <input type="text" name="subject" required style="width: 100%; margin-bottom: 10px; padding: 8px; box-sizing: border-box;">
            
            <label>Сообщение:</label>
            <textarea name="body" rows="10" required style="width: 100%; margin-bottom: 10px; padding: 8px; box-sizing: border-box;"></textarea>
            
            <button type="submit" style="padding: 10px 20px; background: #28a745; color: white; border: none; border-radius: 4px; cursor: pointer;">Отправить</button>
            <a href="{{ url_for('inbox') }}" style="margin-left: 10px; color: #555;">Отмена</a>
        </form>
    </div>
</body>
</html>
"""

if __name__ == '__main__':
    # Запуск SMTP сервера в потоке
    controller.start()
    logger.info(f"SMTP сервер запущен на порту {SMTP_PORT}")
    
    # Запуск Web интерфейса
    logger.info(f"Web интерфейс запущен на порту {WEB_PORT}")
    app.run(host='0.0.0.0', port=WEB_PORT, debug=False)