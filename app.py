from flask import Flask, request, redirect, session, jsonify, render_template_string, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_socketio import SocketIO, emit, join_room
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import secrets
import os
import json

app = Flask(__name__)
app.config['SECRET_KEY'] = secrets.token_hex(32)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///chat.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
db = SQLAlchemy(app)
socketio = SocketIO(app, cors_allowed_origins='*', async_mode='threading')

# ==================== MODELS ====================
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Chat(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user1_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    user2_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    messages = db.relationship('Message', backref='chat', lazy=True, cascade='all, delete-orphan')

class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    chat_id = db.Column(db.Integer, db.ForeignKey('chat.id'), nullable=False)
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    is_read = db.Column(db.Boolean, default=False)
    is_deleted = db.Column(db.Boolean, default=False)

class Group(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(255))
    creator_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    members = db.relationship('GroupMember', backref='group', lazy=True, cascade='all, delete-orphan')
    messages = db.relationship('GroupMessage', backref='group', lazy=True, cascade='all, delete-orphan')

class GroupMember(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    joined_at = db.Column(db.DateTime, default=datetime.utcnow)

class GroupMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False)
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False)
    sender = db.relationship('User', foreign_keys=[sender_id])

# ==================== PWA FILES ====================
MANIFEST_JSON = '''{
  "name": "ChatApp",
  "short_name": "ChatApp",
  "description": "Aplikasi chat realtime",
  "start_url": "/dashboard",
  "display": "standalone",
  "background_color": "#0f0f1a",
  "theme_color": "#7c3aed",
  "orientation": "portrait-primary",
  "icons": [
    {
      "src": "/static/icon-192.png",
      "sizes": "192x192",
      "type": "image/png",
      "purpose": "any maskable"
    },
    {
      "src": "/static/icon-512.png",
      "sizes": "512x512",
      "type": "image/png",
      "purpose": "any maskable"
    }
  ]
}'''

SERVICE_WORKER_JS = """
const CACHE_NAME = 'chatapp-v1';
const STATIC_ASSETS = ['/login', '/static/icon-192.png'];

self.addEventListener('install', e => {
  e.waitUntil(
    caches.open(CACHE_NAME).then(cache => cache.addAll(STATIC_ASSETS).catch(()=>{}))
  );
  self.skipWaiting();
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys =>
    Promise.all(keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k)))
  ));
  self.clients.claim();
});

self.addEventListener('fetch', e => {
  // Hanya cache GET request, bukan socket/API
  if (e.request.method !== 'GET') return;
  if (e.request.url.includes('/socket.io')) return;
  e.respondWith(
    fetch(e.request).catch(() => caches.match(e.request))
  );
});
"""

# ==================== TEMPLATES ====================
LOGIN_HTML = r'''<!DOCTYPE html>
<html lang="id"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<meta name="theme-color" content="#7c3aed">
<link rel="manifest" href="/manifest.json">
<title>Login — ChatApp</title>
<link href="https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=DM+Sans:wght@400;500;600&display=swap" rel="stylesheet">
<style>
*{margin:0;padding:0;box-sizing:border-box;}
body{font-family:'DM Sans',sans-serif;min-height:100vh;display:flex;align-items:center;justify-content:center;
     background:#0f0f1a;overflow:hidden;}
.bg{position:fixed;inset:0;z-index:0;}
.blob{position:absolute;border-radius:50%;filter:blur(80px);opacity:0.18;}
.blob1{width:500px;height:500px;background:#7c3aed;top:-100px;left:-100px;animation:float1 8s ease-in-out infinite;}
.blob2{width:400px;height:400px;background:#a855f7;bottom:-80px;right:-80px;animation:float2 10s ease-in-out infinite;}
.blob3{width:300px;height:300px;background:#3b82f6;top:50%;left:50%;transform:translate(-50%,-50%);animation:float3 7s ease-in-out infinite;}
@keyframes float1{0%,100%{transform:translate(0,0) scale(1);}50%{transform:translate(30px,20px) scale(1.05);}}
@keyframes float2{0%,100%{transform:translate(0,0) scale(1);}50%{transform:translate(-20px,30px) scale(1.08);}}
@keyframes float3{0%,100%{transform:translate(-50%,-50%) scale(1);}50%{transform:translate(-50%,-50%) scale(1.1);}}
.card{position:relative;z-index:1;background:rgba(255,255,255,0.04);backdrop-filter:blur(24px);
      border:1px solid rgba(255,255,255,0.09);padding:52px 44px;border-radius:28px;
      width:100%;max-width:420px;box-shadow:0 32px 64px rgba(0,0,0,0.5);animation:slideup .5s ease;}
@keyframes slideup{from{opacity:0;transform:translateY(20px);}to{opacity:1;transform:translateY(0);}}
.logo{text-align:center;margin-bottom:36px;}
.logo-icon{font-size:52px;margin-bottom:10px;display:block;}
.logo h1{color:white;font-family:'Syne',sans-serif;font-size:28px;font-weight:800;letter-spacing:-0.5px;}
.logo p{color:rgba(255,255,255,0.4);font-size:14px;margin-top:5px;}
.form-group{margin-bottom:20px;}
label{display:block;color:rgba(255,255,255,0.5);font-size:11px;font-weight:600;
      margin-bottom:8px;letter-spacing:1.2px;text-transform:uppercase;}
input{width:100%;padding:14px 18px;background:rgba(255,255,255,0.06);
      border:1.5px solid rgba(255,255,255,0.09);border-radius:14px;color:white;
      font-size:15px;font-family:'DM Sans',sans-serif;transition:all .2s;}
input::placeholder{color:rgba(255,255,255,0.2);}
input:focus{outline:none;border-color:#7c3aed;background:rgba(124,58,237,0.1);
            box-shadow:0 0 0 4px rgba(124,58,237,0.12);}
.btn{width:100%;padding:15px;background:linear-gradient(135deg,#7c3aed,#a855f7);color:white;border:none;
     border-radius:14px;font-size:15px;font-weight:700;cursor:pointer;font-family:'Syne',sans-serif;
     letter-spacing:.4px;margin-top:6px;transition:all .2s;position:relative;overflow:hidden;}
.btn::after{content:'';position:absolute;inset:0;background:rgba(255,255,255,0);transition:background .2s;}
.btn:hover::after{background:rgba(255,255,255,0.08);}
.btn:hover{transform:translateY(-1px);box-shadow:0 10px 30px rgba(124,58,237,0.4);}
.alert{background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.25);color:#fca5a5;
       padding:13px 16px;border-radius:12px;margin-bottom:20px;font-size:14px;}
.link{text-align:center;margin-top:26px;color:rgba(255,255,255,0.3);font-size:14px;}
.link a{color:#c084fc;text-decoration:none;font-weight:600;}
.pwa-hint{text-align:center;margin-top:14px;color:rgba(255,255,255,0.2);font-size:12px;}
</style></head><body>
<div class="bg"><div class="blob blob1"></div><div class="blob blob2"></div><div class="blob blob3"></div></div>
<div class="card">
  <div class="logo"><span class="logo-icon">💬</span><h1>ChatApp</h1><p>Masuk ke akunmu</p></div>
  {% if error %}<div class="alert">⚠️ {{ error }}</div>{% endif %}
  <form method="POST">
    <div class="form-group"><label>Username</label>
      <input type="text" name="username" placeholder="Masukkan username" required autofocus></div>
    <div class="form-group"><label>Password</label>
      <input type="password" name="password" placeholder="Masukkan password" required></div>
    <button type="submit" class="btn">Masuk →</button>
  </form>
  <div class="link">Belum punya akun? <a href="/register">Daftar sekarang</a></div>
  <div class="pwa-hint">💡 Tambahkan ke layar utama untuk pengalaman seperti aplikasi</div>
</div>
<script>
if('serviceWorker' in navigator){
  navigator.serviceWorker.register('/sw.js').catch(()=>{});
}
</script>
</body></html>'''

