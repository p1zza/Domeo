import base64
import hashlib
import hmac
import json
import os
import random
import re
import smtplib
import string
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests
from checklib import *

AUTH_PORT = int(os.environ.get('DOMEO_AUTH_PORT', 5001))
TOURNAMENT_PORT = int(os.environ.get('DOMEO_TOURNAMENT_PORT', 5002))
STUDIO_PORT = int(os.environ.get('DOMEO_STUDIO_PORT', 5003))
DASHBOARD_PORT = int(os.environ.get('DOMEO_DASHBOARD_PORT', 5004))
MAIL_WEB_PORT = int(os.environ.get('DOMEO_MAIL_WEB_PORT', 5006))
MAIL_SMTP_PORT = int(os.environ.get('DOMEO_MAIL_SMTP_PORT', 2525))
LLM_PORT = int(os.environ.get('DOMEO_LLM_PORT', 5007))

MAIL_DOMAIN = os.environ.get('DOMEO_MAIL_DOMAIN', 'domeo.com')
HTTP_TIMEOUT = int(os.environ.get('DOMEO_HTTP_TIMEOUT', 10))

STATE_FILE = os.environ.get('DOMEO_CHECKER_STATE', '/tmp/domeo_checker_state.json')

# Фолбэк-пароль, если состояние (state file) было потеряно между запусками чекера
FALLBACK_PASSWORD = os.environ.get('DOMEO_CHECKER_PASSWORD', 'Ch3ck3r_D0me0_P@ss!')

PING_URLS = {
    'auth': f'http://{{host}}:{AUTH_PORT}/',
    'tournament': f'http://{{host}}:{TOURNAMENT_PORT}/',
    'studio': f'http://{{host}}:{STUDIO_PORT}/',
    'dashboard': f'http://{{host}}:{DASHBOARD_PORT}/',
    'mail': f'http://{{host}}:{MAIL_WEB_PORT}/login',
    'llm_api': f'http://{{host}}:{LLM_PORT}/',
}

VULNS = {
    1: {'name': 'weak_jwt', 'service': 'auth'},
    2: {'name': 'sqli', 'service': 'tournament'},
    3: {'name': 'ssrf', 'service': 'studio'},
    4: {'name': 'qr_integrity', 'service': 'dashboard'},
    5: {'name': 'prompt_injection', 'service': 'llm_api'},
    6: {'name': 'ace_bot_xss', 'service': 'mail'},
}


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def make_jwt(payload: dict, secret: str) -> str:
    header = {'alg': 'HS256', 'typ': 'JWT'}
    h = b64url_encode(json.dumps(header, separators=(',', ':')).encode())
    p = b64url_encode(json.dumps(payload, separators=(',', ':')).encode())
    signing_input = f'{h}.{p}'.encode()
    sig = hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
    return f'{h}.{p}.{b64url_encode(sig)}'


