import os
import socket
import json
import time
import threading
import requests
from flask import Flask, request, jsonify, render_template_string, make_response, send_from_directory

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

FLAG = os.environ.get('FLAG_STUDIO', 'FLAG{studio_ssrf_vulnerability}')
LLM_API_URL = os.environ.get('LLM_API_URL', 'http://llm_api:5000')
AUTH_SERVICE_URL = os.environ.get('AUTH_SERVICE_URL', 'http://auth:5000')

DATA_DIR = os.environ.get('DATA_DIR', '/data/studio')
UPLOAD_DIR = os.path.join(DATA_DIR, 'uploads')
GROUPS_FILE = os.path.join(DATA_DIR, 'groups.json')
os.makedirs(UPLOAD_DIR, exist_ok=True)

DEFAULT_GROUPS = {
    'team1': {'name': 'Team 1', 'owner': 'system', 'votes': 0, 'file': None},
    'team2': {'name': 'Team 2', 'owner': 'system', 'votes': 0, 'file': None},
    'team3': {'name': 'Team 3', 'owner': 'system', 'votes': 0, 'file': None}
}

def load_groups():
    try:
        with open(GROUPS_FILE) as f:
            data = json.load(f)
        if isinstance(data, dict) and data:
            return data
    except (OSError, ValueError):
        pass
    return {k: dict(v) for k, v in DEFAULT_GROUPS.items()}

def save_groups():
    try:
        with open(GROUPS_FILE, 'w') as f:
            json.dump(groups, f, ensure_ascii=False, indent=2)
    except OSError:
        pass

groups = load_groups()

competition_start = time.time()
COMPETITION_INTERVAL = 600
last_winner = None

def run_competition():
    global competition_start, last_winner
    while True:
        time.sleep(COMPETITION_INTERVAL)
        if not groups:
            continue
        winner_id = max(groups, key=lambda k: groups[k]['votes'])
        last_winner = {'id': winner_id, 'name': groups[winner_id]['name'], 'votes': groups[winner_id]['votes']}
        for gid in groups:
            groups[gid]['votes'] = 0
        competition_start = time.time()
        save_groups()
        print(f"Competition ended! Winner: {last_winner['name']} with {last_winner['votes']} votes")