REGISTER_HTML = r'''<!DOCTYPE html>
<html lang="id"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<meta name="theme-color" content="#7c3aed">
<link rel="manifest" href="/manifest.json">
<title>Daftar — ChatApp</title>
<link href="https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=DM+Sans:wght@400;500;600&display=swap" rel="stylesheet">
<style>
*{margin:0;padding:0;box-sizing:border-box;}
body{font-family:'DM Sans',sans-serif;min-height:100vh;display:flex;align-items:center;justify-content:center;
     background:#0f0f1a;overflow:hidden;}
.bg{position:fixed;inset:0;z-index:0;}
.blob{position:absolute;border-radius:50%;filter:blur(80px);opacity:0.18;}
.blob1{width:500px;height:500px;background:#0891b2;top:-100px;right:-100px;animation:float1 8s ease-in-out infinite;}
.blob2{width:400px;height:400px;background:#7c3aed;bottom:-80px;left:-80px;animation:float2 10s ease-in-out infinite;}
@keyframes float1{0%,100%{transform:translate(0,0);}50%{transform:translate(-20px,20px);}}
@keyframes float2{0%,100%{transform:translate(0,0);}50%{transform:translate(20px,-20px);}}
.card{position:relative;z-index:1;background:rgba(255,255,255,0.04);backdrop-filter:blur(24px);
      border:1px solid rgba(255,255,255,0.09);padding:52px 44px;border-radius:28px;
      width:100%;max-width:420px;box-shadow:0 32px 64px rgba(0,0,0,0.5);animation:slideup .5s ease;}
@keyframes slideup{from{opacity:0;transform:translateY(20px);}to{opacity:1;transform:translateY(0);}}
.logo{text-align:center;margin-bottom:36px;}
.logo-icon{font-size:52px;margin-bottom:10px;display:block;}
.logo h1{color:white;font-family:'Syne',sans-serif;font-size:28px;font-weight:800;letter-spacing:-0.5px;}
.logo p{color:rgba(255,255,255,0.4);font-size:14px;margin-top:5px;}
.form-group{margin-bottom:20px;}
label{display:block;color:rgba(255,255,255,0.5);font-size:11px;font-weight:600;
      margin-bottom:8px;letter-spacing:1.2px;text-transform:uppercase;}
input{width:100%;padding:14px 18px;background:rgba(255,255,255,0.06);
      border:1.5px solid rgba(255,255,255,0.09);border-radius:14px;color:white;
      font-size:15px;font-family:'DM Sans',sans-serif;transition:all .2s;}
input::placeholder{color:rgba(255,255,255,0.2);}
input:focus{outline:none;border-color:#0891b2;background:rgba(8,145,178,0.1);
            box-shadow:0 0 0 4px rgba(8,145,178,0.12);}
.btn{width:100%;padding:15px;background:linear-gradient(135deg,#0891b2,#3b82f6);color:white;border:none;
     border-radius:14px;font-size:15px;font-weight:700;cursor:pointer;font-family:'Syne',sans-serif;
     margin-top:6px;transition:all .2s;}
.btn:hover{transform:translateY(-1px);box-shadow:0 10px 30px rgba(8,145,178,0.4);}
.alert{background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.25);color:#fca5a5;
       padding:13px 16px;border-radius:12px;margin-bottom:20px;font-size:14px;}
.hint{color:rgba(255,255,255,0.2);font-size:12px;margin-top:5px;}
.link{text-align:center;margin-top:26px;color:rgba(255,255,255,0.3);font-size:14px;}
.link a{color:#67e8f9;text-decoration:none;font-weight:600;}
</style></head><body>
<div class="bg"><div class="blob blob1"></div><div class="blob blob2"></div></div>
<div class="card">
  <div class="logo"><span class="logo-icon">🚀</span><h1>Buat Akun</h1><p>Bergabung dengan ChatApp</p></div>
  {% if error %}<div class="alert">⚠️ {{ error }}</div>{% endif %}
  <form method="POST">
    <div class="form-group"><label>Username</label>
      <input type="text" name="username" placeholder="Pilih username unik" required autofocus minlength="3" maxlength="30">
      <div class="hint">3–30 karakter</div></div>
    <div class="form-group"><label>Password</label>
      <input type="password" name="password" placeholder="Min. 6 karakter" required minlength="6"></div>
    <button type="submit" class="btn">Buat Akun →</button>
  </form>
  <div class="link">Sudah punya akun? <a href="/login">Login di sini</a></div>
</div>
<script>
if('serviceWorker' in navigator){
  navigator.serviceWorker.register('/sw.js').catch(()=>{});
}
</script>
</body></html>'''

