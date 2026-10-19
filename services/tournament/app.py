import os
import socket
import sqlite3
import requests
from flask import Flask, request, jsonify, g, render_template_string, make_response

app = Flask(__name__)

# Базовый адрес для межсервисных кнопок навигации ({{ base_url }}/500x).
# Определяется автоматически при запуске контейнера: host.docker.internal
# резолвится в IP машины-хоста, где docker-compose опубликовал порты 5001-5007
# (в данном случае http://10.63.0.51). Никакой ручной настройки не требуется.
try:
    BASE_HOST = socket.gethostbyname('host.docker.internal')
except OSError:
    BASE_HOST = socket.gethostbyname(socket.gethostname())
base_url = f'http://{BASE_HOST}'

FLAG = os.environ.get('FLAG_TOURNAMENT', 'FLAG{tournament_sqli_injection}')
DATABASE = os.environ.get('DATA_DIR', '/data') + '/tournament.db'
os.makedirs(os.path.dirname(DATABASE), exist_ok=True)
AUTH_SERVICE_URL = os.environ.get('AUTH_SERVICE_URL', 'http://auth:5000')

NAV_HTML = """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>{{ title }}</title>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: 'Segoe UI', sans-serif; background: #0f172a; color: #e2e8f0; min-height: 100vh; }
nav { background: #1e293b; padding: 15px 30px; display: flex; align-items: center; gap: 10px; border-bottom: 2px solid #334155; flex-wrap: wrap; }
nav .brand { font-weight: bold; font-size: 18px; color: #38bdf8; margin-right: 20px; }
nav a { color: #cbd5e1; text-decoration: none; padding: 8px 16px; border-radius: 6px; background: #334155; transition: all 0.2s; font-size: 14px; }
nav a:hover { background: #38bdf8; color: #0f172a; }
nav a.active { background: #38bdf8; color: #0f172a; font-weight: bold; }
main { max-width: 800px; margin: 40px auto; padding: 30px; background: #1e293b; border-radius: 12px; box-shadow: 0 4px 20px rgba(0,0,0,0.3); }
h2 { color: #38bdf8; margin-bottom: 20px; border-bottom: 1px solid #334155; padding-bottom: 10px; }
h3 { color: #94a3b8; margin: 20px 0 10px; }
input, textarea { background: #0f172a; border: 1px solid #334155; color: #e2e8f0; padding: 10px; border-radius: 6px; width: 100%; margin-bottom: 10px; font-size: 14px; }
button { background: #38bdf8; color: #0f172a; border: none; padding: 10px 20px; border-radius: 6px; cursor: pointer; font-weight: bold; font-size: 14px; }
button:hover { background: #7dd3fc; }
ul { list-style: none; }
li { background: #0f172a; padding: 10px 15px; margin: 5px 0; border-radius: 6px; border-left: 3px solid #38bdf8; }
pre { background: #0f172a; padding: 15px; border-radius: 6px; overflow-x: auto; white-space: pre-wrap; }
.success { color: #4ade80; }
.error { color: #f87171; }
code { background: #0f172a; padding: 2px 6px; border-radius: 4px; font-size: 13px; }
</style>
</head>
<body>
<nav>
    <span class="brand"> CTF Domeo</span>
    <a href="{{ base_url }}/5001" class="{{ 'active' if active == 'auth' else '' }}">Auth</a>
    <a href="{{ base_url }}/5002" class="{{ 'active' if active == 'tournament' else '' }}">Tournament</a>
    <a href="{{ base_url }}/5003" class="{{ 'active' if active == 'studio' else '' }}">Studio</a>
    <a href="{{ base_url }}/5004" class="{{ 'active' if active == 'dashboard' else '' }}">Dashboard</a>
    <a href="{{ base_url }}/5007" class="{{ 'active' if active == 'llm' else '' }}">LLM API</a>
    <a href="{{ base_url }}/5006" class="{{ 'active' if active == 'mail' else '' }}">Mail</a>
</nav>
<main>
"""

FOOTER_HTML = """
</main>
</body>
</html>
"""

