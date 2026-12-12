import zipfile
import shutil
import tempfile
import time
import telebot
import sqlite3
import random
import string
import threading
import requests
import os
import json
from datetime import datetime, timedelta
from flask import Flask, request, jsonify

# ==================== CONFIG ====================
BOT_TOKEN = "8602100882:AAH18wJO2L3udx61BDL1xwcPEsu7Yz8hXNE"
ADMIN_ID = 8406324025
PORT = int(os.environ.get("PORT", 5000))
MY_URL = os.environ.get("RENDER_URL", "https://api-wd7m.onrender.com")
APIS_CONFIG_FILE = "apis_config.json"
REPLACE_RULES_FILE = "replace_rules.json"
PROXIES_FILE = "proxies.json"

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)
requests.packages.urllib3.disable_warnings()

# ==================== DYNAMIC REPLACE RULES ====================
def load_replace_rules():
    if os.path.exists(REPLACE_RULES_FILE):
        try:
            with open(REPLACE_RULES_FILE, 'r') as f:
                rules = json.load(f)
                print("✅ Replace rules loaded")
                return rules
        except:
            pass
    default = {}
    save_replace_rules(default)
    return default

def save_replace_rules(rules):
    try:
        with open(REPLACE_RULES_FILE, 'w') as f:
            json.dump(rules, f, indent=4)
        return True
    except:
        return False

REPLACE_RULES = load_replace_rules()

def apply_replace_rules(obj):
    if isinstance(obj, dict):
        new_dict = {}
        for k, v in obj.items():
            new_key = apply_replace_rules(k)
            new_dict[new_key] = apply_replace_rules(v)
        return new_dict
    elif isinstance(obj, list):
        return [apply_replace_rules(item) for item in obj]
    elif isinstance(obj, str):
        for find, replace in REPLACE_RULES.items():
            obj = obj.replace(find, replace)
        return obj
    else:
        return obj

# ==================== PROXIES ====================
def load_proxies():
    if os.path.exists(PROXIES_FILE):
        try:
            with open(PROXIES_FILE, 'r') as f:
                return json.load(f)
        except:
            pass
    return {"list": [], "enabled": False}

def save_proxies(data):
    try:
        with open(PROXIES_FILE, 'w') as f:
            json.dump(data, f, indent=4)
        return True
    except:
        return False

PROXY_DATA = load_proxies()

# ==================== DYNAMIC API STORAGE ====================
DEFAULT_APIS = {
    "mobile": [
        {"name": "MobileAPI1", "url": "https://number-info-api-2kx5.onrender.com/api/govt-data?number={number}", "working": True, "proxy": None},
    ],
    "aadhaar": [
        {"name": "AadhaarAPI1", "url": "https://devil.elementfx.com/api.php?key=DANGER&type=aadhaar_info&term={number}", "working": True, "proxy": None},
    ],
    "family": [
        {"name": "FamilyAPI1", "url": "https://darkapi.kylohost.com/family.php?number={number}", "working": True, "proxy": None},
    ],
    "telegram": [
        {"name": "TelegramAPI1", "url": "https://abhigyan-codes-tg-to-number-api.onrender.com/@abhigyan_codes/userid={number}", "working": True, "proxy": None},
    ]
}

def load_apis():
    if os.path.exists(APIS_CONFIG_FILE):
        try:
            with open(APIS_CONFIG_FILE, 'r') as f:
                apis = json.load(f)
            print("✅ APIs loaded from config file")
            for t, lst in apis.items():
                for api in lst:
                    api.setdefault("proxy", None)
                    api.setdefault("working", True)
            return apis
        except Exception as e:
            print(f"⚠️ Error loading config: {e}, using defaults")
    print("📝 No config found, using default APIs")
    save_apis(DEFAULT_APIS)
    return DEFAULT_APIS.copy()

def save_apis(apis_dict):
    try:
        with open(APIS_CONFIG_FILE, 'w') as f:
            json.dump(apis_dict, f, indent=4)
        return True
    except Exception as e:
        print(f"❌ Failed to save APIs: {e}")
        return False

REAL_APIS = load_apis()