DASHBOARD_HTML = r'''<!DOCTYPE html>
<html lang="id"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<meta name="theme-color" content="#7c3aed">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="manifest" href="/manifest.json">
<title>Dashboard — ChatApp</title>
<link href="https://fonts.googleapis.com/css2?family=Syne:wght@600;700;800&family=DM+Sans:wght@400;500;600&display=swap" rel="stylesheet">
<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.2/socket.io.min.js"></script>
<style>
*{margin:0;padding:0;box-sizing:border-box;}
body{font-family:'DM Sans',sans-serif;background:#0f0f1a;color:white;height:100vh;display:flex;overflow:hidden;}
/* ---- Sidebar ---- */
.sidebar{width:320px;background:#13131f;border-right:1px solid rgba(255,255,255,0.05);
         display:flex;flex-direction:column;flex-shrink:0;}
.sidebar-top{padding:18px 16px 0;background:#16162a;border-bottom:1px solid rgba(255,255,255,0.05);}
.user-row{display:flex;align-items:center;gap:12px;margin-bottom:16px;}
.av{width:42px;height:42px;border-radius:14px;background:linear-gradient(135deg,#7c3aed,#a855f7);
    display:flex;align-items:center;justify-content:center;font-weight:800;font-size:17px;
    font-family:'Syne',sans-serif;flex-shrink:0;}
.av.grp{background:linear-gradient(135deg,#0891b2,#3b82f6);border-radius:50%;}
.av.sm{width:36px;height:36px;font-size:13px;border-radius:10px;}
.uname{font-weight:700;font-size:15px;font-family:'Syne',sans-serif;}
.ustatus{font-size:11px;color:rgba(255,255,255,0.3);margin-top:2px;}
.logout{background:rgba(239,68,68,0.12);color:#fca5a5;border:1px solid rgba(239,68,68,0.2);
        padding:6px 12px;border-radius:8px;font-size:12px;font-weight:600;cursor:pointer;text-decoration:none;}
.tabs{display:flex;gap:2px;margin:0 -2px;}
.tab{flex:1;padding:11px 4px;background:none;border:none;color:rgba(255,255,255,0.3);
     font-size:11px;font-weight:700;cursor:pointer;border-radius:8px 8px 0 0;
     border-bottom:2px solid transparent;transition:all .2s;letter-spacing:.5px;font-family:'Syne',sans-serif;}
.tab.active{color:#c084fc;border-bottom-color:#7c3aed;background:rgba(124,58,237,0.08);}
.search{padding:12px;}
.search input{width:100%;padding:9px 14px;background:rgba(255,255,255,0.05);
              border:1.5px solid rgba(255,255,255,0.07);border-radius:10px;
              color:white;font-size:13px;font-family:'DM Sans',sans-serif;}
.search input::placeholder{color:rgba(255,255,255,0.18);}
.search input:focus{outline:none;border-color:#7c3aed;}
.list{flex:1;overflow-y:auto;}
.list::-webkit-scrollbar{width:3px;}
.list::-webkit-scrollbar-thumb{background:rgba(255,255,255,0.07);border-radius:3px;}
.pane{display:none;} .pane.active{display:block;}
.item{display:flex;align-items:center;gap:11px;padding:13px 14px;cursor:pointer;
      border-bottom:1px solid rgba(255,255,255,0.03);text-decoration:none;transition:background .15s;}
.item:hover{background:rgba(255,255,255,0.03);}
.iname{font-weight:600;font-size:13px;color:white;margin-bottom:3px;}
.iprev{font-size:12px;color:rgba(255,255,255,0.28);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:180px;}
.new-btn{display:flex;align-items:center;gap:8px;margin:10px 12px;padding:10px 14px;
         background:rgba(124,58,237,0.1);border:1.5px dashed rgba(124,58,237,0.25);
         border-radius:10px;color:#c084fc;font-size:13px;font-weight:600;cursor:pointer;text-decoration:none;}
.new-btn:hover{background:rgba(124,58,237,0.18);}
.empty{padding:40px 20px;text-align:center;color:rgba(255,255,255,0.15);font-size:13px;}
/* NEW badge for new user */
.new-badge{background:rgba(16,185,129,0.2);color:#34d399;font-size:10px;font-weight:700;
           padding:2px 7px;border-radius:20px;border:1px solid rgba(52,211,153,0.3);
           letter-spacing:.5px;animation:fadein .4s ease;}
@keyframes fadein{from{opacity:0;transform:scale(0.8);}to{opacity:1;transform:scale(1);}}
/* Main area */
.main{flex:1;display:flex;align-items:center;justify-content:center;}
.welcome{text-align:center;color:rgba(255,255,255,0.12);}
.welcome-icon{font-size:64px;margin-bottom:16px;filter:grayscale(1);}
.welcome h2{font-size:20px;font-weight:700;margin-bottom:6px;color:rgba(255,255,255,0.2);
            font-family:'Syne',sans-serif;}
.welcome p{font-size:13px;}
/* Toast notification */
.toast{position:fixed;bottom:24px;left:50%;transform:translateX(-50%) translateY(20px);
       background:#1e1e35;border:1px solid rgba(52,211,153,0.3);color:#34d399;
       padding:12px 20px;border-radius:12px;font-size:13px;font-weight:600;
       opacity:0;transition:all .3s;z-index:999;pointer-events:none;white-space:nowrap;
       box-shadow:0 8px 24px rgba(0,0,0,0.4);}
.toast.show{opacity:1;transform:translateX(-50%) translateY(0);}
</style></head><body>
<div class="sidebar">
  <div class="sidebar-top">
    <div class="user-row">
      <div class="av">{{ username[0].upper() }}</div>
      <div style="flex:1"><div class="uname">{{ username }}</div><div class="ustatus">🟢 Online</div></div>
      <a href="/logout" class="logout">Keluar</a>
    </div>
    <div class="tabs">
      <button class="tab active" onclick="sw('chats',this)">💬 CHAT</button>
      <button class="tab" onclick="sw('groups',this)">👥 GRUP</button>
      <button class="tab" onclick="sw('users',this)">👤 USER</button>
    </div>
  </div>
  <div class="search"><input type="text" placeholder="🔍 Cari..." oninput="filter(this.value)"></div>
  <div class="list">
    <div id="chats" class="pane active">
      {% for c in chats %}
      <a href="/chat/{{ c.id }}" class="item" data-n="{{ c.other_user }}">
        <div class="av sm">{{ c.other_user[0].upper() }}</div>
        <div style="flex:1;min-width:0"><div class="iname">{{ c.other_user }}</div>
        <div class="iprev">{{ c.last_message }}</div></div>
      </a>
      {% else %}<div class="empty">📭 Belum ada chat</div>{% endfor %}
    </div>
    <div id="groups" class="pane">
      <a href="/create_group" class="new-btn">➕ Buat Grup Baru</a>
      {% for g in groups %}
      <a href="/group/{{ g.id }}" class="item" data-n="{{ g.name }}">
        <div class="av sm grp">{{ g.name[0].upper() }}</div>
        <div style="flex:1;min-width:0">
          <div class="iname">{{ g.name }} <span style="font-size:10px;color:rgba(255,255,255,0.2);">{{ g.member_count }} anggota</span></div>
          <div class="iprev">{{ g.last_message }}</div>
        </div>
      </a>
      {% else %}<div class="empty">👥 Belum ada grup</div>{% endfor %}
    </div>
    <!-- ✅ Tab USER: diisi server, diupdate realtime via Socket.IO -->
    <div id="users" class="pane">
      {% for u in users %}
      <a href="/start_chat/{{ u.id }}" class="item" data-n="{{ u.username }}" data-uid="{{ u.id }}">
        <div class="av sm">{{ u.username[0].upper() }}</div>
        <div style="flex:1"><div class="iname">{{ u.username }}</div>
        <div class="iprev">Mulai percakapan</div></div>
      </a>
      {% endfor %}
    </div>
  </div>
</div>
<div class="main">
  <div class="welcome">
    <div class="welcome-icon">💬</div>
    <h2>Selamat datang, {{ username }}!</h2>
    <p>Pilih percakapan dari sidebar untuk mulai chat</p>
  </div>
</div>
<div class="toast" id="toast"></div>
<script>
const CURRENT_USER = {{ username|tojson }};

// ✅ Socket.IO untuk realtime user baru
const socket = io({transports:['websocket','polling']});
socket.emit('join_dashboard');

// ✅ Event: user baru register
socket.on('new_user', data => {
  // Cek apakah user sudah ada di list (hindari duplikat)
  if(document.querySelector('[data-uid="'+data.id+'"]')) return;
  // Jangan tambahkan diri sendiri
  if(data.username === CURRENT_USER) return;

  const userPane = document.getElementById('users');
  // Hapus pesan "empty" kalau ada
  const empty = userPane.querySelector('.empty');
  if(empty) empty.remove();

  // Buat elemen user baru
  const a = document.createElement('a');
  a.href = '/start_chat/'+data.id;
  a.className = 'item';
  a.dataset.n = data.username;
  a.dataset.uid = data.id;
  a.innerHTML = `
    <div class="av sm">${data.username[0].toUpperCase()}</div>
    <div style="flex:1">
      <div class="iname">${escHtml(data.username)} <span class="new-badge">BARU</span></div>
      <div class="iprev">Mulai percakapan</div>
    </div>`;
  userPane.prepend(a);

  // Tampilkan toast notifikasi
  showToast('👋 ' + data.username + ' baru saja bergabung!');
});

function escHtml(s){
  return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

function showToast(msg){
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.classList.add('show');
  setTimeout(()=>t.classList.remove('show'), 3500);
}

function sw(name,el){
  document.querySelectorAll('.pane').forEach(p=>p.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));
  document.getElementById(name).classList.add('active');
  el.classList.add('active');
}
function filter(q){
  document.querySelectorAll('.item').forEach(i=>{
    i.style.display=(i.dataset.n||'').toLowerCase().includes(q.toLowerCase())?'':'none';
  });
}
</script></body></html>'''

