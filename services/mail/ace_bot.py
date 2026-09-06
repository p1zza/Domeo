import os
import re
import json
import time
import threading
import requests
from flask import Flask, request, jsonify, render_template_string, redirect, url_for, session
from functools import wraps
import hashlib

# Конфигурация
ADMIN_TICKET = os.environ.get('ADMIN_TICKET', 'default_admin_ticket')
SECRET_KEY = os.environ.get('MAIL_SECRET_KEY', 'weak_secret_key_123')
INBOX_FILE = '/app/inbox/new_mail.json'
FLAG = os.environ.get('FLAG_MAIL', 'FLAG{mail_ace_bot_xss_csrf}')
PROCESSED_FILE = '/app/inbox/processed.json'
MAIL_DIR = '/app/user_mails'
USERS_FILE = '/app/users.json'

app = Flask(__name__)
app.secret_key = SECRET_KEY

# HTML шаблоны
LOGIN_TEMPLATE = '''
<!DOCTYPE html>
<html>
<head>
    <title>Fan Mail - Login</title>
    <style>
        body { font-family: Arial, sans-serif; background: #1a1a2e; color: #eee; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; }
        .container { background: #16213e; padding: 40px; border-radius: 10px; box-shadow: 0 0 20px rgba(0,0,0,0.5); }
        h1 { color: #e94560; text-align: center; }
        input { width: 100%; padding: 10px; margin: 10px 0; border: none; border-radius: 5px; box-sizing: border-box; }
        button { width: 100%; padding: 10px; background: #e94560; color: white; border: none; border-radius: 5px; cursor: pointer; font-size: 16px; }
        button:hover { background: #ff6b6b; }
        .error { color: #ff6b6b; text-align: center; }
    </style>
</head>
<body>
    <div class="container">
        <h1>📧 Fan Mail Login</h1>
        {% if error %}<p class="error">{{ error }}</p>{% endif %}
        <form method="POST">
            <input type="text" name="username" placeholder="Username" required>
            <button type="submit">Login</button>
        </form>
    </div>
</body>
</html>
'''

INBOX_TEMPLATE = '''
<!DOCTYPE html>
<html>
<head>
    <title>{{ username }}@domeo.com - Inbox</title>
    <style>
        body { font-family: Arial, sans-serif; background: #1a1a2e; color: #eee; margin: 0; padding: 20px; }
        .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; }
        .header h1 { color: #e94560; margin: 0; }
        .logout { background: #e94560; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px; }
        .mail-list { background: #16213e; border-radius: 10px; overflow: hidden; }
        .mail-item { padding: 15px 20px; border-bottom: 1px solid #0f3460; cursor: pointer; transition: background 0.3s; }
        .mail-item:hover { background: #0f3460; }
        .mail-item:last-child { border-bottom: none; }
        .mail-from { font-weight: bold; color: #e94560; }
        .mail-subject { color: #aaa; margin: 5px 0; }
        .mail-date { font-size: 12px; color: #666; }
        .mail-view { background: #16213e; border-radius: 10px; padding: 20px; }
        .mail-back { display: inline-block; margin-bottom: 15px; color: #e94560; text-decoration: none; }
        .mail-content { white-space: pre-wrap; background: #0f3460; padding: 15px; border-radius: 5px; }
        .empty { text-align: center; padding: 40px; color: #666; }
        .send-btn { background: #e94560; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px; }
    </style>
</head>
<body>
    <div class="header">
        <h1>📧 {{ username }}@domeo.com</h1>
        <div>
            <a href="{{ url_for('compose') }}" class="send-btn">✉️ Написать письмо</a>
            <a href="{{ url_for('logout') }}" class="logout">Logout</a>
        </div>
    </div>
    
    {% if mail_id %}
    <div class="mail-view">
        <a href="{{ url_for('inbox') }}" class="mail-back">← Назад к inbox</a>
        <h2>Письмо от {{ mail.from_addr }}</h2>
        <p><strong>Кому:</strong> {{ ', '.join(mail.to_addrs) }}</p>
        <p><strong>Дата:</strong> {{ mail.timestamp | datetime }}</p>
        <div class="mail-content">{{ mail.content }}</div>
    </div>
    {% else %}
    <div class="mail-list">
        {% if mails %}
            {% for mail in mails %}
            <div class="mail-item" onclick="location.href='{{ url_for('inbox', mail_id=mail.id) }}'">
                <div class="mail-from">{{ mail.from_addr }}</div>
                <div class="mail-subject">{{ mail.content[:100] }}{% if mail.content|length > 100 %}...{% endif %}</div>
                <div class="mail-date">{{ mail.timestamp | datetime }}</div>
            </div>
            {% endfor %}
        {% else %}
            <div class="empty">📭 Входящие пусты</div>
        {% endif %}
    </div>
    {% endif %}
</body>
</html>
'''