# ==================== DATABASE ====================
def init_db():
    conn = sqlite3.connect("api_system.db", check_same_thread=False)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            api_key TEXT UNIQUE,
            name TEXT,
            expiry TEXT,
            used INTEGER DEFAULT 0,
            limit_req INTEGER DEFAULT 100,
            allowed_types TEXT DEFAULT 'all',
            created_at TEXT,
            status TEXT DEFAULT 'active'
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            api_key TEXT,
            search_type TEXT,
            number TEXT,
            success INTEGER,
            response TEXT,
            timestamp TEXT
        )
    """)
    conn.commit()
    conn.close()
    print("✅ Database ready")

init_db()

# ==================== CORE FUNCTIONS ====================
def get_proxy_for_request(api_proxy):
    if api_proxy:
        return {"http": api_proxy, "https": api_proxy}
    if PROXY_DATA.get("enabled") and PROXY_DATA.get("list"):
        p = random.choice(PROXY_DATA["list"])
        return {"http": p, "https": p}
    return None

def call_real_api(number, api_type):
    if api_type not in REAL_APIS or not REAL_APIS[api_type]:
        return None, f"No API found for type '{api_type}'"

    for api in REAL_APIS[api_type]:
        if not api.get('working', True):
            continue
        url = api['url'].replace("{number}", str(number))
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                'Accept': 'application/json'
            }
            proxies = get_proxy_for_request(api.get('proxy'))
            response = requests.get(url, headers=headers, timeout=15, verify=False, proxies=proxies)
            if response.status_code == 200:
                try:
                    data = response.json()
                except:
                    data = {"raw_response": response.text[:2000]}
                data = apply_replace_rules(data)
                if data and data != {} and data != {"error": "Not found"}:
                    print(f"✅ {api['name']} success for {number}")
                    return data, api['name']
        except Exception as e:
            print(f"❌ {api['name']} failed: {str(e)[:50]}")
            continue
    return None, "All APIs failed"

def format_response(data, api_type, api_name):
    if not data:
        return "❌ No data found"
    lines = []
    lines.append("━" * 40)
    lines.append(f"📡 {api_type.upper()} REPORT")
    lines.append("━" * 40)
    lines.append(f"👑 Provider : @Danger_devil1917")
    lines.append(f"📡 API Used : {api_name}")
    lines.append("━" * 40)
    lines.append("")

    def render_record(record, idx=None):
        if idx is not None:
            lines.append(f"┌── 📍 RECORD {idx} ──")
        if isinstance(record, dict):
            for key, value in record.items():
                if value and str(value) not in ['null', 'None', '']:
                    if isinstance(value, (dict, list)):
                        value = json.dumps(value, ensure_ascii=False)
                    lines.append(f"│ {str(key).upper()}: {value}")
        else:
            lines.append(f"│ {record}")
        if idx is not None:
            lines.append("└" + "─" * 50)
            lines.append("")

    if isinstance(data, dict):
        if "results" in data and isinstance(data["results"], list):
            for idx, rec in enumerate(data["results"], 1):
                render_record(rec, idx)
        elif "result" in data and isinstance(data["result"], dict):
            for key, value in data["result"].items():
                if value and str(value) not in ['null', 'None', '']:
                    if isinstance(value, (dict, list)):
                        value = json.dumps(value, ensure_ascii=False)
                    lines.append(f"│ {str(key).upper()}: {value}")
        else:
            for key, value in data.items():
                if key in ['status', 'message']:
                    continue
                if value and str(value) not in ['null', 'None', '']:
                    if isinstance(value, (dict, list)):
                        value = json.dumps(value, ensure_ascii=False)
                    lines.append(f"│ {str(key).upper()}: {value}")
    elif isinstance(data, list):
        for idx, rec in enumerate(data, 1):
            render_record(rec, idx)
    else:
        lines.append(str(data))

    lines.append("")
    lines.append("━" * 40)
    lines.append("💳 Powered by @Danger_devil1917")
    return "\n".join(lines)

def send_long_message(msg, text):
    """Split long messages to respect Telegram 4096 char limit"""
    if len(text) <= 4000:
        bot.reply_to(msg, text)
        return
    for chunk in [text[i:i+4000] for i in range(0, len(text), 4000)]:
        bot.reply_to(msg, chunk)
        time.sleep(0.3)

def generate_key(name, days, limit_req, allowed_types, custom_key=None):
    if custom_key:
        api_key = custom_key
    else:
        random_part = ''.join(random.choices(string.ascii_letters + string.digits, k=16))
        api_key = f"{name}_{random_part}"
    expiry = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect("api_system.db")
    cur = conn.cursor()
    try:
        cur.execute("""
            INSERT INTO users(api_key, name, expiry, used, limit_req, allowed_types, created_at, status)
            VALUES(?, ?, ?, 0, ?, ?, ?, 'active')
        """, (api_key, name, expiry, limit_req, allowed_types, created_at))
        conn.commit()
        conn.close()
        return api_key
    except sqlite3.IntegrityError:
        conn.close()
        return None

def check_key(api_key, req_type):
    conn = sqlite3.connect("api_system.db")
    cur = conn.cursor()
    cur.execute("SELECT name, expiry, used, limit_req, allowed_types, status FROM users WHERE api_key = ?", (api_key,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return None, "INVALID_KEY"
    name, expiry, used, limit_req, allowed_types, status = row
    try:
        expiry_date = datetime.strptime(expiry, "%Y-%m-%d %H:%M:%S")
    except:
        return None, "INVALID_EXPIRY"
    if datetime.now() > expiry_date:
        return None, "KEY_EXPIRED"
    if used >= limit_req:
        return None, "LIMIT_REACHED"
    if status != 'active':
        return None, "KEY_BLOCKED"
    if allowed_types != 'all' and req_type not in [t.strip() for t in allowed_types.split(',')]:
        return None, f"NO_ACCESS_TO_{req_type}"
    return {'name': name, 'used': used, 'limit': limit_req,
            'remaining': limit_req - used, 'allowed': allowed_types}, "ACTIVE"

def use_key(api_key):
    conn = sqlite3.connect("api_system.db")
    cur = conn.cursor()
    cur.execute("UPDATE users SET used = used + 1 WHERE api_key = ?", (api_key,))
    conn.commit()
    conn.close()

def log_search(api_key, search_type, number, success, response=""):
    conn = sqlite3.connect("api_system.db")
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO logs(api_key, search_type, number, success, response, timestamp)
        VALUES(?, ?, ?, ?, ?, ?)
    """, (api_key, search_type, number, 1 if success else 0,
          str(response)[:500], datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()

def is_admin(user_id):
    return user_id == ADMIN_ID

# ==================== REPLACE RULES COMMANDS ====================
@bot.message_handler(commands=['addreplace'])
def add_replace_rule(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        parts = msg.text.split(maxsplit=2)
        if len(parts) < 3:
            bot.reply_to(msg, "❌ USAGE: /addreplace <find> <replace>\nExample: /addreplace FRAPPEASH Danger_devil1917")
            return
        find = parts[1]; replace = parts[2]
        REPLACE_RULES[find] = replace
        save_replace_rules(REPLACE_RULES)
        bot.reply_to(msg, f"✅ Replacement rule added:\n`{find}` → `{replace}`", parse_mode='Markdown')
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {str(e)}")

@bot.message_handler(commands=['removereplace'])
def remove_replace_rule(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        parts = msg.text.split(maxsplit=1)
        if len(parts) < 2:
            bot.reply_to(msg, "❌ USAGE: /removereplace <find>"); return
        find = parts[1]
        if find in REPLACE_RULES:
            del REPLACE_RULES[find]
            save_replace_rules(REPLACE_RULES)
            bot.reply_to(msg, f"✅ Removed replacement rule for `{find}`", parse_mode='Markdown')
        else:
            bot.reply_to(msg, f"❌ Rule `{find}` not found", parse_mode='Markdown')
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {str(e)}")

@bot.message_handler(commands=['listreplace'])
def list_replace_rules(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    if not REPLACE_RULES:
        bot.reply_to(msg, "📭 No replacement rules configured."); return
    text = "📝 **Active Replacement Rules**\n━━━━━━━━━━━━━━━━━━━━━\n"
    for find, replace in REPLACE_RULES.items():
        text += f"🔹 `{find}` → `{replace}`\n"
    bot.reply_to(msg, text, parse_mode='Markdown')

@bot.message_handler(commands=['clearreplace'])
def clear_replace_rules(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    REPLACE_RULES.clear()
    save_replace_rules(REPLACE_RULES)
    bot.reply_to(msg, "✅ All replacement rules cleared.")

# ==================== PROXY MANAGEMENT (NEW) ====================
@bot.message_handler(commands=['addproxy'])
def add_proxy(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        parts = msg.text.split(maxsplit=1)
        if len(parts) < 2:
            bot.reply_to(msg, """❌ USAGE:
/addproxy http://user:pass@ip:port
/addproxy ip:port:user:pass
/addproxy ip:port""")
            return
        raw = parts[1].strip()
        if "http" in raw:
            proxy = raw
        elif raw.count(":") == 3:
            ip, port, user, pwd = raw.split(":")
            proxy = f"http://{user}:{pwd}@{ip}:{port}"
        elif raw.count(":") == 1:
            proxy = f"http://{raw}"
        else:
            bot.reply_to(msg, "❌ Invalid format"); return
        PROXY_DATA["list"].append(proxy)
        save_proxies(PROXY_DATA)
        bot.reply_to(msg, f"✅ Proxy added: `{proxy}`\nTotal: {len(PROXY_DATA['list'])}", parse_mode='Markdown')
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {e}")

@bot.message_handler(commands=['listproxy'])
def list_proxy(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    status = "✅ ENABLED" if PROXY_DATA.get("enabled") else "❌ DISABLED"
    text = f"🌐 **Proxies** ({status})\n━━━━━━━━━━━━━━━━━━━━━\n"
    if not PROXY_DATA["list"]:
        text += "📭 No proxies added."
    else:
        for i, p in enumerate(PROXY_DATA["list"], 1):
            text += f"{i}. `{p}`\n"
    bot.reply_to(msg, text, parse_mode='Markdown')

@bot.message_handler(commands=['toggleproxy'])
def toggle_proxy(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    PROXY_DATA["enabled"] = not PROXY_DATA.get("enabled", False)
    save_proxies(PROXY_DATA)
    bot.reply_to(msg, f"✅ Global proxy is now {'ENABLED' if PROXY_DATA['enabled'] else 'DISABLED'}")

@bot.message_handler(commands=['clearproxy'])
def clear_proxy(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    PROXY_DATA["list"] = []
    save_proxies(PROXY_DATA)
    bot.reply_to(msg, "✅ All proxies cleared.")

# ==================== API MANAGEMENT COMMANDS ====================
@bot.message_handler(commands=['addapi'])
def add_api(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        parts = msg.text.split(maxsplit=3)
        if len(parts) < 4:
            bot.reply_to(msg, """❌ USAGE: /addapi <type> <name> <url_template> [proxy]

📌 Type koi bhi ho sakta hai: aadhaar, mobile, family, telegram, pan, voter, custom...

Example: /addapi mobile NewAPI https://example.com/api?number={number}
With proxy: /addapi pan PANAPI https://api.com/{number} http://user:pass@ip:port

{number} placeholder zaroori hai URL mein.""")
            return
        api_type = parts[1].lower()
        name = parts[2]
        rest = parts[3]
        url_template = rest
        proxy = None
        if ' ' in rest:
            url_template, proxy = rest.rsplit(' ', 1)
            proxy = proxy.strip() or None

        if '{number}' not in url_template:
            bot.reply_to(msg, "❌ URL must contain {number} placeholder"); return

        for api in REAL_APIS.get(api_type, []):
            if api['name'] == name:
                bot.reply_to(msg, f"❌ API with name '{name}' already exists in {api_type}"); return

        new_api = {"name": name, "url": url_template, "working": True, "proxy": proxy}
        if api_type not in REAL_APIS:
            REAL_APIS[api_type] = []
        REAL_APIS[api_type].append(new_api)
        save_apis(REAL_APIS)
        bot.reply_to(msg, f"""✅ API Added Successfully!
Type: {api_type.upper()}
Name: {name}
URL: {url_template}
Proxy: {proxy or 'None'}
Status: WORKING

Use /listapis to see all APIs.""")
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {str(e)}")

@bot.message_handler(commands=['removeapi'])
def remove_api(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        parts = msg.text.split()
        if len(parts) < 3:
            bot.reply_to(msg, "❌ USAGE: /removeapi <type> <name>\nExample: /removeapi mobile MobileAPI1")
            return
        api_type = parts[1].lower()
        name = parts[2]
        if api_type not in REAL_APIS:
            bot.reply_to(msg, f"❌ Type '{api_type}' not found"); return
        original_len = len(REAL_APIS[api_type])
        REAL_APIS[api_type] = [api for api in REAL_APIS[api_type] if api['name'] != name]
        if len(REAL_APIS[api_type]) == original_len:
            bot.reply_to(msg, f"❌ API '{name}' not found in {api_type}"); return
        save_apis(REAL_APIS)
        bot.reply_to(msg, f"✅ Removed API '{name}' from {api_type}")
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {str(e)}")

@bot.message_handler(commands=['toggleapi'])
def toggle_api(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        parts = msg.text.split()
        if len(parts) < 3:
            bot.reply_to(msg, "❌ USAGE: /toggleapi <type> <name>\nExample: /toggleapi family FamilyAPI1")
            return
        api_type = parts[1].lower()
        name = parts[2]
        if api_type not in REAL_APIS:
            bot.reply_to(msg, f"❌ Type '{api_type}' not found"); return
        for api in REAL_APIS[api_type]:
            if api['name'] == name:
                api['working'] = not api.get('working', True)
                save_apis(REAL_APIS)
                status = "WORKING" if api['working'] else "DISABLED"
                bot.reply_to(msg, f"✅ API '{name}' is now {status}")
                return
        bot.reply_to(msg, f"❌ API '{name}' not found in {api_type}")
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {str(e)}")

@bot.message_handler(commands=['editapi'])
def edit_api(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        parts = msg.text.split(maxsplit=4)
        if len(parts) < 5:
            bot.reply_to(msg, """❌ USAGE: /editapi <type> <name> <field> <new_value>
Fields: name, url, proxy

Example: /editapi aadhaar AadhaarAPI1 url https://newapi.com/{number}
Example: /editapi mobile MyAPI proxy none
Example: /editapi mobile MyAPI proxy http://user:pass@ip:port""")
            return
        api_type = parts[1].lower()
        name = parts[2]
        field = parts[3].lower()
        new_value = parts[4] if len(parts) > 4 else ""
        if field not in ['name', 'url', 'proxy']:
            bot.reply_to(msg, "❌ Only 'name', 'url', 'proxy' fields can be edited"); return
        if api_type not in REAL_APIS:
            bot.reply_to(msg, f"❌ Type '{api_type}' not found"); return
        for api in REAL_APIS[api_type]:
            if api['name'] == name:
                if field == 'url' and '{number}' not in new_value:
                    bot.reply_to(msg, "❌ URL must contain {number} placeholder"); return
                if field == 'proxy' and new_value.lower() == 'none':
                    new_value = None
                old_value = api.get(field)
                api[field] = new_value
                save_apis(REAL_APIS)
                bot.reply_to(msg, f"✅ Updated {field} of '{name}':\n{old_value}\n→\n{new_value}")
                return
        bot.reply_to(msg, f"❌ API '{name}' not found in {api_type}")
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {str(e)}")

@bot.message_handler(commands=['listapis'])
def list_apis(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    if not REAL_APIS:
        bot.reply_to(msg, "❌ No APIs configured"); return
    text = "📡 CONFIGURED APIS\n━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
    for api_type, apis in REAL_APIS.items():
        text += f"🔹 {api_type.upper()} ({len(apis)} APIs)\n"
        for api in apis:
            status_icon = "✅" if api.get('working') else "❌"
            proxy_icon = "🌐" if api.get('proxy') else ""
            text += f" {status_icon}{proxy_icon} {api['name']}\n"
            text += f" 📍 {api['url'][:120]}...\n"
        text += "\n"
    text += "━━━━━━━━━━━━━━━━━━━━━━━━━━\nUse /addapi, /removeapi, /toggleapi, /editapi to manage"
    send_long_message(msg, text[:4000])

@bot.message_handler(commands=['reloadapis'])
def reload_apis_cmd(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    global REAL_APIS
    REAL_APIS = load_apis()
    bot.reply_to(msg, f"✅ APIs reloaded from {APIS_CONFIG_FILE}\nTotal types: {len(REAL_APIS)}")

@bot.message_handler(commands=['types'])
def list_types(msg):
    if not REAL_APIS:
        bot.reply_to(msg, "❌ No types configured"); return
    text = "📋 Available Search Types\n━━━━━━━━━━━━━━━━━━━━━\n"
    for t, lst in REAL_APIS.items():
        text += f"🔹 `{t}` — {len(lst)} API(s)\n"
    text += "\nUsage: /<type> KEY NUMBER"
    bot.reply_to(msg, text, parse_mode='Markdown')

# ==================== ORIGINAL BOT COMMANDS ====================
@bot.message_handler(commands=['start'])
def start(msg):
    text = f"""
╔══════════════════════════════════════════════════════════════╗
║              🔥 REAL API MANAGEMENT SYSTEM 🔥                ║
╠══════════════════════════════════════════════════════════════╣
║                                                              ║
║  🔑 GENERATE API KEY:                                        ║
║  /genkey NAME DAYS LIMIT TYPES [CUSTOM_KEY]                  ║
║                                                              ║
║  EXAMPLES:                                                   ║
║  /genkey Client1 30 500 all                                  ║
║  /genkey Client2 7 100 aadhaar,mobile MYKEY123               ║
║                                                              ║
║  TYPES: aadhaar, mobile, family, telegram, all (custom bhi)  ║
║                                                              ║
║  🔍 SEARCH (KEY LAGAO):                                      ║
║  /aadhaar KEY NUMBER                                         ║
║  /mobile KEY NUMBER                                          ║
║  /family KEY NUMBER                                          ║
║  /tg KEY NUMBER                                              ║
║  /<custom> KEY NUMBER                                        ║
║                                                              ║
║  📋 MANAGE KEYS:                                             ║
║  /keys - List all keys                                       ║
║  /info KEY - Key details                                     ║
║  /block KEY - Block key                                      ║
║  /unblock KEY - Unblock key                                  ║
║  /delete KEY - Delete key                                    ║
║  /extend KEY DAYS - Extend expiry                            ║
║                                                              ║
║  📊 INFO:                                                    ║
║  /stats - System stats                                       ║
║  /logs - Recent searches                                     ║
║  /admin - Admin panel                                        ║
║  /types - All available types                                ║
║                                                              ║
║  🔧 API MANAGEMENT (ADMIN):                                  ║
║  /addapi - Add new real API                                  ║
║  /removeapi - Remove an API                                  ║
║  /toggleapi - Enable/disable API                             ║
║  /editapi - Edit API name/URL/proxy                          ║
║  /listapis - Show all APIs                                   ║
║  /reloadapis - Reload from file                              ║
║                                                              ║
║  🌐 PROXY MANAGEMENT (ADMIN):                                ║
║  /addproxy - Add proxy                                       ║
║  /listproxy - List all proxies                               ║
║  /toggleproxy - Global ON/OFF                                ║
║  /clearproxy - Clear all proxies                             ║
║                                                              ║
║  🔄 REPLACE RULES (ADMIN):                                   ║
║  /addreplace - Add find/replace rule                         ║
║  /removereplace - Remove a rule                              ║
║  /listreplace - List all rules                               ║
║  /clearreplace - Clear all rules                             ║
║  💾 BACKUP & RESTORE (ADMIN):                                ║
║  /backup - Full backup file download                          ║
║  /restore - Reply to backup file to restore                   ║
║                                                              ║
║  📡 API ENDPOINT:                                            ║
║  {MY_URL}/api?key=KEY&number=NUMBER&type=TYPE                ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
"""
    bot.reply_to(msg, text)

@bot.message_handler(commands=['genkey'])
def genkey(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        parts = msg.text.split()
        if len(parts) < 5:
            bot.reply_to(msg, """❌ USAGE: /genkey NAME DAYS LIMIT TYPES [CUSTOM_KEY]

EXAMPLES:
/genkey Client1 30 500 all
/genkey Client2 7 100 aadhaar,mobile MYKEY123

TYPES: aadhaar, mobile, family, telegram, all (custom bhi)""")
            return
        name = parts[1]
        days = int(parts[2])
        limit_req = int(parts[3])
        allowed_types = parts[4]
        custom_key = parts[5] if len(parts) > 5 else None
        api_key = generate_key(name, days, limit_req, allowed_types, custom_key)
        if not api_key:
            bot.reply_to(msg, "❌ Failed to generate key. Maybe custom key already exists?")
            return
        text = f"""✅ API KEY GENERATED
━━━━━━━━━━━━━━━━━━━━━━━━━━
📛 NAME: {name}
🔑 KEY: {api_key}
📅 EXPIRY: {days} days
🔢 LIMIT: {limit_req} requests
🏷️ ACCESS: {allowed_types.upper()}
━━━━━━━━━━━━━━━━━━━━━━━━━━
🔍 SEARCH COMMANDS:
/aadhaar {api_key} 123456789012
/mobile {api_key} 9876543210
/family {api_key} 123456789012
/tg {api_key} 123456789

📡 API: {MY_URL}/api?key={api_key}&number=9876543210&type=mobile

💡 SAVE THIS KEY!"""
        bot.reply_to(msg, text)
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {str(e)}")

# ==================== SEARCH COMMANDS ====================
@bot.message_handler(commands=['aadhaar'])
def aadhaar_search(msg):
    try:
        parts = msg.text.split()
        if len(parts) < 3:
            bot.reply_to(msg, "❌ Usage: /aadhaar API_KEY 12_DIGIT_NUMBER\n\nExample: /aadhaar YourKey 123456789012")
            return
        api_key = parts[1]; number = parts[2]
        if len(number) != 12 or not number.isdigit():
            bot.reply_to(msg, "❌ Invalid Aadhaar! Enter 12 digits."); return
        key_info, status = check_key(api_key, "aadhaar")
        if not key_info:
            if status == "INVALID_KEY": bot.reply_to(msg, "❌ Invalid API key")
            elif status == "KEY_EXPIRED": bot.reply_to(msg, "❌ Key expired on " + datetime.now().strftime("%Y-%m-%d"))
            elif status == "LIMIT_REACHED": bot.reply_to(msg, "❌ Request limit reached")
            elif status == "KEY_BLOCKED": bot.reply_to(msg, "❌ Key is blocked")
            elif "NO_ACCESS" in status: bot.reply_to(msg, f"❌ This key cannot access aadhaar.")
            else: bot.reply_to(msg, f"❌ {status}")
            return
        bot.reply_to(msg, f"🔍 Searching Aadhaar: {number}...")
        result, api_used = call_real_api(number, "aadhaar")
        if result:
            use_key(api_key)
            log_search(api_key, "aadhaar", number, True, json.dumps(result)[:500])
            formatted = format_response(result, "AADHAAR", api_used)
            formatted += f"\n\n📊 Remaining: {key_info['remaining'] - 1}/{key_info['limit']}"
            send_long_message(msg, formatted)
        else:
            log_search(api_key, "aadhaar", number, False)
            bot.reply_to(msg, f"❌ No Aadhaar data found for {number}\n\n📊 Remaining: {key_info['remaining']}/{key_info['limit']}")
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {str(e)}")

@bot.message_handler(commands=['mobile'])
def mobile_search(msg):
    try:
        parts = msg.text.split()
        if len(parts) < 3:
            bot.reply_to(msg, "❌ Usage: /mobile API_KEY 10_DIGIT_NUMBER\n\nExample: /mobile YourKey 9876543210")
            return
        api_key = parts[1]; number = parts[2]
        if len(number) != 10 or not number.isdigit():
            bot.reply_to(msg, "❌ Invalid mobile! Enter 10 digits."); return
        key_info, status = check_key(api_key, "mobile")
        if not key_info:
            bot.reply_to(msg, f"❌ {status}"); return
        bot.reply_to(msg, f"🔍 Searching Mobile: {number}...")
        result, api_used = call_real_api(number, "mobile")
        if result:
            use_key(api_key)
            log_search(api_key, "mobile", number, True, json.dumps(result)[:500])
            formatted = format_response(result, "MOBILE", api_used)
            formatted += f"\n\n📊 Remaining: {key_info['remaining'] - 1}/{key_info['limit']}"
            send_long_message(msg, formatted)
        else:
            log_search(api_key, "mobile", number, False)
            bot.reply_to(msg, f"❌ No mobile data found for {number}\n\n📊 Remaining: {key_info['remaining']}/{key_info['limit']}")
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {str(e)}")

@bot.message_handler(commands=['family'])
def family_search(msg):
    try:
        parts = msg.text.split()
        if len(parts) < 3:
            bot.reply_to(msg, "❌ Usage: /family API_KEY 12_DIGIT_NUMBER\n\nExample: /family YourKey 123456789012")
            return
        api_key = parts[1]; number = parts[2]
        key_info, status = check_key(api_key, "family")
        if not key_info:
            bot.reply_to(msg, f"❌ {status}"); return
        bot.reply_to(msg, f"🔍 Searching Family: {number}...")
        result, api_used = call_real_api(number, "family")
        if result:
            use_key(api_key)
            log_search(api_key, "family", number, True, json.dumps(result)[:500])
            formatted = format_response(result, "FAMILY", api_used)
            formatted += f"\n\n📊 Remaining: {key_info['remaining'] - 1}/{key_info['limit']}"
            send_long_message(msg, formatted)
        else:
            log_search(api_key, "family", number, False)
            bot.reply_to(msg, f"❌ No family data found for {number}\n\n📊 Remaining: {key_info['remaining']}/{key_info['limit']}")
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {str(e)}")

@bot.message_handler(commands=['tg'])
def tg_search(msg):
    try:
        parts = msg.text.split()
        if len(parts) < 3:
            bot.reply_to(msg, "❌ Usage: /tg API_KEY TELEGRAM_ID\n\nExample: /tg YourKey 123456789")
            return
        api_key = parts[1]; number = parts[2]
        key_info, status = check_key(api_key, "telegram")
        if not key_info:
            bot.reply_to(msg, f"❌ {status}"); return
        bot.reply_to(msg, f"🔍 Searching Telegram: {number}...")
        result, api_used = call_real_api(number, "telegram")
        if result:
            use_key(api_key)
            log_search(api_key, "telegram", number, True, json.dumps(result)[:500])
            formatted = format_response(result, "TELEGRAM", api_used)
            formatted += f"\n\n📊 Remaining: {key_info['remaining'] - 1}/{key_info['limit']}"
            send_long_message(msg, formatted)
        else:
            log_search(api_key, "telegram", number, False)
            bot.reply_to(msg, f"❌ No telegram data found for {number}\n\n📊 Remaining: {key_info['remaining']}/{key_info['limit']}")
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {str(e)}")
# ==================== BACKUP & RESTORE ====================
@bot.message_handler(commands=['backup'])
def backup_data(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(tempfile.gettempdir(), f"backup_{timestamp}.zip")
    db_copy = os.path.join(tempfile.gettempdir(), f"db_{timestamp}.db")
    
    try:
        bot.reply_to(msg, "📦 Creating backup...")
        
        # Safe DB backup (using sqlite backup API - prevents corruption)
        if os.path.exists("api_system.db"):
            src = sqlite3.connect("api_system.db")
            dst = sqlite3.connect(db_copy)
            src.backup(dst)
            src.close()
            dst.close()
        
        # Create zip
        with zipfile.ZipFile(backup_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            if os.path.exists(db_copy):
                zf.write(db_copy, "api_system.db")
            for f in ["apis_config.json", "replace_rules.json", "proxies.json"]:
                if os.path.exists(f):
                    zf.write(f, f)
        
        size = os.path.getsize(backup_path)
        
        # Get stats
        conn = sqlite3.connect("api_system.db")
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM users")
        users_count = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM logs")
        logs_count = cur.fetchone()[0]
        conn.close()
        
        caption = (
            f"✅ BACKUP CREATED\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📅 Time: {timestamp}\n"
            f"📦 Size: {size/1024:.1f} KB\n"
            f"👥 Users: {users_count}\n"
            f"📜 Logs: {logs_count}\n"
            f"📡 API Types: {len(REAL_APIS)}\n"
            f"🔄 Replace Rules: {len(REPLACE_RULES)}\n"
            f"🌐 Proxies: {len(PROXY_DATA['list'])}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📌 RESTORE KARNE KE LIYE:\n"
            f"1. Backup .zip file ko save karo\n"
            f"2. Us file pe REPLY karke /restore bhejo"
        )
        
        with open(backup_path, 'rb') as f:
            bot.send_document(msg.chat.id, f, caption=caption)
        
        # Cleanup
        os.remove(backup_path)
        if os.path.exists(db_copy):
            os.remove(db_copy)
    except Exception as e:
        bot.reply_to(msg, f"❌ Backup failed: {str(e)}")

@bot.message_handler(commands=['restore'])
def restore_data(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    
    if not msg.reply_to_message or not msg.reply_to_message.document:
        bot.reply_to(msg, """❌ RESTORE USAGE:

1️⃣ Pehle bot se backup .zip file le lo (/backup)
2️⃣ Backup .zip file ko bot ko forward karo
3️⃣ Us file pe **REPLY** karke /restore bhejo

⚠️ Warning: Restore current data ko replace kar dega!""")
        return
    
    doc = msg.reply_to_message.document
    if not doc.file_name.endswith('.zip'):
        bot.reply_to(msg, "❌ Sirf .zip backup files supported hain")
        return
    
    try:
        status_msg = bot.reply_to(msg, "⏳ Downloading backup file...")
        
        # Download file
        file_info = bot.get_file(doc.file_id)
        downloaded = bot.download_file(file_info.file_path)
        
        backup_path = os.path.join(tempfile.gettempdir(), f"restore_{int(time.time())}.zip")
        with open(backup_path, 'wb') as f:
            f.write(downloaded)
        
        # Extract
        extract_dir = tempfile.mkdtemp()
        with zipfile.ZipFile(backup_path, 'r') as zf:
            zf.extractall(extract_dir)
        
        # Verify valid files
        valid_files = ["api_system.db", "apis_config.json", "replace_rules.json", "proxies.json"]
        found = [f for f in valid_files if os.path.exists(os.path.join(extract_dir, f))]
        
        if not found:
            bot.edit_message_text(
                "❌ Invalid backup - koi valid file nahi mili",
                msg.chat.id, status_msg.message_id
            )
            return
        
        bot.edit_message_text(
            f"⏳ Restoring {len(found)} file(s)...",
            msg.chat.id, status_msg.message_id
        )
        
        # Replace files
        for f in found:
            shutil.copy2(os.path.join(extract_dir, f), f)
        
        # Reload in-memory data
        global REAL_APIS, REPLACE_RULES, PROXY_DATA
        REAL_APIS = load_apis()
        REPLACE_RULES = load_replace_rules()
        PROXY_DATA = load_proxies()
        
        # Ensure DB valid
        init_db()
        
        # Cleanup
        os.remove(backup_path)
        shutil.rmtree(extract_dir, ignore_errors=True)
        
        bot.edit_message_text(
            f"✅ RESTORE SUCCESSFUL!\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 Files restored:\n" +
            "\n".join(f" • {f}" for f in found) +
            f"\n━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔄 In-memory data reloaded\n"
            f"📡 API Types: {len(REAL_APIS)}\n"
            f"🔄 Replace Rules: {len(REPLACE_RULES)}\n"
            f"🌐 Proxies: {len(PROXY_DATA['list'])}",
            msg.chat.id, status_msg.message_id
        )
        print(f"✅ Restore done from {doc.file_name}")
    except Exception as e:
        bot.reply_to(msg, f"❌ Restore failed: {str(e)}")
# ==================== GENERIC/CUSTOM TYPE SEARCH ====================
@bot.message_handler(func=lambda m: m.text and m.text.startswith('/') and
                     m.text.split()[0][1:].lower() not in [
                         'start','genkey','aadhaar','mobile','family','tg','keys','info',
                         'block','unblock','delete','extend','stats','logs','admin','types',
                         'addapi','removeapi','toggleapi','editapi','listapis','reloadapis',
                         'addproxy','listproxy','toggleproxy','clearproxy',
                         'addreplace','removereplace','listreplace','clearreplace',
                         'backup','restore'    # <-- YE ADD KARO
                     ])
def custom_type_search(msg):
    """Handle any custom type registered via /addapi"""
    try:
        parts = msg.text.split()
        if len(parts) < 3:
            return
        cmd = parts[0][1:].lower()
        if cmd not in REAL_APIS:
            return
        api_key = parts[1]; number = parts[2]
        key_info, status = check_key(api_key, cmd)
        if not key_info:
            bot.reply_to(msg, f"❌ {status}"); return
        bot.reply_to(msg, f"🔍 Searching {cmd.upper()}: {number}...")
        result, api_used = call_real_api(number, cmd)
        if result:
            use_key(api_key)
            log_search(api_key, cmd, number, True, json.dumps(result)[:500])
            formatted = format_response(result, cmd.upper(), api_used)
            formatted += f"\n\n📊 Remaining: {key_info['remaining'] - 1}/{key_info['limit']}"
            send_long_message(msg, formatted)
        else:
            log_search(api_key, cmd, number, False)
            bot.reply_to(msg, f"❌ No {cmd} data found for {number}\n\n📊 Remaining: {key_info['remaining']}/{key_info['limit']}")
    except Exception as e:
        bot.reply_to(msg, f"❌ Error: {str(e)}")

# ==================== KEY MANAGEMENT ====================
@bot.message_handler(commands=['keys'])
def list_keys(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    conn = sqlite3.connect("api_system.db")
    cur = conn.cursor()
    cur.execute("SELECT api_key, name, expiry, used, limit_req, allowed_types, status FROM users ORDER BY created_at DESC")
    rows = cur.fetchall()
    conn.close()
    if not rows:
        bot.reply_to(msg, "❌ No keys found"); return
    text = "🔑 ALL API KEYS\n━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
    for row in rows:
        key, name, expiry, used, limit_req, types, status = row
        try:
            days_left = (datetime.strptime(expiry, "%Y-%m-%d %H:%M:%S") - datetime.now()).days
        except:
            days_left = "?"
        status_icon = "✅" if status == 'active' else "❌"
        text += f"{status_icon} {name}\n"
        text += f" 📌 {key[:100]}...\n"
        text += f" 🏷️ {types.upper()} | 📊 {used}/{limit_req} | ⏰ {days_left}d left\n\n"
    send_long_message(msg, text[:4000])

@bot.message_handler(commands=['info'])
def key_info_cmd(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        search = msg.text.split()[1]
        conn = sqlite3.connect("api_system.db")
        cur = conn.cursor()
        cur.execute("SELECT api_key, name, expiry, used, limit_req, allowed_types, created_at, status FROM users WHERE api_key LIKE ? OR name LIKE ?", (f'%{search}%', f'%{search}%'))
        row = cur.fetchone()
        conn.close()
        if not row:
            bot.reply_to(msg, "❌ Key not found"); return
        key, name, expiry, used, limit_req, types, created, status = row
        days_left = (datetime.strptime(expiry, "%Y-%m-%d %H:%M:%S") - datetime.now()).days
        text = f"""📊 KEY DETAILS
━━━━━━━━━━━━━━━━━━━━━━━━━━
🔑 KEY: {key}
📛 NAME: {name}
🟢 STATUS: {status.upper()}
🏷️ ACCESS: {types.upper()}
📅 CREATED: {created[:10]}
⏰ EXPIRY: {expiry[:10]} ({days_left} days left)
📊 USAGE: {used}/{limit_req} ({used/limit_req*100:.1f}%)
━━━━━━━━━━━━━━━━━━━━━━━━━━
🔧 COMMANDS:
/block {key[:20]}
/unblock {key[:20]}
/extend {key[:20]} 30
/delete {key[:20]}"""
        bot.reply_to(msg, text)
    except:
        bot.reply_to(msg, "❌ Usage: /info KEY_NAME")

@bot.message_handler(commands=['block'])
def block_key(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        search = msg.text.split()[1]
        conn = sqlite3.connect("api_system.db")
        cur = conn.cursor()
        cur.execute("UPDATE users SET status = 'blocked' WHERE api_key LIKE ? OR name LIKE ?", (f'%{search}%', f'%{search}%'))
        conn.commit(); conn.close()
        bot.reply_to(msg, f"✅ Key blocked: {search}")
    except:
        bot.reply_to(msg, "❌ Usage: /block KEY_NAME")

@bot.message_handler(commands=['unblock'])
def unblock_key(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        search = msg.text.split()[1]
        conn = sqlite3.connect("api_system.db")
        cur = conn.cursor()
        cur.execute("UPDATE users SET status = 'active' WHERE api_key LIKE ? OR name LIKE ?", (f'%{search}%', f'%{search}%'))
        conn.commit(); conn.close()
        bot.reply_to(msg, f"✅ Key unblocked: {search}")
    except:
        bot.reply_to(msg, "❌ Usage: /unblock KEY_NAME")

@bot.message_handler(commands=['delete'])
def delete_key(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        search = msg.text.split()[1]
        conn = sqlite3.connect("api_system.db")
        cur = conn.cursor()
        cur.execute("DELETE FROM users WHERE api_key LIKE ? OR name LIKE ?", (f'%{search}%', f'%{search}%'))
        conn.commit(); conn.close()
        bot.reply_to(msg, f"✅ Key deleted: {search}")
    except:
        bot.reply_to(msg, "❌ Usage: /delete KEY_NAME")

@bot.message_handler(commands=['extend'])
def extend_key(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    try:
        parts = msg.text.split()
        search = parts[1]
        days = int(parts[2]) if len(parts) > 2 else 30
        conn = sqlite3.connect("api_system.db")
        cur = conn.cursor()
        cur.execute("SELECT expiry FROM users WHERE api_key LIKE ? OR name LIKE ?", (f'%{search}%', f'%{search}%'))
        row = cur.fetchone()
        if row:
            new_expiry = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S") + timedelta(days=days)
            cur.execute("UPDATE users SET expiry = ? WHERE api_key LIKE ? OR name LIKE ?", (new_expiry.strftime("%Y-%m-%d %H:%M:%S"), f'%{search}%', f'%{search}%'))
            conn.commit()
            bot.reply_to(msg, f"✅ Key extended by {days} days")
        else:
            bot.reply_to(msg, "❌ Key not found")
        conn.close()
    except:
        bot.reply_to(msg, "❌ Usage: /extend KEY_NAME DAYS")

@bot.message_handler(commands=['stats'])
def show_stats(msg):
    conn = sqlite3.connect("api_system.db")
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users")
    total = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM users WHERE status = 'active'")
    active = cur.fetchone()[0]
    cur.execute("SELECT SUM(used) FROM users")
    total_req = cur.fetchone()[0] or 0
    conn.close()
    text = f"""📊 SYSTEM STATISTICS
━━━━━━━━━━━━━━━━━━━━━━━━━━
🔑 KEYS:
├ TOTAL: {total}
├ ACTIVE: {active}
└ TOTAL REQUESTS: {total_req}

📡 REAL APIS:"""
    for t, lst in REAL_APIS.items():
        text += f"\n├ {t.upper()}: {len(lst)} APIs"
    text += f"""

🌐 PROXY: {'ENABLED' if PROXY_DATA.get('enabled') else 'DISABLED'} ({len(PROXY_DATA['list'])} proxies)
━━━━━━━━━━━━━━━━━━━━━━━━━━
🟢 SYSTEM: HEALTHY
📡 BOT: RUNNING
💾 DATABASE: CONNECTED"""
    bot.reply_to(msg, text)

@bot.message_handler(commands=['logs'])
def show_logs(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    conn = sqlite3.connect("api_system.db")
    cur = conn.cursor()
    cur.execute("SELECT api_key, search_type, number, success, timestamp FROM logs ORDER BY timestamp DESC LIMIT 30")
    rows = cur.fetchall()
    conn.close()
    if not rows:
        bot.reply_to(msg, "❌ No logs found"); return
    text = "📜 RECENT SEARCHES\n━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
    for row in rows:
        api_key, search_type, number, success, timestamp = row
        icon = "✅" if success else "❌"
        text += f"{icon} {search_type.upper()} - {number}\n"
        text += f" 🔑 {api_key[:50]}...\n"
        text += f" ⏰ {timestamp[:16]}\n\n"
    send_long_message(msg, text[:4000])

@bot.message_handler(commands=['admin'])
def admin_panel(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ Unauthorized"); return
    conn = sqlite3.connect("api_system.db")
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users")
    total = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM users WHERE status = 'active'")
    active = cur.fetchone()[0]
    conn.close()
    text = f"""🔐 ADMIN PANEL
━━━━━━━━━━━━━━━━━━━━━━━━━━
📊 STATS:
├ KEYS: {total}
├ ACTIVE: {active}
└ API TYPES: {len(REAL_APIS)}

🔑 KEY MANAGEMENT:
/genkey /keys /info /block /unblock /extend /delete

🔍 SEARCH COMMANDS:
/aadhaar /mobile /family /tg (ya apna custom type)

📡 API: {MY_URL}/api?key=KEY&number=NUMBER&type=TYPE

🔧 API MANAGEMENT (ADMIN):
/addapi /removeapi /toggleapi /editapi /listapis /reloadapis /types

🌐 PROXY MANAGEMENT (ADMIN):
/addproxy /listproxy /toggleproxy /clearproxy

🔄 REPLACE RULES (ADMIN):
/addreplace /removereplace /listreplace /clearreplace

💾 BACKUP & RESTORE (ADMIN):
/backup - Create full backup
/restore - Reply to backup file to restore
"""
    bot.reply_to(msg, text)

# ==================== API ENDPOINT ====================
@app.route("/api", methods=['GET'])
def api_endpoint():
    api_key = request.args.get("key")
    number = request.args.get("number")
    api_type = request.args.get("type", "mobile")

    if not api_key:
        return jsonify({"error": "API key required"})
    if not number:
        return jsonify({"error": "Number required"})
    if api_type not in REAL_APIS:
        return jsonify({"error": f"Invalid type. Available: {list(REAL_APIS.keys())}"})

    key_info, status = check_key(api_key, api_type)
    if not key_info:
        return jsonify({"error": status})

    result, api_used = call_real_api(number, api_type)
    if result:
        use_key(api_key)
        log_search(api_key, api_type, number, True, json.dumps(result)[:500])
        return jsonify({
            "success": True,
            "key": key_info['name'],
            "remaining": key_info['remaining'] - 1,
            "limit": key_info['limit'],
            "type": api_type,
            "api_used": api_used,
            "data": result
        })
    else:
        log_search(api_key, api_type, number, False)
        return jsonify({"success": False, "error": "No data found"})

@app.route("/health", methods=['GET'])
def health():
    return jsonify({"status": "healthy", "timestamp": datetime.now().isoformat()})

@app.route("/", methods=['GET'])
def home():
    return jsonify({"service": "API Management System", "status": "running"})

# ==================== KEEP ALIVE ====================
def keep_alive():
    while True:
        try:
            requests.get(f"{MY_URL}/health", timeout=10)
        except:
            pass
        time.sleep(270)

# ==================== MAIN ====================
if __name__ == "__main__":
    print("=" * 50)
    print("🔥 REAL API SYSTEM STARTING")
    print("=" * 50)
    print("✅ REPLACE RULES LOADED:", len(REPLACE_RULES))
    print("✅ REAL APIS LOADED:")
    for k, v in REAL_APIS.items():
        print(f" 📡 {k.upper()}: {len(v)} APIs")
    print(f"✅ PROXIES: {len(PROXY_DATA['list'])} (enabled={PROXY_DATA.get('enabled')})")
    print(f"✅ Bot running")
    print(f"✅ API on port {PORT}")
    print("=" * 50)

    threading.Thread(target=keep_alive, daemon=True).start()

    def run_bot():
        bot.infinity_polling(timeout=60)
    threading.Thread(target=run_bot, daemon=True).start()

    app.run(host="0.0.0.0", port=PORT)