CREATE_GROUP_HTML = r'''<!DOCTYPE html>
<html lang="id"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<meta name="theme-color" content="#7c3aed">
<link rel="manifest" href="/manifest.json">
<title>Buat Grup — ChatApp</title>
<link href="https://fonts.googleapis.com/css2?family=Syne:wght@700;800&family=DM+Sans:wght@400;500;600&display=swap" rel="stylesheet">
<style>
*{margin:0;padding:0;box-sizing:border-box;}
body{font-family:'DM Sans',sans-serif;min-height:100vh;display:flex;align-items:center;
     justify-content:center;background:#0f0f1a;}
.card{background:#13131f;border:1px solid rgba(255,255,255,0.06);padding:44px;border-radius:24px;
      width:100%;max-width:480px;box-shadow:0 24px 48px rgba(0,0,0,0.4);}
h2{color:white;font-size:22px;margin-bottom:28px;font-family:'Syne',sans-serif;font-weight:800;}
label{display:block;color:rgba(255,255,255,0.45);font-size:11px;font-weight:600;
      margin-bottom:8px;letter-spacing:1.2px;text-transform:uppercase;}
input,textarea{width:100%;padding:13px 16px;background:rgba(255,255,255,0.05);
               border:1.5px solid rgba(255,255,255,0.08);border-radius:12px;color:white;
               font-size:14px;font-family:'DM Sans',sans-serif;transition:all .2s;margin-bottom:20px;}
textarea{resize:vertical;min-height:90px;}
input:focus,textarea:focus{outline:none;border-color:#7c3aed;background:rgba(124,58,237,0.07);}
input::placeholder,textarea::placeholder{color:rgba(255,255,255,0.18);}
.btn{width:100%;padding:13px;background:linear-gradient(135deg,#7c3aed,#a855f7);color:white;border:none;
     border-radius:12px;font-size:15px;font-weight:700;cursor:pointer;margin-bottom:10px;transition:all .2s;
     font-family:'Syne',sans-serif;}
.btn:hover{opacity:.9;transform:translateY(-1px);}
.back{display:block;text-align:center;color:rgba(255,255,255,0.3);font-size:14px;text-decoration:none;margin-top:6px;}
.back:hover{color:rgba(255,255,255,0.6);}
.alert{background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.25);color:#fca5a5;
       padding:12px 16px;border-radius:10px;margin-bottom:20px;font-size:14px;}
</style></head><body>
<div class="card">
  <h2>👥 Buat Grup Baru</h2>
  {% if error %}<div class="alert">⚠️ {{ error }}</div>{% endif %}
  <form method="POST">
    <label>Nama Grup</label>
    <input type="text" name="name" placeholder="Nama grup kamu..." required maxlength="100">
    <label>Deskripsi (opsional)</label>
    <textarea name="description" placeholder="Tentang grup ini..."></textarea>
    <button type="submit" class="btn">Buat Grup ✓</button>
  </form>
  <a href="/dashboard" class="back">← Kembali ke Dashboard</a>
</div></body></html>'''

