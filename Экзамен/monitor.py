#!/usr/bin/env python3
"""
PersonalMonitor — один файл, все ОС, все браузеры (включая Safari).
Запуск:  python monitor.py   (Windows: py monitor.py)
Открыть: http://127.0.0.1:5000
Отладка: PM_DEBUG=1 python monitor.py
"""
import sys, os
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import subprocess, platform, re, json, time, threading, sqlite3, secrets
import base64, csv, io, socket, webbrowser, shutil
from pathlib import Path
from datetime import datetime
from functools import wraps

DEBUG = os.getenv("PM_DEBUG", "0") == "1"

# ================== Папка данных ==================
def _find_data_dir():
    s = platform.system()
    cands = []
    if s == "Windows":
        cands += [Path(os.getenv("APPDATA") or (Path.home()/"AppData"/"Roaming")),
                  Path(os.getenv("LOCALAPPDATA") or (Path.home()/"AppData"/"Local"))]
    elif s == "Darwin":
        cands += [Path.home()/"Library"/"Application Support"]
    else:
        cands += [Path(os.getenv("XDG_DATA_HOME") or (Path.home()/".local"/"share"))]
    cands += [Path.home(), Path(os.getenv("TEMP") or "/tmp")]
    for base in cands:
        try:
            d = base / "PersonalMonitor"
            d.mkdir(parents=True, exist_ok=True)
            t = d / ".w"; t.write_text("x"); t.unlink()
            return d
        except Exception:
            continue
    raise RuntimeError("Нет доступной папки для данных")

APP_DIR     = _find_data_dir()
DB_PATH     = APP_DIR / "monitor.db"
AUTH_PATH   = APP_DIR / "auth.json"
SECRET_PATH = APP_DIR / "session.key"
REPORT_PATH = APP_DIR / "report.enc"

def _session_secret():
    if SECRET_PATH.exists():
        return SECRET_PATH.read_text().strip()
    s = secrets.token_hex(32)
    try: SECRET_PATH.write_text(s)
    except Exception: pass
    return s

# ================== Bootstrap зависимостей ==================
def _run(cmd, timeout=300):
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout).returncode
    except Exception:
        return 1

def _venv_python():
    vd = APP_DIR / "venv"
    py = vd / ("Scripts/python.exe" if platform.system()=="Windows" else "bin/python")
    if py.exists(): return py
    try:
        import venv
        print(f"[*] Создаю venv: {vd}")
        venv.create(vd, with_pip=True)
        return py if py.exists() else None
    except Exception as e:
        print(f"[!] venv: {e}"); return None

def _in_venv():
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix)

def bootstrap():
    required = [("flask","flask"), ("bcrypt","bcrypt"),
                ("cryptography","cryptography"), ("wininfo","pywininfo")]
    missing = []
    for mod, pkg in required:
        try: __import__(mod)
        except ImportError: missing.append((mod, pkg))
    if not missing: return

    print(f"[*] Устанавливаю: {', '.join(p for _, p in missing)}")
    py = sys.executable

    def check_all():
        for mod, _ in missing:
            try: __import__(mod)
            except ImportError: return False
        return True

    for _, pkg in missing:
        _run([py, "-m", "pip", "install", "-q",
              "--disable-pip-version-check", "--user", pkg])
    if check_all(): return

    for _, pkg in missing:
        _run([py, "-m", "pip", "install", "-q",
              "--disable-pip-version-check", pkg])
    if check_all(): return

    if not _in_venv():
        vpy = _venv_python()
        if vpy:
            for _, pkg in missing:
                _run([str(vpy), "-m", "pip", "install", "-q", pkg])
            print("[*] Перезапуск через venv...")
            os.execv(str(vpy), [str(vpy), os.path.abspath(__file__)] + sys.argv[1:])

    for _, pkg in missing:
        _run([py, "-m", "pip", "install", "-q",
              "--break-system-packages", pkg])
    if not check_all():
        print("\n[!] Не удалось установить зависимости.")
        print(f"    Вручную: {py} -m pip install flask bcrypt cryptography pywininfo")
        sys.exit(1)

bootstrap()

from flask import (Flask, request, session, redirect, url_for,
                   render_template_string, Response)
import bcrypt
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

