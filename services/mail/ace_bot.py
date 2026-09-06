# services/mail/ace_bot.py
import os
import re
import json
import time
import requests

ADMIN_TICKET = os.environ.get('ADMIN_TICKET', 'default_admin_ticket')
INBOX_FILE = '/app/inbox/new_mail.json'
FLAG = os.environ.get('FLAG_MAIL', 'FLAG{mail_ace_bot_xss_csrf}')

def process_mail():
    if not os.path.exists(INBOX_FILE):
        return
    
    try:
        with open(INBOX_FILE, 'r') as f:
            mail_data = json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return

    content = mail_data.get('content', '')
    urls = re.findall(r'https?://\S+', content)
    
    headers = {
        'Authorization': f'Bearer {ADMIN_TICKET}',
        'User-Agent': 'AceBot/1.0'
    }
    
    for url in urls:
        url = url.strip('<>')
        try:
            print(f"Ace Bot visiting: {url}")
            requests.get(url, headers=headers, timeout=5)
        except requests.exceptions.RequestException as e:
            print(f"Failed to visit {url}: {e}")
            
    os.remove(INBOX_FILE)

if __name__ == '__main__':
    print("Ace Bot started. Waiting for mail...")
    while True:
        process_mail()
        time.sleep(2)