CHAT_HTML = r'''<!DOCTYPE html>
<html lang="id"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<meta name="theme-color" content="#13131f">
<meta name="apple-mobile-web-app-capable" content="yes">
<link rel="manifest" href="/manifest.json">
<title>Chat dengan {{ other_user }}</title>
<link href="https://fonts.googleapis.com/css2?family=Syne:wght@700;800&family=DM+Sans:wght@400;500;600&display=swap" rel="stylesheet">
<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.2/socket.io.min.js"></script>
<style>
*{margin:0;padding:0;box-sizing:border-box;}
body{font-family:'DM Sans',sans-serif;background:#0f0f1a;color:white;height:100vh;
     display:flex;flex-direction:column;overflow:hidden;}
.header{background:#13131f;border-bottom:1px solid rgba(255,255,255,0.05);padding:14px 20px;
        display:flex;align-items:center;gap:14px;flex-shrink:0;}
.back{color:rgba(255,255,255,0.3);text-decoration:none;font-size:20px;padding:4px 8px;border-radius:8px;}
.back:hover{background:rgba(255,255,255,0.06);color:white;}
.av{width:40px;height:40px;border-radius:12px;background:linear-gradient(135deg,#7c3aed,#a855f7);
    display:flex;align-items:center;justify-content:center;font-weight:800;font-size:16px;
    font-family:'Syne',sans-serif;flex-shrink:0;}
.hname{font-weight:700;font-size:16px;font-family:'Syne',sans-serif;}
.hstatus{font-size:12px;color:rgba(255,255,255,0.3);margin-top:2px;}
.chat-area{flex:1;overflow-y:auto;padding:20px;display:flex;flex-direction:column;gap:6px;}
.chat-area::-webkit-scrollbar{width:3px;}
.chat-area::-webkit-scrollbar-thumb{background:rgba(255,255,255,0.07);border-radius:3px;}
.row{display:flex;align-items:flex-end;gap:7px;}
.row.sent{flex-direction:row-reverse;}
.av-sm{width:26px;height:26px;border-radius:8px;background:linear-gradient(135deg,#7c3aed,#a855f7);
       display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:800;
       font-family:'Syne',sans-serif;flex-shrink:0;}
.bubble{max-width:66%;padding:10px 14px;border-radius:16px;font-size:14px;line-height:1.55;
        word-break:break-word;position:relative;}
.row.sent .bubble{background:linear-gradient(135deg,#7c3aed,#9333ea);border-bottom-right-radius:4px;}
.row.recv .bubble{background:#1c1c2e;border-bottom-left-radius:4px;color:rgba(255,255,255,0.85);}
.meta{display:flex;align-items:center;gap:4px;margin-top:5px;justify-content:flex-end;}
.mtime{font-size:10px;color:rgba(255,255,255,0.3);}
.tick{font-size:12px;color:rgba(255,255,255,0.3);}
.tick.read{color:#60a5fa;}
.del-text{font-style:italic;color:rgba(255,255,255,0.25);font-size:13px;}
.actions{display:none;position:absolute;top:-34px;right:0;background:#1c1c2e;
         border:1px solid rgba(255,255,255,0.08);border-radius:8px;padding:4px;z-index:10;}
.bubble:hover .actions{display:flex;}
.del-btn{background:none;border:none;color:#f87171;font-size:12px;padding:4px 8px;
         border-radius:5px;cursor:pointer;white-space:nowrap;}
.del-btn:hover{background:rgba(239,68,68,0.12);}
.input-bar{background:#13131f;border-top:1px solid rgba(255,255,255,0.05);
           padding:14px 20px;display:flex;gap:10px;align-items:center;flex-shrink:0;}
#inp{flex:1;padding:12px 18px;background:rgba(255,255,255,0.05);
     border:1.5px solid rgba(255,255,255,0.08);border-radius:24px;color:white;
     font-size:14px;font-family:'DM Sans',sans-serif;transition:all .2s;}
#inp:focus{outline:none;border-color:#7c3aed;background:rgba(124,58,237,0.07);}
#inp::placeholder{color:rgba(255,255,255,0.2);}
#sbtn{background:linear-gradient(135deg,#7c3aed,#a855f7);color:white;border:none;
      width:44px;height:44px;border-radius:50%;font-size:18px;cursor:pointer;
      display:flex;align-items:center;justify-content:center;transition:all .2s;flex-shrink:0;}
#sbtn:hover{transform:scale(1.07);box-shadow:0 4px 15px rgba(124,58,237,0.4);}
#sbtn:disabled{opacity:.4;transform:none;cursor:not-allowed;}
.typing{font-size:12px;color:rgba(255,255,255,0.25);padding:3px 20px;min-height:20px;}
</style></head><body>
<div class="header">
  <a href="/dashboard" class="back">←</a>
  <div class="av">{{ other_user[0].upper() }}</div>
  <div style="flex:1">
    <div class="hname">{{ other_user }}</div>
    <div class="hstatus" id="sts">🟢 Online</div>
  </div>
</div>
<div class="chat-area" id="ca">
  {% for m in messages %}
  <div class="row {% if m.sender_id == user_id %}sent{% else %}recv{% endif %}" data-id="{{ m.id }}">
    {% if m.sender_id != user_id %}<div class="av-sm">{{ other_user[0].upper() }}</div>{% endif %}
    <div class="bubble">
      {% if m.is_deleted %}<span class="del-text">🚫 Pesan dihapus</span>
      {% else %}{{ m.content | e }}
        {% if m.sender_id == user_id %}
        <div class="actions"><button class="del-btn" onclick="delMsg({{ m.id }})">🗑️ Hapus</button></div>
        {% endif %}
      {% endif %}
      <div class="meta"><span class="mtime">{{ m.timestamp.strftime('%H:%M') }}</span>
        {% if m.sender_id == user_id %}
        <span class="tick {% if m.is_read %}read{% endif %}">{% if m.is_read %}✓✓{% else %}✓{% endif %}</span>
        {% endif %}
      </div>
    </div>
  </div>
  {% endfor %}
</div>
<div class="typing" id="typ"></div>
<div class="input-bar">
  <input type="text" id="inp" placeholder="Ketik pesan..." autocomplete="off" maxlength="2000">
  <button id="sbtn">➤</button>
</div>
<script>
const CID={{ chat_id }},MID={{ user_id }},MNAME={{ session_username|tojson }},OTHER={{ other_user|tojson }};
const ca=document.getElementById('ca'),inp=document.getElementById('inp'),
      sbtn=document.getElementById('sbtn'),typ=document.getElementById('typ');
const socket=io({transports:['websocket','polling']});
socket.emit('join_chat',{room:'chat_'+CID});
socket.on('new_message',d=>{if(d.chat_id===CID)addMsg(d);});
socket.on('message_deleted',d=>{
  const r=ca.querySelector('[data-id="'+d.msg_id+'"]');
  if(r)r.querySelector('.bubble').innerHTML='<span class="del-text">🚫 Pesan dihapus</span><div class="meta"></div>';
});
socket.on('typing',d=>{
  if(d.user!==MNAME){typ.textContent=d.user+' sedang mengetik...';
  clearTimeout(window._tt);window._tt=setTimeout(()=>typ.textContent='',2000);}
});
socket.on('read_receipt',d=>{
  if(d.chat_id===CID)ca.querySelectorAll('.row.sent .tick').forEach(t=>{t.textContent='✓✓';t.classList.add('read');});
});
function sd(f=false){const ab=ca.scrollHeight-ca.scrollTop-ca.clientHeight<80;if(f||ab)ca.scrollTop=ca.scrollHeight;}
sd(true);
function e(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
function addMsg(m){
  if(ca.querySelector('[data-id="'+m.id+'"]'))return;
  const s=m.sender_id===MID;
  const av=!s?'<div class="av-sm">'+e(OTHER[0].toUpperCase())+'</div>':'';
  const act=s?'<div class="actions"><button class="del-btn" onclick="delMsg('+m.id+')">🗑️ Hapus</button></div>':'';
  const tick=s?'<span class="tick">✓</span>':'';
  const r=document.createElement('div');
  r.className='row '+(s?'sent':'recv'); r.dataset.id=m.id;
  r.innerHTML=av+'<div class="bubble">'+e(m.content)+act+'<div class="meta"><span class="mtime">'+e(m.timestamp)+'</span>'+tick+'</div></div>';
  ca.appendChild(r); sd();
}
inp.addEventListener('input',()=>{socket.emit('typing',{room:'chat_'+CID,user:MNAME});});
async function send(){
  const c=inp.value.trim(); if(!c)return; sbtn.disabled=true;
  const fd=new FormData(); fd.append('content',c);
  try{const r=await fetch('/chat/'+CID+'/send',{method:'POST',body:fd});if(r.ok)inp.value='';}catch(e){}
  sbtn.disabled=false; inp.focus();
}
async function delMsg(id){
  if(!confirm('Hapus pesan ini?'))return;
  const fd=new FormData(); fd.append('msg_id',id);
  await fetch('/chat/'+CID+'/delete',{method:'POST',body:fd});
}
sbtn.addEventListener('click',send);
inp.addEventListener('keypress',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send();}});
</script></body></html>'''

