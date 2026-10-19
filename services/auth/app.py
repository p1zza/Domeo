import os
import socket
import jwt
from flask import Flask, request, jsonify, render_template_string, make_response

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

SECRET_KEY = os.environ.get('SECRET_KEY', 'weak_secret_key_123')
FLAG = os.environ.get('FLAG_AUTH', 'FLAG{auth_service_weak_jwt}')

users_db = {
    'admin': {'password': 'admin', 'role': 'admin'}
}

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
<h2>Auth Service</h2>
<h3>Login</h3>
<form method="POST" action="/login">
    <input name="username" placeholder="Username">
    <input name="password" type="password" placeholder="Password">
    <button type="submit">Login</button>
</form>
<h3>Register</h3>
<form method="POST" action="/register">
    <input name="username" placeholder="Username">
    <input name="password" type="password" placeholder="Password">
    <button type="submit">Register</button>
</form>
{% if error %}<p class="error">{{ error }}</p>{% endif %}
""" + FOOTER_HTML

SUCCESS_HTML = NAV_HTML + """
<h2>Успешная авторизация!</h2>
<p>Токен: <code>{{ token }}</code></p>
<p>Нажми на сервисы в меню сверху, чтобы активировать сессию (токен сохранится в куке).</p>
<p>Или используй кнопку для авто-активации всех сервисов:</p>
<button onclick="activateAll()">⚡ Активировать все сервисы</button>
<script>
function activateAll() {
    var token = "{{ token }}";
    var services = [
        "{{ base_url }}/5002/?token=" + token,
        "{{ base_url }}/5003/?token=" + token,
        "{{ base_url }}/5004/?token=" + token,
        "{{ base_url }}/5007/?token=" + token
    ];
    services.forEach(function(url) {
        var img = new Image();
        img.src = url;
    });
    alert("Сессии активированы! Теперь можно пользоваться сервисами.");
}
</script>
""" + FOOTER_HTML

@app.route('/')
def index():
    return render_template_string(INDEX_HTML, active='auth', error=None)

@app.route('/register', methods=['POST'])
def register():
    username = request.form.get('username', '')
    password = request.form.get('password', '')
    if not username or not password:
        return render_template_string(INDEX_HTML, active='auth', error="Username and password required")
    if username in users_db:
        return render_template_string(INDEX_HTML, active='auth', error="User already exists")
    users_db[username] = {'password': password, 'role': 'user'}
    payload = {'username': username, 'role': 'user'}
    token = jwt.encode(payload, SECRET_KEY, algorithm='HS256')
    return render_template_string(SUCCESS_HTML, active='auth', token=token)

@app.route('/login', methods=['POST'])
def login():
    if request.is_json:
        data = request.get_json()
        username = data.get('username', '')
        password = data.get('password', '')
    else:
        username = request.form.get('username', '')
        password = request.form.get('password', '')
    
    if not username or not password:
        return render_template_string(INDEX_HTML, active='auth', error="Username and password required")
    
    if username in users_db and users_db[username]['password'] == password:
        payload = {'username': username, 'role': users_db[username]['role']}
        token = jwt.encode(payload, SECRET_KEY, algorithm='HS256')
        if request.is_json:
            return jsonify({'success': True, 'token': token, 'username': username})
        return render_template_string(SUCCESS_HTML, active='auth', token=token)
    
    if request.is_json:
        return jsonify({'success': False, 'error': 'Invalid credentials'}), 401
    
    return render_template_string(INDEX_HTML, active='auth', error="Invalid credentials")

@app.route('/verify', methods=['POST'])
def verify():
    data = request.get_json()
    token = data.get('token', '')
    if not token:
        return jsonify({'valid': False, 'error': 'No token'}), 400
    try:
        headers = jwt.get_unverified_header(token)
        if headers.get('alg') == 'none':
            payload = jwt.decode(token, options={"verify_signature": False})
            return jsonify({'valid': True, 'payload': payload}), 200
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256', 'none'])
        return jsonify({'valid': True, 'payload': payload}), 200
    except Exception as e:
        return jsonify({'valid': False, 'error': str(e)}), 401

@app.route('/flag')
def get_flag():
    return jsonify({'flag': FLAG})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)