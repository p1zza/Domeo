import os
import json
import asyncio
import smtplib
import io
import base64
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from aiosmtpd.controller import Controller
from aiosmtpd.handlers import Message
from flask import Flask, request, render_template_string, jsonify
from PIL import Image
from pyzbar.pyzbar import decode
import qrcode

app = Flask(__name__)

INBOX_DIR = '/app/inbox'
os.makedirs(INBOX_DIR, exist_ok=True)

class CustomHandler:
    async def handle_DATA(self, server, session, envelope):
        mail_data = {
            'peer': session.peer,
            'mail_from': envelope.mail_from,
            'rcpt_tos': envelope.rcpt_tos,
            'content': envelope.content.decode('utf-8', errors='ignore')
        }
        
        filename = os.path.join(INBOX_DIR, 'new_mail.json')
        with open(filename, 'w') as f:
            json.dump(mail_data, f)
            
        return '250 Message accepted for delivery'

INDEX_HTML = """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Mail Service</title>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: 'Segoe UI', sans-serif; background: #0f172a; color: #e2e8f0; min-height: 100vh; }
nav { background: #1e293b; padding: 15px 30px; display: flex; align-items: center; gap: 10px; border-bottom: 2px solid #334155; }
nav .brand { font-weight: bold; font-size: 18px; color: #38bdf8; margin-right: 20px; }
main { max-width: 800px; margin: 40px auto; padding: 30px; background: #1e293b; border-radius: 12px; box-shadow: 0 4px 20px rgba(0,0,0,0.3); }
h2 { color: #38bdf8; margin-bottom: 20px; border-bottom: 1px solid #334155; padding-bottom: 10px; }
h3 { color: #94a3b8; margin: 20px 0 10px; }
input, textarea { background: #0f172a; border: 1px solid #334155; color: #e2e8f0; padding: 10px; border-radius: 6px; width: 100%; margin-bottom: 10px; font-size: 14px; }
button { background: #38bdf8; color: #0f172a; border: none; padding: 10px 20px; border-radius: 6px; cursor: pointer; font-weight: bold; font-size: 14px; }
button:hover { background: #7dd3fc; }
.success { color: #4ade80; }
.error { color: #f87171; }
code { background: #0f172a; padding: 2px 6px; border-radius: 4px; font-size: 13px; }
.qr-section { background: #0f172a; padding: 20px; border-radius: 8px; margin: 15px 0; }
</style>
</head>
<body>
<nav>
    <span class="brand">📧 Mail Service</span>
</nav>
<main>
<h2>Отправить письмо</h2>

<div class="qr-section">
<h3>1. Загрузи QR-код получателя</h3>
<p>QR-код должен содержать mailto:username@team1.ctf</p>
<form method="POST" action="/decode_qr" enctype="multipart/form-data">
    <input name="qr_image" type="file" accept="image/*" required>
    <button type="submit">Декодировать QR</button>
</form>
{% if recipient %}
<p class="success">Получатель: <code>{{ recipient }}</code></p>
{% endif %}
{% if qr_error %}<p class="error">{{ qr_error }}</p>{% endif %}
</div>

<div class="qr-section">
<h3>2. Напиши письмо</h3>
<form method="POST" action="/send_mail">
    <input name="recipient" value="{{ recipient or '' }}" placeholder="recipient@team1.ctf" required>
    <input name="subject" placeholder="Тема письма" required>
    <textarea name="body" rows="6" placeholder="Текст письма..." required></textarea>
    <button type="submit">Отправить</button>
</form>
{% if send_success %}<p class="success">{{ send_success }}</p>{% endif %}
{% if send_error %}<p class="error">{{ send_error }}</p>{% endif %}
</div>

<p style="margin-top:20px; color:#64748b;">SMTP сервер работает на порту 1025</p>
</main>
</body>
</html>
"""

@app.route('/')
def index():
    return render_template_string(INDEX_HTML, recipient=None, qr_error=None, send_success=None, send_error=None)

@app.route('/decode_qr', methods=['POST'])
def decode_qr():
    file = request.files.get('qr_image')
    if not file:
        return render_template_string(INDEX_HTML, recipient=None, qr_error="Файл не загружен", send_success=None, send_error=None), 400
    
    try:
        img = Image.open(file)
        decoded_objects = decode(img)
        if decoded_objects:
            qr_data = decoded_objects[0].data.decode('utf-8')
            if qr_data.startswith('mailto:'):
                recipient = qr_data.replace('mailto:', '')
                return render_template_string(INDEX_HTML, recipient=recipient, qr_error=None, send_success=None, send_error=None)
            else:
                return render_template_string(INDEX_HTML, recipient=None, qr_error=f"QR содержит: {qr_data}. Ожидается mailto:...", send_success=None, send_error=None), 400
        else:
            return render_template_string(INDEX_HTML, recipient=None, qr_error="QR-код не найден", send_success=None, send_error=None), 400
    except Exception as e:
        return render_template_string(INDEX_HTML, recipient=None, qr_error=str(e), send_success=None, send_error=None), 500

@app.route('/send_mail', methods=['POST'])
def send_mail():
    recipient = request.form.get('recipient', '')
    subject = request.form.get('subject', '')
    body = request.form.get('body', '')
    
    if not recipient or not subject or not body:
        return render_template_string(INDEX_HTML, recipient=recipient, qr_error=None, send_success=None, send_error="Все поля обязательны"), 400
    
    try:
        msg = MIMEMultipart()
        msg['From'] = 'user@team1.ctf'
        msg['To'] = recipient
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'plain'))
        
        # Отправка через локальный SMTP сервер
        with smtplib.SMTP('localhost', 1025) as server:
            server.sendmail('user@team1.ctf', [recipient], msg.as_string())
        
        return render_template_string(INDEX_HTML, recipient=recipient, qr_error=None, send_success=f"Письмо отправлено на {recipient}", send_error=None)
    except Exception as e:
        return render_template_string(INDEX_HTML, recipient=recipient, qr_error=None, send_success=None, send_error=f"Ошибка отправки: {str(e)}"), 500

async def run_smtp():
    handler = CustomHandler()
    controller = Controller(handler, hostname='0.0.0.0', port=1025)
    controller.start()
    print("SMTP Server running on port 1025")
    while True:
        await asyncio.sleep(3600)

if __name__ == '__main__':
    import threading
    
    # Запуск SMTP сервера в отдельном потоке
    smtp_thread = threading.Thread(target=lambda: asyncio.run(run_smtp()), daemon=True)
    smtp_thread.start()
    
    # Запуск Flask UI
    app.run(host='0.0.0.0', port=1026)