GROUP_HTML = r'''<!DOCTYPE html>
<html lang="id"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<meta name="theme-color" content="#13131f">
<meta name="apple-mobile-web-app-capable" content="yes">
<link rel="manifest" href="/manifest.json">
<title>{{ group_name }}</title>
<link href="https://fonts.googleapis.com/css2?family=Syne:wght@700;800&family=DM+Sans:wght@400;500;600&display=swap" rel="stylesheet">
<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.2/socket.io.min.js"></script>
<style>
*{margin:0;padding:0;box-sizing:border-box;}
body{font-family:'DM Sans',sans-serif;background:#0f0f1a;color:white;height:100vh;display:flex;overflow:hidden;}
.sidebar{width:220px;background:#13131f;border-right:1px solid rgba(255,255,255,0.05);
         display:flex;flex-direction:column;flex-shrink:0;}
.grp-info{padding:16px;border-bottom:1px solid rgba(255,255,255,0.05);}
.grp-av{width:44px;height:44px;border-radius:50%;background:linear-gradient(135deg,#0891b2,#3b82f6);
        display:flex;align-items:center;justify-content:center;font-weight:800;font-size:18px;
        font-family:'Syne',sans-serif;margin-bottom:10px;}
.grp-name{font-weight:800;font-size:15px;font-family:'Syne',sans-serif;margin-bottom:3px;}
.grp-desc{font-size:11px;color:rgba(255,255,255,0.28);line-height:1.4;}
.members-title{padding:12px 16px 6px;font-size:10px;font-weight:700;color:rgba(255,255,255,0.3);
               letter-spacing:1px;text-transform:uppercase;}
.member-item{display:flex;align-items:center;gap:9px;padding:9px 16px;}
.m-av{width:30px;height:30px;border-radius:8px;background:linear-gradient(135deg,#7c3aed,#a855f7);
      display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:800;
      font-family:'Syne',sans-serif;flex-shrink:0;}
.m-name{font-size:13px;color:rgba(255,255,255,0.75);}
.m-crown{font-size:10px;margin-left:3px;}
.invite-section{padding:12px 16px;border-top:1px solid rgba(255,255,255,0.05);margin-top:auto;}
.invite-title{font-size:10px;font-weight:700;color:rgba(255,255,255,0.25);letter-spacing:1px;
              text-transform:uppercase;margin-bottom:8px;}
.invite-btn{display:block;padding:7px 12px;background:rgba(8,145,178,0.12);
            border:1px solid rgba(8,145,178,0.2);border-radius:8px;color:#67e8f9;
            font-size:12px;text-decoration:none;margin-bottom:6px;transition:background .15s;}
.invite-btn:hover{background:rgba(8,145,178,0.2);}
.leave-form button{width:100%;padding:7px;background:rgba(239,68,68,0.1);
                   border:1px solid rgba(239,68,68,0.2);border-radius:8px;color:#fca5a5;
                   font-size:12px;cursor:pointer;transition:background .15s;}
.leave-form button:hover{background:rgba(239,68,68,0.18);}
.chat-wrap{flex:1;display:flex;flex-direction:column;overflow:hidden;}
.header{background:#13131f;border-bottom:1px solid rgba(255,255,255,0.05);
        padding:14px 20px;display:flex;align-items:center;gap:12px;flex-shrink:0;}
.back{color:rgba(255,255,255,0.3);text-decoration:none;font-size:20px;padding:4px 8px;border-radius:8px;}
.back:hover{background:rgba(255,255,255,0.06);color:white;}
.chat-area{flex:1;overflow-y:auto;padding:20px;display:flex;flex-direction:column;gap:6px;}
.chat-area::-webkit-scrollbar{width:3px;}
.chat-area::-webkit-scrollbar-thumb{background:rgba(255,255,255,0.07);border-radius:3px;}
.row{display:flex;align-items:flex-end;gap:7px;}
.row.sent{flex-direction:row-reverse;}
.av-sm{width:26px;height:26px;border-radius:8px;background:linear-gradient(135deg,#0891b2,#3b82f6);
       display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:800;
       font-family:'Syne',sans-serif;flex-shrink:0;}
.bubble{max-width:60%;padding:10px 14px;border-radius:16px;font-size:14px;line-height:1.55;
        word-break:break-word;position:relative;}
.row.sent .bubble{background:linear-gradient(135deg,#0891b2,#3b82f6);border-bottom-right-radius:4px;}
.row.recv .bubble{background:#1c1c2e;border-bottom-left-radius:4px;}
.sname{font-size:10px;font-weight:700;color:rgba(255,255,255,0.4);margin-bottom:4px;font-family:'Syne',sans-serif;}
.meta{display:flex;align-items:center;gap:4px;margin-top:5px;justify-content:flex-end;}
.mtime{font-size:10px;color:rgba(255,255,255,0.3);}
.del-text{font-style:italic;color:rgba(255,255,255,0.25);font-size:13px;}
.actions{display:none;position:absolute;top:-34px;right:0;background:#1c1c2e;
         border:1px solid rgba(255,255,255,0.08);border-radius:8px;padding:4px;z-index:10;}
.bubble:hover .actions{display:flex;}
.del-btn{background:none;border:none;color:#f87171;font-size:12px;padding:4px 8px;
         border-radius:5px;cursor:pointer;}
.del-btn:hover{background:rgba(239,68,68,0.12);}
.input-bar{background:#13131f;border-top:1px solid rgba(255,255,255,0.05);
           padding:14px 20px;display:flex;gap:10px;align-items:center;flex-shrink:0;}
#inp{flex:1;padding:12px 18px;background:rgba(255,255,255,0.05);
     border:1.5px solid rgba(255,255,255,0.08);border-radius:24px;color:white;
     font-size:14px;font-family:'DM Sans',sans-serif;transition:all .2s;}
#inp:focus{outline:none;border-color:#0891b2;background:rgba(8,145,178,0.07);}
#inp::placeholder{color:rgba(255,255,255,0.2);}
#sbtn{background:linear-gradient(135deg,#0891b2,#3b82f6);color:white;border:none;
      width:44px;height:44px;border-radius:50%;font-size:18px;cursor:pointer;
      display:flex;align-items:center;justify-content:center;transition:all .2s;flex-shrink:0;}
#sbtn:hover{transform:scale(1.07);box-shadow:0 4px 15px rgba(8,145,178,0.4);}
#sbtn:disabled{opacity:.4;transform:none;cursor:not-allowed;}
.typing{font-size:12px;color:rgba(255,255,255,0.25);padding:3px 20px;min-height:20px;}
</style></head><body>
<div class="sidebar">
  <div class="grp-info">
    <a href="/dashboard" style="color:rgba(255,255,255,0.3);text-decoration:none;font-size:13px;">← Dashboard</a>
    <div style="margin-top:12px;"></div>
    <div class="grp-av">{{ group_name[0].upper() }}</div>
    <div class="grp-name">{{ group_name }}</div>
    {% if group_desc %}<div class="grp-desc">{{ group_desc }}</div>{% endif %}
  </div>
  <div class="members-title">Anggota ({{ members|length }})</div>
  {% for m in members %}
  <div class="member-item">
    <div class="m-av">{{ m.username[0].upper() }}</div>
    <div class="m-name">{{ m.username }}{% if m.id == creator_id %}<span class="m-crown">👑</span>{% endif %}</div>
  </div>
  {% endfor %}
  {% if is_creator and non_members %}
  <div class="invite-section">
    <div class="invite-title">Undang</div>
    {% for u in non_members %}
    <a href="/group/{{ group_id }}/invite/{{ u.id }}" class="invite-btn">+ {{ u.username }}</a>
    {% endfor %}
  </div>
  {% elif not is_creator %}
  <div class="invite-section">
    <form class="leave-form" method="POST" action="/group/{{ group_id }}/leave"
          onsubmit="return confirm('Yakin keluar dari grup?')">
      <button type="submit">🚪 Keluar Grup</button>
    </form>
  </div>
  {% endif %}
</div>
<div class="chat-wrap">
  <div class="header">
    <div style="font-weight:800;font-size:16px;font-family:'Syne',sans-serif;">{{ group_name }}</div>
  </div>
  <div class="chat-area" id="ca">
    {% for m in messages %}
    <div class="row {% if m.sender_id == user_id %}sent{% else %}recv{% endif %}" data-id="{{ m.id }}">
      {% if m.sender_id != user_id %}<div class="av-sm">{{ m.sender_name[0].upper() }}</div>{% endif %}
      <div class="bubble">
        {% if m.sender_id != user_id %}<div class="sname">{{ m.sender_name }}</div>{% endif %}
        {% if m.is_deleted %}<span class="del-text">🚫 Pesan dihapus</span>
        {% else %}{{ m.content | e }}
          {% if m.sender_id == user_id %}
          <div class="actions"><button class="del-btn" onclick="delMsg({{ m.id }})">🗑️ Hapus</button></div>
          {% endif %}
        {% endif %}
        <div class="meta"><span class="mtime">{{ m.timestamp.strftime('%H:%M') }}</span></div>
      </div>
    </div>
    {% endfor %}
  </div>
  <div class="typing" id="typ"></div>
  <div class="input-bar">
    <input type="text" id="inp" placeholder="Ketik pesan ke grup..." autocomplete="off" maxlength="2000">
    <button id="sbtn">➤</button>
  </div>
</div>
<script>
const GID={{ group_id }},MID={{ user_id }},MNAME={{ session_username|tojson }};
const ca=document.getElementById('ca'),inp=document.getElementById('inp'),
      sbtn=document.getElementById('sbtn'),typ=document.getElementById('typ');
const socket=io({transports:['websocket','polling']});
socket.emit('join_group',{room:'group_'+GID});
socket.on('new_group_message',d=>{if(d.group_id===GID)addMsg(d);});
socket.on('message_deleted',d=>{
  const r=ca.querySelector('[data-id="'+d.msg_id+'"]');
  if(r)r.querySelector('.bubble').innerHTML='<span class="del-text">🚫 Pesan dihapus</span><div class="meta"></div>';
});
socket.on('typing',d=>{
  if(d.user!==MNAME){typ.textContent=d.user+' sedang mengetik...';
  clearTimeout(window._tt);window._tt=setTimeout(()=>typ.textContent='',2000);}
});
function sd(f=false){const ab=ca.scrollHeight-ca.scrollTop-ca.clientHeight<80;if(f||ab)ca.scrollTop=ca.scrollHeight;}
sd(true);
function e(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
function addMsg(m){
  if(ca.querySelector('[data-id="'+m.id+'"]'))return;
  const s=m.sender_id===MID;
  const av=!s?'<div class="av-sm">'+e(m.sender_name[0].toUpperCase())+'</div>':'';
  const sn=!s?'<div class="sname">'+e(m.sender_name)+'</div>':'';
  const act=s?'<div class="actions"><button class="del-btn" onclick="delMsg('+m.id+')">🗑️ Hapus</button></div>':'';
  const r=document.createElement('div');
  r.className='row '+(s?'sent':'recv'); r.dataset.id=m.id;
  r.innerHTML=av+'<div class="bubble">'+sn+e(m.content)+act+'<div class="meta"><span class="mtime">'+e(m.timestamp)+'</span></div></div>';
  ca.appendChild(r); sd();
}
inp.addEventListener('input',()=>{socket.emit('typing',{room:'group_'+GID,user:MNAME});});
async function send(){
  const c=inp.value.trim(); if(!c)return; sbtn.disabled=true;
  const fd=new FormData(); fd.append('content',c);
  try{const r=await fetch('/group/'+GID+'/send',{method:'POST',body:fd});if(r.ok)inp.value='';}catch(e){}
  sbtn.disabled=false; inp.focus();
}
async function delMsg(id){
  if(!confirm('Hapus pesan ini?'))return;
  const fd=new FormData(); fd.append('msg_id',id);
  await fetch('/group/'+GID+'/delete',{method:'POST',body:fd});
}
sbtn.addEventListener('click',send);
inp.addEventListener('keypress',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send();}});
</script></body></html>'''