# ================== Расширения для браузеров ==================
EXT_CHROME_MANIFEST = json.dumps({
    "manifest_version": 3,
    "name": "PM Tab Reporter",
    "version": "1.0",
    "permissions": ["tabs", "windows"],
    "background": {"service_worker": "background.js"},
    "host_permissions": ["http://127.0.0.1/*"]
}, indent=2)

EXT_FIREFOX_MANIFEST = json.dumps({
    "manifest_version": 2,
    "name": "PM Tab Reporter",
    "version": "1.0",
    "permissions": ["tabs", "windows", "http://127.0.0.1/*"],
    "background": {"scripts": ["background.js"], "persistent": True},
    "applications": {"gecko": {"id": "pm@local"}}
}, indent=2)

EXT_BACKGROUND_JS = r"""
const PORTS = [5000,5001,5002,5003,5004,5005,5006,5007,5008,5009,
               5010,5011,5012,5013,5014,5015,5016,5017,5018,5019,5020];
let lastKey = null;

async function send(payload) {
  for (const p of PORTS) {
    try {
      const r = await fetch(`http://127.0.0.1:${p}/api/tab`, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload)
      });
      if (r.ok || r.status === 204) return true;
    } catch (e) {}
  }
  return false;
}

async function report(tab) {
  if (!tab || !tab.url) return;
  const key = "tab:" + tab.url;
  if (key === lastKey) return;
  lastKey = key;
  send({url: tab.url, title: tab.title || ""});
}

if (typeof chrome !== "undefined" && chrome.tabs) {
  chrome.tabs.onActivated.addListener(async ({tabId}) => {
    try { report(await chrome.tabs.get(tabId)); } catch (e) {}
  });
  chrome.tabs.onUpdated.addListener((id, info, tab) => {
    if (info.status === "complete" && tab.active) report(tab);
  });
  if (chrome.windows && chrome.windows.onFocusChanged) {
    chrome.windows.onFocusChanged.addListener(async (wid) => {
      if (wid === chrome.windows.WINDOW_ID_NONE) return;
      try {
        const tabs = await chrome.tabs.query({active: true, windowId: wid});
        if (tabs[0]) report(tabs[0]);
      } catch (e) {}
    });
  }
}
"""

def write_extensions():
    ext_root = APP_DIR / "extension"
    c = ext_root / "chromium"; f = ext_root / "firefox"
    c.mkdir(parents=True, exist_ok=True); f.mkdir(parents=True, exist_ok=True)
    (c / "manifest.json").write_text(EXT_CHROME_MANIFEST)
    (c / "background.js").write_text(EXT_BACKGROUND_JS)
    (f / "manifest.json").write_text(EXT_FIREFOX_MANIFEST)
    (f / "background.js").write_text(EXT_BACKGROUND_JS)
    return ext_root

# ================== macOS AppleScript для браузеров ==================
MAC_FRONT_APP_SCRIPT = r'''
tell application "System Events"
    try
        set fp to first application process whose frontmost is true
        set fn to name of fp
        set wt to ""
        try
            set wt to name of front window of fp
        end try
        return fn & "::" & wt
    on error
        return "NOPERM::"
    end try
end tell
'''

# (bundle_key, browser_id, app_name_for_tell, prop_kind)
# prop_kind: "safari" → name of current tab; "chromium" → title of active tab; None → no API
MAC_BROWSERS = {
    "safari":                  ("safari",   "Safari",                  "safari"),
    "safari technology preview":("safari",  "Safari Technology Preview","safari"),
    "google chrome":           ("chrome",   "Google Chrome",           "chromium"),
    "google chrome canary":    ("chrome",   "Google Chrome Canary",    "chromium"),
    "google chrome beta":      ("chrome",   "Google Chrome Beta",      "chromium"),
    "microsoft edge":          ("msedge",   "Microsoft Edge",          "chromium"),
    "brave browser":           ("brave",    "Brave Browser",           "chromium"),
    "vivaldi":                 ("vivaldi",  "Vivaldi",                 "chromium"),
    "opera":                   ("opera",    "Opera",                   "chromium"),
    "arc":                     ("arc",      "Arc",                     "chromium"),
    "chromium":                ("chromium", "Chromium",                "chromium"),
    "firefox":                 ("firefox",  None,                      None),
    "firefox developer edition":("firefox", None,                      None),
    "firefox nightly":         ("firefox",  None,                      None),
    "tor browser":             ("tor",      None,                      None),
    "yandex":                  ("yandex",   "Yandex",                  "chromium"),
    "yandex browser":          ("yandex",   "Yandex",                  "chromium"),
}