COMPOSE_TEMPLATE = '''
<!DOCTYPE html>
<html>
<head>
    <title>Compose - Fan Mail</title>
    <style>
        body { font-family: Arial, sans-serif; background: #1a1a2e; color: #eee; margin: 0; padding: 20px; }
        .container { max-width: 600px; margin: 0 auto; background: #16213e; padding: 30px; border-radius: 10px; }
        h1 { color: #e94560; }
        label { display: block; margin-top: 15px; color: #aaa; }
        input, textarea { width: 100%; padding: 10px; margin-top: 5px; border: none; border-radius: 5px; box-sizing: border-box; background: #0f3460; color: #eee; }
        textarea { height: 200px; resize: vertical; }
        button { margin-top: 20px; background: #e94560; color: white; padding: 10px 30px; border: none; border-radius: 5px; cursor: pointer; font-size: 16px; }
        button:hover { background: #ff6b6b; }
        .back { display: inline-block; margin-bottom: 15px; color: #e94560; text-decoration: none; }
        .success { color: #4caf50; }
        .error { color: #ff6b6b; }
    </style>
</head>
<body>
    <div class="container">
        <a href="{{ url_for('inbox') }}" class="back">← Назад к inbox</a>
        <h1>✉️ Написать письмо</h1>
        {% if message %}<p class="{{ msg_class }}">{{ message }}</p>{% endif %}
        <form method="POST">
            <label>От кого:</label>
            <input type="text" name="from_addr" value="{{ username }}@domeo.com" readonly>
            
            <label>Кому (email получателя):</label>
            <input type="email" name="to_addr" placeholder="user@domeo.com" required>
            
            <label>Текст письма:</label>
            <textarea name="content" placeholder="Введите текст письма..." required></textarea>
            
            <button type="submit">Отправить</button>
        </form>
    </div>
</body>
</html>
'''

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'username' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

@app.template_filter('datetime')
def datetime_filter(timestamp):
    from datetime import datetime
    return datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d %H:%M:%S')

def get_user_email(username):
    return f"{username}@domeo.com"

def load_users():
    if os.path.exists(USERS_FILE):
        try:
            with open(USERS_FILE, 'r') as f:
                return json.load(f)
        except:
            pass
    return {}

def save_users(users):
    with open(USERS_FILE, 'w') as f:
        json.dump(users, f)

def get_user_mails(email):
    user_dir = os.path.join(MAIL_DIR, email.replace('@', '_at_'))
    if not os.path.exists(user_dir):
        return []
    
    mails = []
    for filename in sorted(os.listdir(user_dir), reverse=True):
        if filename.endswith('.json'):
            filepath = os.path.join(user_dir, filename)
            try:
                with open(filepath, 'r') as f:
                    mail_data = json.load(f)
                    mail_data['id'] = filename[:-5]
                    mails.append(mail_data)
            except:
                pass
    return mails

def save_mail(email, mail_data):
    user_dir = os.path.join(MAIL_DIR, email.replace('@', '_at_'))
    os.makedirs(user_dir, exist_ok=True)
    
    filename = f"{int(time.time() * 1000)}.json"
    filepath = os.path.join(user_dir, filename)
    
    with open(filepath, 'w') as f:
        json.dump(mail_data, f)
    
    return filename[:-5]

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        if not username:
            return render_template_string(LOGIN_TEMPLATE, error='Введите имя пользователя')
        
        # Автоматическая регистрация/вход
        users = load_users()
        if username not in users:
            users[username] = {
                'password_hash': hashlib.md5(username.encode()).hexdigest(),
                'email': get_user_email(username),
                'created_at': time.time()
            }
            save_users(users)
        
        session['username'] = username
        session['email'] = get_user_email(username)
        return redirect(url_for('inbox'))
    
    return render_template_string(LOGIN_TEMPLATE)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/')
@login_required
def inbox():
    mail_id = request.args.get('mail_id')
    emails = session.get('email', '')
    mails = get_user_mails(emails)
    
    if mail_id:
        mail = None
        for m in mails:
            if m['id'] == mail_id:
                mail = m
                break
        if mail:
            return render_template_string(INBOX_TEMPLATE, 
                                        username=session['username'],
                                        mails=mails,
                                        mail=mail,
                                        mail_id=mail_id)
        return redirect(url_for('inbox'))
    
    return render_template_string(INBOX_TEMPLATE, 
                                username=session['username'],
                                mails=mails,
                                mail_id=None)

@app.route('/compose', methods=['GET', 'POST'])
@login_required
def compose():
    message = None
    msg_class = None
    
    if request.method == 'POST':
        from_addr = request.form.get('from_addr', '')
        to_addr = request.form.get('to_addr', '').strip()
        content = request.form.get('content', '')
        
        if not to_addr or not content:
            message = 'Заполните все поля'
            msg_class = 'error'
        elif '@domeo.com' not in to_addr:
            message = 'Email должен быть в домене @domeo.com'
            msg_class = 'error'
        else:
            # Сохраняем письмо
            mail_data = {
                'from_addr': from_addr,
                'to_addrs': [to_addr],
                'content': content,
                'timestamp': time.time(),
                'subject': ''
            }
            save_mail(to_addr, mail_data)
            
            # Также сохраняем в отправленные
            sent_dir = os.path.join(MAIL_DIR, 'sent_' + session['username'])
            os.makedirs(sent_dir, exist_ok=True)
            with open(os.path.join(sent_dir, f"{int(time.time() * 1000)}.json"), 'w') as f:
                json.dump(mail_data, f)
            
            message = 'Письмо отправлено!'
            msg_class = 'success'
    
    return render_template_string(COMPOSE_TEMPLATE,
                                username=session['username'],
                                message=message,
                                msg_class=msg_class)

