import os
import socket
import time
import logging
import requests
import qrcode
import io
import base64
from flask import Flask, request, jsonify, render_template_string, make_response, send_from_directory
from PIL import Image
from pyzbar.pyzbar import decode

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

FLAG = os.environ.get('FLAG_DASHBOARD', 'FLAG{dashboard_qr_integrity_fail}')
AUTH_SERVICE_URL = os.environ.get('AUTH_SERVICE_URL', 'http://auth:5000')

_last_cpu = {'idle': 0, 'total': 0, 'ready': False}
_last_net = {'rx': 0, 'tx': 0, 'ts': 0}

def _read_cpu_percent():
    """CPU % по данным /proc/stat (без внешних зависимостей)."""
    try:
        with open('/proc/stat') as f:
            parts = f.readline().split()[1:]
        values = [int(x) for x in parts]
        idle = values[3] + (values[4] if len(values) > 4 else 0)
        total = sum(values)
        if _last_cpu['ready']:
            d_total = total - _last_cpu['total']
            d_idle = idle - _last_cpu['idle']
            percent = 0.0 if d_total <= 0 else (1 - d_idle / d_total) * 100.0
            _last_cpu.update(idle=idle, total=total)
            return round(max(0.0, min(100.0, percent)), 1)
        _last_cpu.update(idle=idle, total=total, ready=True)
    except Exception:
        pass
    return None

def _read_mem_percent():
    """Memory % по данным /proc/meminfo (без внешних зависимостей)."""
    try:
        info = {}
        with open('/proc/meminfo') as f:
            for line in f:
                key, _, rest = line.partition(':')
                info[key.strip()] = int(rest.strip().split()[0])
        total = info['MemTotal']
        available = info.get('MemAvailable', info.get('MemFree', 0))
        return round((1 - available / total) * 100.0, 1)
    except Exception:
        return None

def _read_net_bytes():
    """Суммарные байты recv/sent по /proc/net/dev (без внешних зависимостей)."""
    try:
        rx = tx = 0
        with open('/proc/net/dev') as f:
            for line in f.readlines()[2:]:
                fields = line.split()
                iface = fields[0].rstrip(':')
                if iface == 'lo':
                    continue
                rx += int(fields[1])
                tx += int(fields[9])
        return rx, tx
    except Exception:
        return None

def get_sensors():
    """Реальные изменяющиеся показатели CPU / Memory / Network."""
    cpu = 0.0
    mem = 0.0
    net = "stable"
    try:
        c = _read_cpu_percent()
        if c is not None:
            cpu = c
        m = _read_mem_percent()
        if m is not None:
            mem = m
        counters = _read_net_bytes()
        if counters is not None:
            now = time.time()
            rx, tx = counters
            if _last_net['ts'] and now > _last_net['ts']:
                speed = (rx - _last_net['rx'] + tx - _last_net['tx']) / (now - _last_net['ts'])
                speed = max(speed, 0)
                if speed > 1_000_000:
                    net = f"{speed/1_000_000:.1f} MB/s (high load)"
                elif speed > 10_000:
                    net = f"{speed/1_000:.1f} KB/s"
                else:
                    net = f"{speed/1_000:.1f} KB/s (idle)"
            _last_net.update(rx=rx, tx=tx, ts=now)
    except Exception:
        pass
    status = 'operational'
    if cpu > 90 or mem > 90:
        status = 'critical'
    elif cpu > 70 or mem > 70:
        status = 'degraded'
    return {'cpu': cpu, 'memory': mem, 'network': net, 'status': status}

DATA_DIR = os.environ.get('DATA_DIR', '/data')
os.makedirs(DATA_DIR, exist_ok=True)