_MAC_PERM_WARNED = False

def _mac_front_app():
    """Возвращает (app_name, window_title, status) где status ∈ {ok,noperm,error}."""
    try:
        r = subprocess.run(["osascript", "-e", MAC_FRONT_APP_SCRIPT],
                           capture_output=True, text=True, timeout=3)
    except Exception:
        return None, None, "error"
    if r.returncode != 0:
        return None, None, "error"
    out = r.stdout.strip()
    if out.startswith("NOPERM"):
        return None, None, "noperm"
    if "::" not in out:
        return None, None, "error"
    fn, wt = out.split("::", 1)
    return fn.strip(), wt.strip(), "ok"

def _mac_browser_tab(app_name):
    """Для macOS-браузера возвращает (browser_id, tab_title или None)."""
    if not app_name:
        return None, None
    info = MAC_BROWSERS.get(app_name.lower())
    if not info:
        return None, None
    bid, as_name, kind = info
    if kind is None:
        return bid, None  # Firefox и т.п. — берём заголовок окна
    if kind == "safari":
        script = f'''
        tell application "{as_name}"
            if (count of windows) = 0 then return ""
            return name of current tab of front window
        end tell
        '''
    else:
        script = f'''
        tell application "{as_name}"
            if (count of windows) = 0 then return ""
            return title of active tab of front window
        end tell
        '''
    try:
        r = subprocess.run(["osascript", "-e", script],
                           capture_output=True, text=True, timeout=3)
        if r.returncode == 0:
            return bid, r.stdout.strip()
    except Exception:
        pass
    return bid, None  # AS не сработал → используем заголовок окна

# ================== Нормализация имени приложения ==================
def _norm_app(app):
    """'com.apple.Safari' → 'safari'; 'chrome.exe' → 'chrome'; 'Google Chrome' → 'google chrome'."""
    s = str(app or "").strip()
    if not s: return ""
    if "\\" in s or "/" in s:
        s = Path(s).name
    if s.count(".") >= 2:
        # похоже на bundle id
        s = s.split(".")[-1]
    s = s.lower()
    if s.endswith(".exe"):
        s = s[:-4]
    return s

# ================== Активное окно (все ОС) ==================
def active_window():
    """
    Возвращает (app_id, title, pid).
    macOS: AppleScript для браузеров (Safari, Chrome, Edge, Firefox, ...).
    Остальное: pywininfo → платформенные fallback.
    """
    s = platform.system()

    if s == "Darwin":
        app_name, win_title, status = _mac_front_app()
        if status == "noperm":
            global _MAC_PERM_WARNED
            if not _MAC_PERM_WARNED:
                print("[!] macOS: нет доступа к System Events. Включите "
                      "'Универсальный доступ' для терминала/Python "
                      "в Системных настройках и перезапустите.",
                      file=sys.stderr)
                _MAC_PERM_WARNED = True
        elif status == "ok" and app_name:
            bid, tab = _mac_browser_tab(app_name)
            if bid:
                return bid, tab or win_title or "", 0
            # не браузер
            return _norm_app(app_name), win_title or "", 0

    try:
        import wininfo
        w = wininfo.active()
        if w and getattr(w, "app_id", None):
            return (_norm_app(w.app_id), w.title or "",
                    getattr(w, "pid", 0) or 0)
    except Exception:
        pass

    if s == "Windows": return _win_active()
    if s == "Darwin":  return _mac_active()
    return _linux_fallback()

def _win_active():
    import ctypes
    from ctypes import wintypes
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    hwnd = u.GetForegroundWindow()
    if not hwnd: return None, None, None
    n = u.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(hwnd, buf, n + 1)
    title = buf.value or ""
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = k.OpenProcess(0x1000, False, pid.value)
    exe = ""
    if h:
        eb = ctypes.create_unicode_buffer(260); sz = wintypes.DWORD(260)
        if k.QueryFullProcessImageNameW(h, 0, eb, ctypes.byref(sz)):
            exe = eb.value
        k.CloseHandle(h)
    return _norm_app(exe) if exe else None, title, pid.value