# ==================== PWA ROUTES ====================
@app.route('/manifest.json')
def manifest():
    return app.response_class(MANIFEST_JSON, mimetype='application/json')

@app.route('/sw.js')
def service_worker():
    return app.response_class(SERVICE_WORKER_JS, mimetype='application/javascript')

# ==================== SOCKET EVENTS ====================
@socketio.on('join_chat')
def handle_join_chat(data):
    join_room(data['room'])

@socketio.on('join_group')
def handle_join_group(data):
    join_room(data['room'])

@socketio.on('typing')
def handle_typing(data):
    emit('typing', {'user': data['user']}, to=data['room'], include_self=False)

# ✅ BARU: join room dashboard agar bisa terima event new_user
@socketio.on('join_dashboard')
def handle_join_dashboard():
    join_room('dashboard')

# ==================== ROUTES ====================
@app.route('/')
def index():
    return redirect('/dashboard' if 'user_id' in session else '/login')

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        u = User.query.filter_by(username=request.form.get('username','')).first()
        if u and check_password_hash(u.password, request.form.get('password','')):
            session['user_id'] = u.id
            session['username'] = u.username
            return redirect('/dashboard')
        return render_template_string(LOGIN_HTML, error='Username atau password salah!')
    return render_template_string(LOGIN_HTML, error=None)

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username','').strip()
        password = request.form.get('password','')
        if len(username) < 3:
            return render_template_string(REGISTER_HTML, error='Username minimal 3 karakter!')
        if len(password) < 6:
            return render_template_string(REGISTER_HTML, error='Password minimal 6 karakter!')
        if User.query.filter_by(username=username).first():
            return render_template_string(REGISTER_HTML, error='Username sudah dipakai!')
        u = User(username=username, password=generate_password_hash(password))
        db.session.add(u)
        db.session.commit()
        # ✅ PERBAIKAN UTAMA: emit event new_user ke semua yang ada di dashboard
        socketio.emit('new_user', {'id': u.id, 'username': u.username}, to='dashboard')
        session['user_id'] = u.id
        session['username'] = u.username
        return redirect('/dashboard')
    return render_template_string(REGISTER_HTML, error=None)

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect('/login')
    cuid = session['user_id']
    # Chats
    chats_raw = Chat.query.filter(
        (Chat.user1_id == cuid) | (Chat.user2_id == cuid)
    ).all()
    chats = []
    for c in chats_raw:
        other_id = c.user2_id if c.user1_id == cuid else c.user1_id
        other = User.query.get(other_id)
        if not other: continue
        last = Message.query.filter_by(chat_id=c.id).order_by(Message.timestamp.desc()).first()
        last_msg = ''
        if last:
            last_msg = '🚫 Pesan dihapus' if last.is_deleted else (last.content[:40]+'...' if len(last.content)>40 else last.content)
        chats.append({'id': c.id, 'other_user': other.username, 'last_message': last_msg})
    # Groups
    member_of = GroupMember.query.filter_by(user_id=cuid).all()
    groups = []
    for gm in member_of:
        g = Group.query.get(gm.group_id)
        if not g: continue
        last = GroupMessage.query.filter_by(group_id=g.id).order_by(GroupMessage.timestamp.desc()).first()
        last_msg = ''
        if last:
            last_msg = '🚫 Pesan dihapus' if last.is_deleted else (last.content[:35]+'...' if len(last.content)>35 else last.content)
        groups.append({'id': g.id, 'name': g.name, 'member_count': len(g.members), 'last_message': last_msg})
    # Users
    users = User.query.filter(User.id != cuid).order_by(User.created_at.desc()).all()
    return render_template_string(DASHBOARD_HTML,
        username=session['username'], chats=chats, groups=groups, users=users)

@app.route('/start_chat/<int:other_id>')
def start_chat(other_id):
    if 'user_id' not in session:
        return redirect('/login')
    cuid = session['user_id']
    existing = Chat.query.filter(
        ((Chat.user1_id==cuid)&(Chat.user2_id==other_id)) |
        ((Chat.user1_id==other_id)&(Chat.user2_id==cuid))
    ).first()
    if not existing:
        existing = Chat(user1_id=cuid, user2_id=other_id)
        db.session.add(existing); db.session.commit()
    return redirect(f'/chat/{existing.id}')