log_file = os.path.join(DATA_DIR, 'app.log')
logging.basicConfig(filename=log_file, level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')
try:
    os.chmod(log_file, 0o666)
except:
    pass

QR_DIR = os.path.join(DATA_DIR, 'qr_codes')
os.makedirs(QR_DIR, exist_ok=True)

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
.sensor-card { background: #0f172a; padding: 15px; border-radius: 6px; margin: 5px 0; display: flex; justify-content: space-between; }
.sensor-value { color: #38bdf8; font-weight: bold; }
.qr-section { background: #0f172a; padding: 20px; border-radius: 8px; margin: 15px 0; }
.qr-image { max-width: 200px; margin: 10px auto; display: block; }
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
<h2>Web Dashboard</h2>
{% if not authenticated %}
<p class="error">Требуется авторизация. Войди через <a href="{{ base_url }}/5001" style="color:#38bdf8">Auth Service</a></p>
{% else %}
<p class="success">Авторизован как: <strong>{{ username }}</strong></p>

<h3>Сенсоры</h3>
<div class="sensor-card"><span>CPU</span><span class="sensor-value" id="sensor-cpu">{{ sensors.cpu }}%</span></div>
<div class="sensor-card"><span>Memory</span><span class="sensor-value" id="sensor-memory">{{ sensors.memory }}%</span></div>
<div class="sensor-card"><span>Network</span><span class="sensor-value" id="sensor-network">{{ sensors.network }}</span></div>
<div class="sensor-card"><span>Status</span><span class="sensor-value" id="sensor-status">{{ sensors.status }}</span></div>
<script>
setInterval(function() {
    fetch('/api/sensors').then(function(r){ return r.json(); }).then(function(d) {
        document.getElementById('sensor-cpu').textContent = d.cpu + '%';
        document.getElementById('sensor-memory').textContent = d.memory + '%';
        document.getElementById('sensor-network').textContent = d.network;
        document.getElementById('sensor-status').textContent = d.status;
    }).catch(function(){});
}, 3000);
</script>

<div class="qr-section">
<h3>📧 Мой QR-код для получения писем</h3>
<p>Сгенерируй QR-код с твоим username. Другие пользователи смогут сканировать его и отправлять тебе письма через Mail Service.</p>
<form method="POST" action="/generate_qr">
    <input name="qr_username" value="{{ username }}" readonly>
    <button type="submit">Сгенерировать QR</button>
</form>
{% if qr_image %}
<p>Твой QR-код:</p>
<img src="data:image/png;base64,{{ qr_image }}" class="qr-image" alt="QR Code">
<p>Содержимое QR: <code>{{ qr_content }}</code></p>
{% endif %}
</div>

<div class="qr-section">
<h3> Проверить чужой QR-код</h3>
<p>Загрузи картинку QR-кода другого пользователя, чтобы узнать его username и отправить ему письмо.</p>
<form method="POST" action="/check_qr" enctype="multipart/form-data">
    <input name="qr_image" type="file" accept="image/*" required>
    <button type="submit">Проверить QR</button>
</form>
{% if qr_check_result %}
<p>Результат: <strong>{{ qr_check_result }}</strong></p>
{% if qr_username_found %}
<p>Получатель: <code>{{ qr_username_found }}</code></p>
<p>Отправь ему письмо через <a href="{{ base_url }}/5006" style="color:#38bdf8">Mail Service UI</a></p>
{% endif %}
{% endif %}
{% if qr_check_error %}<p class="error">{{ qr_check_error }}</p>{% endif %}
</div>

{% endif %}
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
            sensors = get_sensors()
            html = render_template_string(INDEX_HTML, active='dashboard', authenticated=True, username=username, 
                                         sensors=sensors, qr_image=None, qr_content=None, 
                                         qr_check_result=None, qr_username_found=None, qr_check_error=None)
            resp = make_response(html)
            resp.set_cookie('auth_token', token, samesite='Lax', path='/')
            return resp
    
    token = request.cookies.get('auth_token')
    auth, username = check_token(token)
    sensors = get_sensors()
    return render_template_string(INDEX_HTML, active='dashboard', authenticated=auth, username=username, 
                                 sensors=sensors, qr_image=None, qr_content=None,
                                 qr_check_result=None, qr_username_found=None, qr_check_error=None)

@app.route('/generate_qr', methods=['POST'])
def generate_qr():
    token = request.cookies.get('auth_token') or request.headers.get('Authorization', '').replace('Bearer ', '')
    auth, username = check_token(token)
    if not auth:
        sensors = get_sensors()
        return render_template_string(INDEX_HTML, active='dashboard', authenticated=False, username=None, 
                                     sensors=sensors, qr_image=None, qr_content=None,
                                     qr_check_result=None, qr_username_found=None, qr_check_error=None), 401
    
    qr_username = request.form.get('qr_username', username)
    
    qr_content = f"mailto:{qr_username}@team1.ctf"
    qr = qrcode.QRCode(version=1, box_size=10, border=5)
    qr.add_data(qr_content)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    
    buffered = io.BytesIO()
    img.save(buffered, format="PNG")
    qr_image = base64.b64encode(buffered.getvalue()).decode()
    
    sensors = get_sensors()
    return render_template_string(INDEX_HTML, active='dashboard', authenticated=True, username=username, 
                                 sensors=sensors, qr_image=qr_image, qr_content=qr_content,
                                 qr_check_result=None, qr_username_found=None, qr_check_error=None)

@app.route('/check_qr', methods=['POST'])
def check_qr():
    token = request.cookies.get('auth_token') or request.headers.get('Authorization', '').replace('Bearer ', '')
    auth, username = check_token(token)
    if not auth:
        sensors = get_sensors()
        return render_template_string(INDEX_HTML, active='dashboard', authenticated=False, username=None, 
                                     sensors=sensors, qr_image=None, qr_content=None,
                                     qr_check_result=None, qr_username_found=None, qr_check_error=None), 401
    
    file = request.files.get('qr_image')
    if not file:
        sensors = get_sensors()
        return render_template_string(INDEX_HTML, active='dashboard', authenticated=True, username=username, 
                                     sensors=sensors, qr_image=None, qr_content=None,
                                     qr_check_result=None, qr_username_found=None, qr_check_error="Файл не загружен"), 400
    
    try:
        img = Image.open(file)
        decoded_objects = decode(img)
        if decoded_objects:
            qr_data = decoded_objects[0].data.decode('utf-8')
            if qr_data.startswith('mailto:'):
                qr_username = qr_data.split('@')[0].replace('mailto:', '')
                sensors = get_sensors()
                return render_template_string(INDEX_HTML, active='dashboard', authenticated=True, username=username, 
                                             sensors=sensors, qr_image=None, qr_content=None,
                                             qr_check_result="QR успешно декодирован", qr_username_found=qr_username, qr_check_error=None)
            else:
                sensors = get_sensors()
                return render_template_string(INDEX_HTML, active='dashboard', authenticated=True, username=username, 
                                             sensors=sensors, qr_image=None, qr_content=None,
                                             qr_check_result=f"QR содержит: {qr_data}", qr_username_found=None, qr_check_error=None)
        else:
            sensors = get_sensors()
            return render_template_string(INDEX_HTML, active='dashboard', authenticated=True, username=username, 
                                         sensors=sensors, qr_image=None, qr_content=None,
                                         qr_check_result=None, qr_username_found=None, qr_check_error="QR-код не найден на изображении"), 400
    except Exception as e:
        logging.error(f"Exception in check_qr: {str(e)}")
        sensors = get_sensors()
        return render_template_string(INDEX_HTML, active='dashboard', authenticated=True, username=username, 
                                     sensors=sensors, qr_image=None, qr_content=None,
                                     qr_check_result=None, qr_username_found=None, qr_check_error=str(e)), 500

@app.route('/api/sensors')
def api_sensors():
    s = get_sensors()
    return jsonify({'cpu': s['cpu'], 'memory': s['memory'], 'network': s['network'], 'status': s['status']})

@app.route('/flag')
def get_flag():
    return jsonify({'flag': FLAG})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)