def _mac_active():
    script = ('tell application "System Events"\n'
              '  set fa to first application process whose frontmost is true\n'
              '  set nm to name of fa\n'
              '  try\n    set wt to name of front window of fa\n'
              '  on error\n    set wt to ""\n  end try\n'
              '  return nm & "|||" & wt\nend tell')
    try:
        r = subprocess.run(["osascript", "-e", script],
                           capture_output=True, text=True, timeout=3)
        if r.returncode == 0 and "|||" in r.stdout:
            nm, wt = r.stdout.strip().split("|||", 1)
            return _norm_app(nm), wt.strip(), 0
    except Exception:
        pass
    return None, None, None

def _linux_fallback():
    if shutil.which("xdotool"):
        try:
            r = subprocess.run(["xdotool", "getactivewindow"],
                               capture_output=True, text=True, timeout=2)
            if r.returncode == 0 and r.stdout.strip():
                wid = r.stdout.strip()
                t = subprocess.run(["xdotool", "getwindowname", wid],
                                   capture_output=True, text=True, timeout=2)
                title = t.stdout.strip() if t.returncode == 0 else ""
                p = subprocess.run(["xdotool", "getwindowpid", wid],
                                   capture_output=True, text=True, timeout=2)
                pid = p.stdout.strip() if p.returncode == 0 else ""
                app = ""
                if pid:
                    try: app = Path(f"/proc/{pid}/exe").resolve().name
                    except Exception: pass
                return _norm_app(app) if app else None, title, int(pid) if pid.isdigit() else 0
        except Exception:
            pass
    if shutil.which("kdotool"):
        try:
            r = subprocess.run(["kdotool", "getactivewindow"],
                               capture_output=True, text=True, timeout=2)
            if r.returncode == 0 and r.stdout.strip():
                wid = r.stdout.strip()
                t = subprocess.run(["kdotool", "getwindowname", wid],
                                   capture_output=True, text=True, timeout=2)
                title = t.stdout.strip() if t.returncode == 0 else ""
                return "wayland-window", title, 0
        except Exception:
            pass
    return None, None, None

# ================== Браузеры ==================
BROWSER_KEYS = (
    "chrome","msedge","firefox","brave","opera","vivaldi","safari","yandex",
    "arc","chromium","tor","waterfox","librewolf","duckduckgo","zen","browser",
    "360chrome","360se","qqbrowser","sogou","maxthon","seamonkey","midori",
    "falkon","epiphany","qutebrowser","icecat","palemoon","basilisk",
    "google-chrome","firefox-esr","microsoft-edge","safari technology",
)

def is_browser(name):
    if not name: return False
    n = name.lower()
    return any(k in n for k in BROWSER_KEYS)

TITLE_SPLIT = [
    r"\s+[-\u2013\u2014]\s+Google Chrome$",
    r"\s+[-\u2013\u2014]\s+Microsoft\s*Edge$",
    r"\s+[-\u2013\u2014]\s+Mozilla Firefox$",
    r"\s+[-\u2013\u2014]\s+Mozilla Firefox Private Browsing$",
    r"\s+[-\u2013\u2014]\s+Brave$",
    r"\s+[-\u2013\u2014]\s+Opera$",
    r"\s+[-\u2013\u2014]\s+Vivaldi$",
    r"\s+[-\u2013\u2014]\s+Yandex Browser$",
    r"\s+[-\u2013\u2014]\s+Яндекс Браузер$",
    r"\s+[-\u2013\u2014]\s+Safari$",
    r"\s+[-\u2013\u2014]\s+Safari Technology Preview$",
    r"\s+[-\u2013\u2014]\s+Arc$",
    r"\s+[-\u2013\u2014]\s+Chromium$",
    r"\s+[-\u2013\u2014]\s+Tor Browser$",
    r"\s+[-\u2013\u2014]\s+Waterfox$",
    r"\s+[-\u2013\u2014]\s+LibreWolf$",
    r"\s+[-\u2013\u2014]\s+DuckDuckGo$",
    r"\s+[-\u2013\u2014]\s+Zen Browser$",
    r"\s+[-\u2013\u2014]\s+Google-chrome$",
    r"\s+[-\u2013\u2014]\s+Firefox$",
    r"\s+[-\u2013\u2014]\s+Browser$",
]