@app.route('/chat/<int:chat_id>')
def chat_room(chat_id):
    if 'user_id' not in session:
        return redirect('/login')
    cuid = session['user_id']
    chat = Chat.query.get_or_404(chat_id)
    if cuid not in (chat.user1_id, chat.user2_id):
        return redirect('/dashboard')
    other = User.query.get(chat.user2_id if chat.user1_id == cuid else chat.user1_id)
    messages = Message.query.filter_by(chat_id=chat_id).order_by(Message.timestamp).all()
    Message.query.filter_by(chat_id=chat_id, is_read=False).filter(
        Message.sender_id != cuid).update({'is_read': True})
    db.session.commit()
    socketio.emit('read_receipt', {'chat_id': chat_id}, to=f'chat_{chat_id}')
    return render_template_string(CHAT_HTML, chat_id=chat_id, other_user=other.username,
                                  messages=messages, user_id=cuid,
                                  session_username=session['username'])

@app.route('/chat/<int:chat_id>/send', methods=['POST'])
def send_message(chat_id):
    if 'user_id' not in session:
        return jsonify({'success': False}), 401
    content = request.form.get('content', '').strip()
    if not content or len(content) > 2000:
        return jsonify({'success': False}), 400
    msg = Message(chat_id=chat_id, sender_id=session['user_id'], content=content)
    db.session.add(msg); db.session.commit()
    socketio.emit('new_message', {
        'chat_id': chat_id, 'id': msg.id,
        'sender_id': msg.sender_id, 'content': content,
        'timestamp': msg.timestamp.strftime('%H:%M'),
        'is_read': False, 'is_deleted': False
    }, to=f'chat_{chat_id}')
    return jsonify({'success': True})

@app.route('/chat/<int:chat_id>/delete', methods=['POST'])
def delete_message(chat_id):
    if 'user_id' not in session:
        return jsonify({'success': False}), 401
    msg = Message.query.get_or_404(request.form.get('msg_id'))
    if msg.sender_id != session['user_id'] or msg.chat_id != chat_id:
        return jsonify({'success': False}), 403
    msg.is_deleted = True; db.session.commit()
    socketio.emit('message_deleted', {'msg_id': msg.id}, to=f'chat_{chat_id}')
    return jsonify({'success': True})

@app.route('/create_group', methods=['GET', 'POST'])
def create_group():
    if 'user_id' not in session:
        return redirect('/login')
    if request.method == 'POST':
        name = request.form.get('name', '').strip()[:100]
        desc = request.form.get('description', '').strip()[:255]
        if not name:
            return render_template_string(CREATE_GROUP_HTML, error='Nama grup wajib diisi!')
        g = Group(name=name, description=desc, creator_id=session['user_id'])
        db.session.add(g); db.session.commit()
        db.session.add(GroupMember(group_id=g.id, user_id=session['user_id']))
        db.session.commit()
        return redirect(f'/group/{g.id}')
    return render_template_string(CREATE_GROUP_HTML)

@app.route('/group/<int:group_id>')
def group_room(group_id):
    if 'user_id' not in session:
        return redirect('/login')
    group = Group.query.get_or_404(group_id)
    cuid = session['user_id']
    if not GroupMember.query.filter_by(group_id=group_id, user_id=cuid).first():
        return redirect('/dashboard')
    msgs = GroupMessage.query.filter_by(group_id=group_id).order_by(GroupMessage.timestamp).all()
    messages = [{'id': m.id, 'sender_id': m.sender_id, 'sender_name': m.sender.username,
                 'content': m.content, 'is_deleted': m.is_deleted, 'timestamp': m.timestamp}
                for m in msgs]
    members_raw = GroupMember.query.filter_by(group_id=group_id).all()
    members = [User.query.get(m.user_id) for m in members_raw]
    member_ids = {m.user_id for m in members_raw}
    non_members = User.query.filter(User.id != cuid, ~User.id.in_(member_ids)).all()
    return render_template_string(GROUP_HTML,
        group_id=group.id, group_name=group.name, group_desc=group.description,
        messages=messages, members=members, non_members=non_members,
        is_creator=(group.creator_id == cuid), creator_id=group.creator_id,
        user_id=cuid, session_username=session['username'])

@app.route('/group/<int:group_id>/send', methods=['POST'])
def send_group_message(group_id):
    if 'user_id' not in session:
        return jsonify({'success': False}), 401
    cuid = session['user_id']
    if not GroupMember.query.filter_by(group_id=group_id, user_id=cuid).first():
        return jsonify({'success': False}), 403
    content = request.form.get('content', '').strip()
    if not content or len(content) > 2000:
        return jsonify({'success': False}), 400
    msg = GroupMessage(group_id=group_id, sender_id=cuid, content=content)
    db.session.add(msg); db.session.commit()
    socketio.emit('new_group_message', {
        'group_id': group_id, 'id': msg.id,
        'sender_id': msg.sender_id, 'sender_name': session['username'],
        'content': content, 'timestamp': msg.timestamp.strftime('%H:%M'),
        'is_deleted': False
    }, to=f'group_{group_id}')
    return jsonify({'success': True})

@app.route('/group/<int:group_id>/delete', methods=['POST'])
def delete_group_message(group_id):
    if 'user_id' not in session:
        return jsonify({'success': False}), 401
    msg = GroupMessage.query.get_or_404(request.form.get('msg_id'))
    if msg.sender_id != session['user_id'] or msg.group_id != group_id:
        return jsonify({'success': False}), 403
    msg.is_deleted = True; db.session.commit()
    socketio.emit('message_deleted', {'msg_id': msg.id}, to=f'group_{group_id}')
    return jsonify({'success': True})

@app.route('/group/<int:group_id>/invite/<int:user_id>')
def invite_to_group(group_id, user_id):
    if 'user_id' not in session:
        return redirect('/login')
    group = Group.query.get_or_404(group_id)
    if group.creator_id != session['user_id']:
        return redirect(f'/group/{group_id}')
    if not GroupMember.query.filter_by(group_id=group_id, user_id=user_id).first():
        db.session.add(GroupMember(group_id=group_id, user_id=user_id))
        db.session.commit()
    return redirect(f'/group/{group_id}')

@app.route('/group/<int:group_id>/leave', methods=['POST'])
def leave_group(group_id):
    if 'user_id' not in session:
        return redirect('/login')
    cuid = session['user_id']
    group = Group.query.get_or_404(group_id)
    if group.creator_id == cuid:
        return redirect(f'/group/{group_id}')
    m = GroupMember.query.filter_by(group_id=group_id, user_id=cuid).first()
    if m:
        db.session.delete(m); db.session.commit()
    return redirect('/dashboard')

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')

# ==================== DB INIT ====================
with app.app_context():
    db.create_all()
    if not User.query.filter_by(username='galang').first():
        db.session.add(User(username='galang', password=generate_password_hash('081227')))
        db.session.commit()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f'🚀 ChatApp starting at port {port}')
    socketio.run(app, host='0.0.0.0', port=port, debug=False)