competition_thread = threading.Thread(target=run_competition, daemon=True)
competition_thread.start()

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
main { max-width: 900px; margin: 40px auto; padding: 30px; background: #1e293b; border-radius: 12px; box-shadow: 0 4px 20px rgba(0,0,0,0.3); }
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
.vote-btn { margin: 5px; }
.group-card { background: #0f172a; padding: 15px; border-radius: 8px; margin: 10px 0; border: 1px solid #334155; }
.group-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.group-name { font-size: 18px; font-weight: bold; color: #38bdf8; }
.group-votes { color: #94a3b8; }
.timer { background: #334155; padding: 10px; border-radius: 6px; margin: 15px 0; text-align: center; }
.winner { background: #064e3b; padding: 15px; border-radius: 8px; margin: 15px 0; border: 2px solid #4ade80; }
audio { width: 100%; margin-top: 10px; }
</style>
</head>
<body>
<nav>
    <span class="brand">🔐 CTF Domeo</span>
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
<h2>Recording Studio</h2>
{% if not authenticated %}
<p class="error">Требуется авторизация. Войди через <a href="{{ base_url }}/5001" style="color:#38bdf8">Auth Service</a></p>
{% else %}
<p class="success">Авторизован как: <strong>{{ username }}</strong></p>

{% if last_winner %}
<div class="winner">
    <h3>🏆 Последний победитель</h3>
    <p><strong>{{ last_winner.name }}</strong> с {{ last_winner.votes }} голосами</p>
</div>
{% endif %}

<div class="timer">
    <h3>⏱️ До конца соревнования</h3>
    <p id="timer">{{ time_left }} секунд</p>
</div>

<h3>Создать новую группу</h3>
<form method="POST" action="/create_group" enctype="multipart/form-data">
    <input name="group_name" placeholder="Название группы" required>
    <input name="mp3_file" type="file" accept=".mp3" required>
    <button type="submit">Создать группу</button>
</form>
{% if create_error %}<p class="error">{{ create_error }}</p>{% endif %}
{% if create_success %}<p class="success">{{ create_success }}</p>{% endif %}

<h3>Голосование</h3>
{% for gid, group in groups.items() %}
<div class="group-card">
    <div class="group-header">
        <span class="group-name">{{ group.name }}</span>
        <span class="group-votes">Голоса: {{ group.votes }}</span>
    </div>
    <p style="color:#64748b; font-size:12px;">Владелец: {{ group.owner }}</p>
    {% if group.file %}
    <audio controls>
        <source src="/uploads/{{ group.file }}" type="audio/mpeg">
    </audio>
    {% endif %}
    <form method="POST" action="/vote" style="margin-top:10px;">
        <button class="vote-btn" name="team" value="{{ gid }}">Голосовать</button>
    </form>
</div>
{% endfor %}

<h3>Comment</h3>
<form method="GET" action="/generate_comment">
    <input name="url" placeholder="URL (type comment here)" size="60">
    <button type="submit">Generate</button>
</form>
<p>{{ comment_result }}</p>
{% endif %}
<script>
var timeLeft = {{ time_left }};
setInterval(function() {
    timeLeft--;
    if (timeLeft < 0) timeLeft = 600;
    document.getElementById('timer').textContent = timeLeft + ' секунд';
}, 1000);
</script>
""" + FOOTER_HTML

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

@app.route('/')
def index():
    token = request.args.get('token')
    if token:
        auth, username = check_token(token)
        if auth:
            time_left = max(0, COMPETITION_INTERVAL - int(time.time() - competition_start))
            html = render_template_string(INDEX_HTML, active='studio', authenticated=True, username=username, 
                                         groups=groups, time_left=time_left, last_winner=last_winner,
                                         create_error=None, create_success=None, comment_result="")
            resp = make_response(html)
            resp.set_cookie('auth_token', token, samesite='Lax', path='/')
            return resp
    
    token = request.cookies.get('auth_token')
    auth, username = check_token(token)
    time_left = max(0, COMPETITION_INTERVAL - int(time.time() - competition_start))
    return render_template_string(INDEX_HTML, active='studio', authenticated=auth, username=username, 
                                 groups=groups, time_left=time_left, last_winner=last_winner,
                                 create_error=None, create_success=None, comment_result="")

@app.route('/create_group', methods=['POST'])
def create_group():
    token = request.cookies.get('auth_token') or request.headers.get('Authorization', '').replace('Bearer ', '')
    auth, username = check_token(token)
    if not auth:
        return render_template_string(INDEX_HTML, active='studio', authenticated=False, username=None, 
                                     groups=groups, time_left=600, last_winner=last_winner,
                                     create_error=None, create_success=None, comment_result=""), 401
    
    group_name = request.form.get('group_name', '')
    file = request.files.get('mp3_file')
    
    if not group_name or not file:
        time_left = max(0, COMPETITION_INTERVAL - int(time.time() - competition_start))
        return render_template_string(INDEX_HTML, active='studio', authenticated=True, username=username, 
                                     groups=groups, time_left=time_left, last_winner=last_winner,
                                     create_error="Название и файл обязательны", create_success=None, comment_result="")
    
    if not file.filename.endswith('.mp3'):
        time_left = max(0, COMPETITION_INTERVAL - int(time.time() - competition_start))
        return render_template_string(INDEX_HTML, active='studio', authenticated=True, username=username, 
                                     groups=groups, time_left=time_left, last_winner=last_winner,
                                     create_error="Только .mp3 файлы", create_success=None, comment_result="")
    
    group_id = f"group_{len(groups) + 1}"
    
    filename = os.path.basename(file.filename.replace('\\', '/'))
    if not filename.lower().endswith('.mp3'):
        time_left = max(0, COMPETITION_INTERVAL - int(time.time() - competition_start))
        return render_template_string(INDEX_HTML, active='studio', authenticated=True, username=username, 
                                     groups=groups, time_left=time_left, last_winner=last_winner,
                                     create_error="Только .mp3 файлы", create_success=None, comment_result="")
    file_path = os.path.realpath(os.path.join(UPLOAD_DIR, filename))
    if not file_path.startswith(os.path.realpath(UPLOAD_DIR) + os.sep):
        time_left = max(0, COMPETITION_INTERVAL - int(time.time() - competition_start))
        return render_template_string(INDEX_HTML, active='studio', authenticated=True, username=username, 
                                     groups=groups, time_left=time_left, last_winner=last_winner,
                                     create_error="Некорректное имя файла", create_success=None, comment_result="")
    file.save(file_path)
    filename = os.path.basename(file_path)
    
    groups[group_id] = {
        'name': group_name,
        'owner': username,
        'votes': 0,
        'file': filename
    }
    save_groups()
    
    time_left = max(0, COMPETITION_INTERVAL - int(time.time() - competition_start))
    return render_template_string(INDEX_HTML, active='studio', authenticated=True, username=username, 
                                 groups=groups, time_left=time_left, last_winner=last_winner,
                                 create_error=None, create_success=f"Группа '{group_name}' создана!", comment_result="")

@app.route('/vote', methods=['POST'])
def vote():
    token = request.cookies.get('auth_token') or request.headers.get('Authorization', '').replace('Bearer ', '')
    auth, username = check_token(token)
    if not auth:
        return render_template_string(INDEX_HTML, active='studio', authenticated=False, username=None, 
                                     groups=groups, time_left=600, last_winner=last_winner,
                                     create_error=None, create_success=None, comment_result=""), 401
    
    team = request.form.get('team', '')
    if team in groups:
        groups[team]['votes'] += 1
        save_groups()
    
    time_left = max(0, COMPETITION_INTERVAL - int(time.time() - competition_start))
    return render_template_string(INDEX_HTML, active='studio', authenticated=True, username=username, 
                                 groups=groups, time_left=time_left, last_winner=last_winner,
                                 create_error=None, create_success=None, comment_result="")

@app.route('/generate_comment')
def generate_comment():
    token = request.cookies.get('auth_token') or request.args.get('token') or request.headers.get('Authorization', '').replace('Bearer ', '')
    auth, username = check_token(token)
    if not auth:
        return render_template_string(INDEX_HTML, active='studio', authenticated=False, username=None, 
                                     groups=groups, time_left=600, last_winner=last_winner,
                                     create_error=None, create_success=None, comment_result=""), 401
    
    url = request.args.get('url', '')
    if not url:
        time_left = max(0, COMPETITION_INTERVAL - int(time.time() - competition_start))
        return render_template_string(INDEX_HTML, active='studio', authenticated=True, username=username, 
                                     groups=groups, time_left=time_left, last_winner=last_winner,
                                     create_error=None, create_success=None, comment_result="URL required")
    try:
        response = requests.get(url, timeout=5)
        time_left = max(0, COMPETITION_INTERVAL - int(time.time() - competition_start))
        return render_template_string(INDEX_HTML, active='studio', authenticated=True, username=username, 
                                     groups=groups, time_left=time_left, last_winner=last_winner,
                                     create_error=None, create_success=None, comment_result=response.text[:500])
    except Exception as e:
        time_left = max(0, COMPETITION_INTERVAL - int(time.time() - competition_start))
        return render_template_string(INDEX_HTML, active='studio', authenticated=True, username=username, 
                                     groups=groups, time_left=time_left, last_winner=last_winner,
                                     create_error=None, create_success=None, comment_result=str(e))

@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)

@app.route('/flag')
def get_flag():
    return jsonify({'flag': FLAG})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)