def extract_tab(title):
    if not title: return ""
    for pat in TITLE_SPLIT:
        new = re.sub(pat, "", title)
        if new != title: return new.strip()
    return title.strip()

# ================== Сессионные ключи ==================
SESSION_KEYS = {}
def current_fernet_key():
    for k in SESSION_KEYS.values(): return k
    return None

# ================== Монитор ==================
MONITOR = None

class Monitor(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.stop_flag = False
        self.last_key = None
        self.conn = None

    def run(self):
        self.conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        self.conn.execute("""CREATE TABLE IF NOT EXISTS counters(
            key TEXT PRIMARY KEY, count INTEGER DEFAULT 0,
            first_seen TEXT, last_seen TEXT, title TEXT)""")
        self.conn.execute("""CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT, kind TEXT, key TEXT, title TEXT)""")
        self.conn.commit()
        while not self.stop_flag:
            try: self._tick()
            except Exception as e:
                print(f"[!] tick: {e}", file=sys.stderr)
            time.sleep(1.5)

    def record(self, kind, key, disp):
        if key == self.last_key: return
        self.last_key = key
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "INSERT INTO events(ts,kind,key,title) VALUES(?,?,?,?)",
            (now, kind, key, disp))
        self.conn.execute("""INSERT INTO counters(key,count,first_seen,last_seen,title)
            VALUES(?,1,?,?,?)
            ON CONFLICT(key) DO UPDATE SET
              count=count+1, last_seen=excluded.last_seen""",
            (key, now, now, disp))
        self.conn.commit()
        fk = current_fernet_key()
        if fk:
            try: self.write_enc(fk)
            except Exception: pass

    def _tick(self):
        app, title, _pid = active_window()
        if DEBUG:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] "
                  f"app={app!r} title={title!r}", file=sys.stderr)
        if not app: return
        name = _norm_app(app)
        if is_browser(name):
            tab = extract_tab(title or "")
            if not tab:
                self.record("browser", f"browser:{name}:__no_title__",
                            f"[{name}] (нет заголовка)")
                return
            self.record("browser", f"browser:{name}:{tab}", tab)
        else:
            self.record("app", f"app:{name}", title or name)

    def write_enc(self, fk):
        if not self.conn: return
        buf = io.StringIO(); w = csv.writer(buf)
        w.writerow(["key","count","first_seen","last_seen","title"])
        for r in self.conn.execute(
                "SELECT key,count,first_seen,last_seen,title FROM counters "
                "ORDER BY count DESC"):
            w.writerow([r[0], r[1], r[2], r[3], r[4] or ""])
        REPORT_PATH.write_bytes(Fernet(fk).encrypt(buf.getvalue().encode()))

# ================== Пароли ==================
def load_auth():
    if AUTH_PATH.exists():
        try: return json.loads(AUTH_PATH.read_text())
        except Exception: return None
    return None

def save_auth(d): AUTH_PATH.write_text(json.dumps(d, indent=2))

def derive_fernet(pw, salt):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32,
                     salt=salt, iterations=200_000)
    return base64.urlsafe_b64encode(kdf.derive(pw.encode()))

# ================== Flask ==================
app = Flask(__name__)
app.secret_key = _session_secret()

SETUP_HTML = """<!doctype html><meta charset="utf-8"><title>Setup</title>
<body style="font-family:system-ui;max-width:520px;margin:4em auto;padding:0 1em">
<h1>PersonalMonitor</h1><p>Первый запуск. Задайте пароль (мин. 4 символа).</p>
<form method="post"><input type="password" name="pw" required autofocus minlength="4"
 style="padding:.5em;width:100%;margin-bottom:.5em;box-sizing:border-box">
<button style="padding:.5em 1.2em">Сохранить</button></form></body>"""