INDEX_HTML = NAV_HTML + """
<h2>Tournament</h2>
{% if not authenticated %}
<p class="error">Требуется авторизация. Войди через <a href="{{ base_url }}/5001" style="color:#38bdf8">Auth Service</a></p>
{% else %}
<p class="success">Авторизован как: <strong>{{ username }}</strong></p>
<h3>Поиск групп</h3>
<form method="GET" action="/search">
    <input name="name" id="name" value="{{ query or '' }}" placeholder="Название группы">
    <button type="submit">Search</button>
</form>
<h3>Результаты:</h3>
{% if searched %}
    {% if results %}
    <ul>{% for row in results %}<li>{{ row['name'] }}: {{ row['score'] }}</li>{% endfor %}</ul>
    {% else %}
    <p class="error">Ничего не найдено.</p>
    {% endif %}
{% else %}
<p style="color:#64748b">Введите название группы для поиска.</p>
{% endif %}
{% endif %}
<script>
// При сабмите переходим на /search с токеном в query, чтобы авторизация
// работала и в браузерах, которые блокируют кросс-доменные куки (SameSite).
document.querySelector('form[action="/search"]').addEventListener('submit', function(e) {
    e.preventDefault();
    var m = document.cookie.match(/(?:^|; )auth_token=([^;]*)/);
    var token = m ? decodeURIComponent(m[1]) : '';
    var name = encodeURIComponent(document.getElementById('name').value || '');
    window.location.href = '/search?name=' + name + '&token=' + encodeURIComponent(token);
});
</script>
""" + FOOTER_HTML

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    with app.app_context():
        db = get_db()
        db.execute('''CREATE TABLE IF NOT EXISTS groups (id INTEGER PRIMARY KEY, name TEXT, score INTEGER)''')
        db.execute('''INSERT OR IGNORE INTO groups (id, name, score) VALUES (1, 'Alpha Team', 100)''')
        db.execute('''INSERT OR IGNORE INTO groups (id, name, score) VALUES (2, 'Beta Squad', 85)''')
        db.execute('''INSERT OR IGNORE INTO groups (id, name, score) VALUES (3, 'Gamma Force', 90)''')
        db.commit()

def check_token(token):
    if not token:
        return False, None
    try:
        resp = requests.post(f'{AUTH_SERVICE_URL}/verify', json={'token': token}, timeout=5)
        data = resp.json()
        if data.get('valid'):
            return True, data.get('payload', {}).get('username')
    except:
        pass
    return False, None

def render_page(authenticated, username, results=None, searched=False, query='', status=200):
    html = render_template_string(
        INDEX_HTML, active='tournament', authenticated=authenticated, username=username,
        results=results or [], searched=searched, query=query)
    return html, status

@app.route('/')
def index():
    token = request.args.get('token')
    if token:
        auth, username = check_token(token)
        if auth:
            html, status = render_page(True, username)
            resp = make_response(html, status)
            resp.set_cookie('auth_token', token, samesite='Lax', path='/')
            return resp
    
    token = request.cookies.get('auth_token')
    auth, username = check_token(token)
    html, status = render_page(auth, username)
    return html, status

@app.route('/search')
def search_groups():
    token = (request.args.get('token')
             or request.cookies.get('auth_token')
             or request.headers.get('Authorization', '').replace('Bearer ', ''))
    auth, username = check_token(token)
    if not auth:
        html, status = render_page(False, None, searched=True, query=request.args.get('name', ''), status=401)
        return html, status
    
    name = request.args.get('name', '')
    db = get_db()
    query = f"SELECT * FROM groups WHERE name LIKE '%{name}%'"
    cursor = db.execute(query)
    rows = [dict(r) for r in cursor.fetchall()]
    html, status = render_page(True, username, results=rows, searched=True, query=name)
    resp = make_response(html, status)
    if request.args.get('token'):
        resp.set_cookie('auth_token', request.args.get('token'), samesite='Lax', path='/')
    return resp

@app.route('/flag')
def get_flag():
    return jsonify({'flag': FLAG})

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000)