@app.route('/api/send', methods=['POST'])
def api_send():
    """API для отправки писем (используется SMTP сервером)"""
    data = request.json
    if not data:
        return jsonify({'error': 'No data'}), 400
    
    to_addrs = data.get('rcpt_tos', [])
    from_addr = data.get('mail_from', 'unknown')
    content = data.get('content', '')
    
    mail_data = {
        'from_addr': from_addr,
        'to_addrs': to_addrs,
        'content': content,
        'timestamp': time.time(),
        'subject': ''
    }
    
    saved_count = 0
    for addr in to_addrs:
        save_mail(addr, mail_data)
        saved_count += 1
    
    return jsonify({'status': 'ok', 'saved': saved_count})


# ==================== ACE BOT ФУНКЦИОНАЛ ====================

def process_mail_for_bot():
    """Обработка почты ботом Ace"""
    if not os.path.exists(INBOX_FILE):
        return

    try:
        with open(INBOX_FILE, 'r') as f:
            mail_data = json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return

    content = mail_data.get('content', '')
    mail_from = mail_data.get('mail_from', 'unknown')
    rcpt_tos = mail_data.get('rcpt_tos', [])
    
    # Сохраняем письмо в общую историю (для UI бота)
    bot_history_file = '/app/inbox/bot_history.json'
    history = []
    if os.path.exists(bot_history_file):
        try:
            with open(bot_history_file, 'r') as f:
                history = json.load(f)
        except:
            pass
    
    history.append({
        'from': mail_from,
        'to': rcpt_tos,
        'content': content[:500],
        'timestamp': time.time()
    })
    
    with open(bot_history_file, 'w') as f:
        json.dump(history, f)

    # Ищем URL в письме
    urls = re.findall(r'https?://\S+', content)

    headers = {
        'Authorization': f'Bearer {ADMIN_TICKET}',
        'User-Agent': 'AceBot/1.0 (Admin)'
    }

    for url in urls:
        url = url.strip('<>').strip()
        try:
            print(f"[ACE BOT] Visiting URL: {url}")
            response = requests.get(url, headers=headers, timeout=5, allow_redirects=True)
            print(f"[ACE BOT] Response status: {response.status_code}")
        except requests.exceptions.RequestException as e:
            print(f"[ACE BOT] Failed to visit {url}: {e}")

    # Помечаем как обработанное
    with open(PROCESSED_FILE, 'w') as f:
        json.dump({'processed': True, 'time': time.time()}, f)
    
    os.remove(INBOX_FILE)

def run_bot_loop():
    """Основной цикл бота - проверяет почту каждые 2 секунды"""
    print("[ACE BOT] Started. Waiting for mail...")
    while True:
        process_mail_for_bot()
        time.sleep(2)


# ==================== SMTP СЕРВЕР ====================

def run_smtp_server():
    """Запускаем простой SMTP сервер для приема писем"""
    from aiosmtpd.controller import Controller
    
    class MailHandler:
        async def handle_DATA(self, server, session, envelope):
            mail_data = {
                'peer': session.peer,
                'mail_from': envelope.mail_from,
                'rcpt_tos': envelope.rcpt_tos,
                'content': envelope.content.decode('utf-8', errors='ignore')
            }
            
            # Сохраняем письмо для обработки ботом
            with open(INBOX_FILE, 'w') as f:
                json.dump(mail_data, f)
            
            # Также отправляем через API для сохранения в user_mails
            try:
                requests.post('http://localhost:5005/api/send', json=mail_data, timeout=2)
            except:
                pass
            
            print(f"[SMTP] Received mail from {envelope.mail_from} to {envelope.rcpt_tos}")
            return '250 Message accepted for delivery'
    
    handler = MailHandler()
    controller = Controller(handler, hostname='0.0.0.0', port=1025)
    controller.start()
    print("[SMTP] Server running on port 1025")
    
    # Держим сервер запущенным
    while True:
        time.sleep(3600)


if __name__ == '__main__':
    # Создаем директорию для писем
    os.makedirs(MAIL_DIR, exist_ok=True)
    os.makedirs('/app/inbox', exist_ok=True)
    
    # Запускаем SMTP сервер в отдельном потоке
    smtp_thread = threading.Thread(target=run_smtp_server, daemon=True)
    smtp_thread.start()
    
    # Запускаем бота в отдельном потоке
    bot_thread = threading.Thread(target=run_bot_loop, daemon=True)
    bot_thread.start()
    
    # Запускаем Flask веб-сервер для UI
    print("[WEB] Starting Fan Mail UI on port 5005...")
    app.run(host='0.0.0.0', port=5005, debug=False)