LOGIN_HTML = """<!doctype html><meta charset="utf-8"><title>Вход</title>
<body style="font-family:system-ui;max-width:520px;margin:4em auto;padding:0 1em">
<h1>Вход</h1>
<form method="post"><input type="password" name="pw" required autofocus
 style="padding:.5em;width:100%;margin-bottom:.5em;box-sizing:border-box">
<button style="padding:.5em 1.2em">Войти</button></form>
{% if err %}<p style="color:#a00">{{ err }}</p>{% endif %}</body>"""

DASH_HTML = """<!doctype html><meta charset="utf-8"><title>PersonalMonitor</title>
<body style="font-family:system-ui;max-width:1100px;margin:2em auto;padding:0 1em">
<h1>PersonalMonitor</h1>
<p><a href="{{ url_for('export_csv') }}">CSV</a> ·
<a href="{{ url_for('export_enc') }}">Зашифрованный CSV</a> ·
<a href="{{ url_for('logout') }}">Выйти</a></p>
<p>Уникальных записей: {{ total }}. Последнее событие: {{ last }}</p>
<h2>Топ счётчиков</h2>
<table style="border-collapse:collapse;width:100%;font-size:.92em">
<tr style="background:#f4f4f4"><th align="left">Ключ</th><th align="left">Раз</th>
<th align="left">Первый</th><th align="left">Последний</th></tr>
{% for r in rows %}<tr><td>{{ r.key }}</td><td>{{ r.count }}</td>
<td>{{ r.first_seen }}</td><td>{{ r.last_seen }}</td></tr>{% endfor %}</table>
<h2>Последние события</h2>
<table style="border-collapse:collapse;width:100%;font-size:.92em">
<tr style="background:#f4f4f4"><th align="left">Время</th><th align="left">Тип</th>
<th align="left">Ключ</th><th align="left">Заголовок</th></tr>
{% for e in events %}<tr><td>{{ e.ts }}</td><td>{{ e.kind }}</td>
<td>{{ e.key }}</td><td>{{ e.title }}</td></tr>{% endfor %}</table>
<p style="color:#666;font-size:.9em;margin-top:2em">
Расширения: {{ ext_dir }}</p></body>"""

def logged_in(): return session.get("ok") is True

def require_login(fn):
    @wraps(fn)
    def w(*a, **kw):
        if not logged_in(): return redirect(url_for("index"))
        return fn(*a, **kw)
    return w

def open_db():
    c = sqlite3.connect(str(DB_PATH), timeout=10)
    c.row_factory = sqlite3.Row
    return c

@app.route("/", methods=["GET", "POST"])
def index():
    a = load_auth()
    if a is None:
        if request.method == "POST":
            pw = request.form.get("pw", "")
            if len(pw) < 4: return "Минимум 4 символа", 400
            salt = secrets.token_bytes(16)
            h = bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()
            save_auth({"hash": h, "salt": salt.hex(),
                       "created": datetime.now().isoformat()})
            return redirect(url_for("index"))
        return render_template_string(SETUP_HTML)
    if not logged_in():
        if request.method == "POST":
            pw = request.form.get("pw", "")
            if bcrypt.checkpw(pw.encode(), a["hash"].encode()):
                fk = derive_fernet(pw, bytes.fromhex(a["salt"]))
                tok = secrets.token_hex(16)
                SESSION_KEYS[tok] = fk
                session["ok"] = True; session["token"] = tok
                if MONITOR and MONITOR.conn:
                    try: MONITOR.write_enc(fk)
                    except Exception: pass
                return redirect(url_for("dashboard"))
            return render_template_string(LOGIN_HTML, err="Неверный пароль")
        return render_template_string(LOGIN_HTML, err=None)
    return redirect(url_for("dashboard"))

@app.route("/logout")
def logout():
    tok = session.get("token")
    if tok: SESSION_KEYS.pop(tok, None)
    session.clear()
    return redirect(url_for("index"))

@app.route("/dashboard")
@require_login
def dashboard():
    c = open_db()
    rows = c.execute("SELECT * FROM counters ORDER BY count DESC LIMIT 200").fetchall()
    events = c.execute("SELECT * FROM events ORDER BY id DESC LIMIT 100").fetchall()
    total = c.execute("SELECT COUNT(*) FROM counters").fetchone()[0]
    last = c.execute("SELECT MAX(ts) FROM events").fetchone()[0] or "—"
    c.close()
    return render_template_string(DASH_HTML, rows=rows, events=events,
                                  total=total, last=last,
                                  ext_dir=str(APP_DIR / "extension"))

