import os
import re
import json
import time
import threading
import requests

ADMIN_TICKET = os.environ.get('ADMIN_TICKET', 'default_admin_ticket')
INBOX_FILE = '/app/inbox/new_mail.json'
FLAG = os.environ.get('FLAG_MAIL', 'FLAG{mail_ace_bot_xss_csrf}')
PROCESSED_FILE = '/app/inbox/processed.json'

def process_mail():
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
    
    # Сохраняем письмо в историю
    history_file = '/app/inbox/mail_history.json'
    history = []
    if os.path.exists(history_file):
        try:
            with open(history_file, 'r') as f:
                history = json.load(f)
        except:
            pass
    
    history.append({
        'from': mail_from,
        'to': rcpt_tos,
        'content': content[:500],
        'timestamp': time.time()
    })
    
    with open(history_file, 'w') as f:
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
        process_mail()
        time.sleep(2)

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
    # Запускаем SMTP сервер в отдельном потоке
    smtp_thread = threading.Thread(target=run_smtp_server, daemon=True)
    smtp_thread.start()
    
    # Запускаем бота в основном потоке
    run_bot_loop()