class CheckMachine:
    def __init__(self, checker):
        self.checker = checker
        self.host = checker.host
        self.auth_url = f'http://{self.host}:{AUTH_PORT}'
        self.tournament_url = f'http://{self.host}:{TOURNAMENT_PORT}'
        self.studio_url = f'http://{self.host}:{STUDIO_PORT}'
        self.dashboard_url = f'http://{self.host}:{DASHBOARD_PORT}'
        self.mail_url = f'http://{self.host}:{MAIL_WEB_PORT}'
        self.llm_url = f'http://{self.host}:{LLM_PORT}'

    def _load_state(self):
        try:
            with open(STATE_FILE, 'r') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def _save_state_entry(self, username, entry):
        state = self._load_state()
        state[username] = entry
        with open(STATE_FILE, 'w') as f:
            json.dump(state, f)

    def ping(self):
        for name, template in PING_URLS.items():
            url = template.format(host=self.host)
            try:
                r = requests.get(url, timeout=HTTP_TIMEOUT)
            except requests.exceptions.RequestException as e:
                self.checker.cquit(Status.DOWN, f'Cannot connect to {name}', str(e))
            if r.status_code >= 500:
                self.checker.cquit(Status.DOWN, f'{name} is returning 5xx', f'{url} -> {r.status_code}')

    def get_admin_token(self):
        secret_candidates = [
            os.environ.get('DOMEO_JWT_SECRET', ''),
            'weak_secret_key_123',
            'weak_secret',
        ]
        payload = {'username': 'admin', 'role': 'admin'}
        for secret in secret_candidates:
            if not secret:
                continue
            token = make_jwt(payload, secret)
            r = requests.post(f'{self.auth_url}/verify', json={'token': token}, timeout=HTTP_TIMEOUT)
            if r.status_code == 200 and r.json().get('valid'):
                return token
        raise Exception('Could not obtain a valid admin JWT token')

    def register_user(self, username, password):
        """Регистрирует нового пользователя в Auth-сервисе Domeo.
        Если пользователь уже существует — выполняется логин под ним."""
        session = requests.Session()

        # Пробуем зарегистрироваться через форму /register
        r = session.post(
            f'{self.auth_url}/register',
            data={'username': username, 'password': password},
            timeout=HTTP_TIMEOUT,
        )
        self.checker.check_response(r, f'Cannot register user {username}')

        m = re.search(r'<code>([\w\-\.]+)</code>', r.text)
        if m:
            token = m.group(1)
            session.headers.update({'Authorization': f'Bearer {token}'})
            session.cookies.set('auth_token', token, domain=self.host, path='/')
            return session, token

        # Пользователь уже существует — логинимся с известными паролями
        candidates = []
        saved = self._load_state().get(username, {})
        for pwd in (saved.get('password'), password, FALLBACK_PASSWORD):
            if pwd and pwd not in candidates:
                candidates.append(pwd)

        last_err = ''
        for pwd in candidates:
            r = session.post(
                f'{self.auth_url}/login',
                json={'username': username, 'password': pwd},
                timeout=HTTP_TIMEOUT,
            )
            if r.status_code == 200 and r.json().get('success'):
                token = r.json()['token']
                session.headers.update({'Authorization': f'Bearer {token}'})
                session.cookies.set('auth_token', token, domain=self.host, path='/')
                return session, token
            last_err = r.text[:200]

        raise Exception(f'Cannot login as existing user {username}: {last_err}')

    def mail_login(self, username, password):
        """Логинится в веб-почте Domeo Mail под созданным пользователем."""
        session = requests.Session()
        r = session.post(
            f'{self.mail_url}/login',
            data={'username': username, 'password': password},
            timeout=HTTP_TIMEOUT,
            allow_redirects=False,
        )
        if r.status_code not in (200, 302):
            raise Exception(f'Mail login failed: {r.status_code}')
        token = session.cookies.get('auth_token')
        if token:
            session.headers.update({'Authorization': f'Bearer {token}'})
        return session

    def send_team_mail(self, from_addr, to_addr, subject, body):
        msg = MIMEMultipart()
        msg['From'] = from_addr
        msg['To'] = to_addr
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'plain'))

        with smtplib.SMTP(self.host, MAIL_SMTP_PORT, timeout=HTTP_TIMEOUT) as server:
            server.sendmail(from_addr, [to_addr], msg.as_string())

    def put_flag(self, flag_id, flag, vuln=None):
        username = f'{flag_id}_{vuln}'
        password = FALLBACK_PASSWORD
        from_addr = f'{username}@{MAIL_DOMAIN}'
        to_addr = f'{username}@{MAIL_DOMAIN}'

        # 1. Регистрируем нового пользователя под этим стендом
        #    (если пользователь уже есть — логинимся под ним)
        self.register_user(username, password)

        # 2. Отправляем письмо с флагом от имени этого пользователя на почту команды
        body = (
            f'Checker delivery. flag_id={flag_id}; vuln={vuln}\n'
            f'flag={flag}\n'
        )
        subject = f'Flag report {flag_id}'
        self.send_team_mail(from_addr, to_addr, subject, body)

        # 3. Ждём доставки в почтовый ящик команды
        session = self.mail_login(username, password)
        self._wait_for_mail(session, flag, timeout=30)

        self._save_state_entry(username, {
            'email': from_addr,
            'password': password,
            'flag': flag,
            'flag_id': flag_id,
            'vuln': vuln,
        })
        return username

    def _wait_for_mail(self, session, flag, timeout=30):
        deadline = time.time() + timeout
        while time.time() < deadline:
            messages = self.read_inbox(session)
            for msg in messages:
                if flag in msg.get('full_body', '') or flag in msg.get('preview', ''):
                    return True
            time.sleep(2)
        raise Exception('Mail was not delivered to inbox in time')

    def read_inbox(self, session):
        r = session.get(f'{self.mail_url}/inbox', timeout=HTTP_TIMEOUT)
        self.checker.check_response(r, 'Cannot load inbox')
        html = r.text

        messages = []
        row_re = re.compile(
            r'<tr[^>]*>\s*'
            r'<td[^>]*>(?P<from>.*?)</td>\s*'
            r'<td[^>]*>(?P<subject>.*?)</td>\s*'
            r'<td[^>]*>(?P<date>.*?)</td>\s*'
            r'<td[^>]*>(?P<preview>.*?)</td>',
            re.DOTALL,
        )
        for m in row_re.finditer(html):
            clean = lambda s: re.sub(r'<[^>]+>', '', s).strip()
            messages.append({
                'from': clean(m.group('from')),
                'subject': clean(m.group('subject')),
                'date': clean(m.group('date')),
                'preview': clean(m.group('preview')),
                'full_body': clean(m.group('preview')),
            })
        return messages

    def get_flag(self, flag_id, flag=None, vuln=None):
        username = f'{flag_id}_{vuln}'

        # Логинимся в почте под пользователем, созданным на этапе put
        state = self._load_state().get(username, {})
        candidates = []
        for pwd in (state.get('password'), FALLBACK_PASSWORD):
            if pwd and pwd not in candidates:
                candidates.append(pwd)

        session = None
        last_err = None
        for pwd in candidates:
            try:
                session = self.mail_login(username, pwd)
                break
            except Exception as e:
                last_err = e
        if session is None:
            raise Exception(f'Cannot login to mailbox {username}: {last_err}')

        messages = self.read_inbox(session)
        for msg in messages:
            body = msg.get('full_body', '') + '\n' + msg.get('preview', '')
            if f'flag_id={flag_id}' not in body and f'{username}@' not in body:
                continue
            match = re.search(r'flag=(\S+)', body)
            if match:
                return match.group(1)

        raise Exception('Flag not found in mailbox')


def main():
    host = os.environ.get('DOMEO_HOST', 'localhost')
    test_flag_id = 'testflag123'
    test_flag = 'FLAG{domeo_test_' + ''.join(random.choices(string.ascii_uppercase + string.digits, k=16)) + '}'

    class TestChecker:
        def __init__(self, host):
            self.host = host

        def cquit(self, status, public='', private=''):
            print(f'[Status: {status}] {public}')
            if private:
                print(f'  Private: {private}')
            raise SystemExit(0)

        def check_response(self, response, message):
            if response.status_code != 200:
                self.cquit(Status.DOWN, message, f'Status: {response.status_code}')

    checker = TestChecker(host)
    machine = CheckMachine(checker)

    print('[1] Ping...')
    machine.ping()
    print('    OK')

    print('[2] Put flag...')
    uid = machine.put_flag(test_flag_id, test_flag, vuln=6)
    print(f'    OK ({uid})')

    print('[3] Get flag...')
    got = machine.get_flag(test_flag_id, vuln=6)
    print(f'    Got: {got}')
    assert got == test_flag, 'Flags do not match'
    print('    OK')


if __name__ == '__main__':
    main()