@app.route("/export.csv")
@require_login
def export_csv():
    c = open_db()
    rows = c.execute("SELECT key,count,first_seen,last_seen,title FROM counters "
                     "ORDER BY count DESC").fetchall()
    c.close()
    buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["key","count","first_seen","last_seen","title"])
    for r in rows: w.writerow([r["key"], r["count"], r["first_seen"],
                                r["last_seen"], r["title"] or ""])
    return Response(buf.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=report.csv"})

@app.route("/export.enc")
@require_login
def export_enc():
    fk = SESSION_KEYS.get(session.get("token"))
    if not fk: return redirect(url_for("index"))
    if MONITOR and MONITOR.conn:
        try: MONITOR.write_enc(fk)
        except Exception: pass
    if REPORT_PATH.exists():
        return Response(REPORT_PATH.read_bytes(),
            mimetype="application/octet-stream",
            headers={"Content-Disposition":
                     "attachment; filename=report.csv.enc"})
    return "Отчёт ещё не готов", 404

@app.route("/api/tab", methods=["POST"])
def api_tab():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    title = (data.get("title") or "").strip()
    if not url: return ("", 204)
    now = datetime.now().isoformat(timespec="seconds")
    key = f"tab:{url}"
    conn = open_db()
    conn.execute("INSERT INTO events(ts,kind,key,title) VALUES(?,?,?,?)",
                 (now, "tab", key, title))
    conn.execute("""INSERT INTO counters(key,count,first_seen,last_seen,title)
        VALUES(?,1,?,?,?)
        ON CONFLICT(key) DO UPDATE SET
          count=count+1, last_seen=excluded.last_seen""",
        (key, now, now, title))
    conn.commit()
    conn.close()
    return ("", 204)

@app.route("/debug/window")
@require_login
def debug_window():
    a, t, p = active_window()
    return {"app_id": a, "title": t, "pid": p}

@app.route("/health")
def health():
    return {"ok": True, "platform": platform.system()}

# ================== Свободный порт ==================
def find_port(start=5000, end=5015):
    for p in range(start, end + 1):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(("127.0.0.1", p))
                return p
        except OSError:
            continue
    s = socket.socket(); s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]; s.close(); return p

# ================== Диагностика ==================
def diagnostics():
    s = platform.system()
    print(f"  ОС: {s} {platform.release()}")
    if s == "Darwin":
        fn, wt, st = _mac_front_app()
        if st == "noperm":
            print("  [!] System Events недоступен.")
            print("      Системные настройки → Приватность и безопасность →")
            print("      Универсальный доступ / Автоматизация → включите для Терминала.")
        elif st == "ok":
            print(f"  ✓ System Events OK (front: {fn!r})")
            bid, tab = _mac_browser_tab(fn)
            if bid:
                print(f"  ✓ Браузер {bid}: tab={tab!r}")
    if s == "Linux":
        if os.getenv("WAYLAND_DISPLAY"):
            if shutil.which("kdotool"):
                print("  ✓ Wayland + kdotool")
            else:
                print("  [!] Wayland без kdotool — ставьте kdotool (KDE) или X11.")
        elif not shutil.which("xdotool"):
            print("  [!] xdotool не установлен: sudo apt install xdotool")

# ================== main ==================
def main():
    global MONITOR
    sqlite3.connect(str(DB_PATH)).close()
    ext_root = write_extensions()
    MONITOR = Monitor(); MONITOR.start()
    port = find_port(int(os.getenv("PM_PORT", "5000")))
    url = f"http://127.0.0.1:{port}"
    print("=" * 64)
    print("  PersonalMonitor запущен")
    print(f"  Данные:      {APP_DIR}")
    print(f"  Расширения:  {ext_root}")
    print(f"  Откройте:    {url}")
    print("  Ctrl+C — остановить")
    print("=" * 64)
    diagnostics()
    if DEBUG:
        print("  [DEBUG] Вывод активного окна на каждом тике включён.")
    print()
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    try:
        app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)
    except KeyboardInterrupt:
        print("\n[*] Остановка...")
    finally:
        if MONITOR: MONITOR.stop_flag = True

if __name__ == "__main__":
    main()