import os
import json
import sqlite3
from datetime import datetime, timezone
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# PostgreSQL is preferred for permanent storage on Render.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

# Safe fallback: use a writable local path. No /var/data permission error.
SQLITE_PATH = os.getenv("SQLITE_PATH", "/tmp/toolmowis.db")


DEFAULT_PRICING = {
    "base1": 33000, "sale1": 0,
    "base2": 41000, "sale2": 0,
    "base3": 53000, "sale3": 0,
    "saleExpiry": None,
    "durationMs": 5400000,
    "durationLabel": "90 phút",
    "plans": {
        "1": {"base": 33000, "sale": 0, "saleExpiry": None},
        "2": {"base": 41000, "sale": 0, "saleExpiry": None},
        "3": {"base": 53000, "sale": 0, "saleExpiry": None},
    },
}

DEFAULT_STATUS = {"locked": False, "message": ""}


def use_pg():
    return bool(DATABASE_URL)


def pg_conn():
    import psycopg2
    return psycopg2.connect(DATABASE_URL)


def sql_conn():
    parent = os.path.dirname(SQLITE_PATH)
    if parent:
        os.makedirs(parent, exist_ok=True)
    return sqlite3.connect(SQLITE_PATH)


def init_db():
    if use_pg():
        con = pg_conn()
        cur = con.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                k TEXT PRIMARY KEY,
                v TEXT NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS keys (
                key TEXT PRIMARY KEY,
                username TEXT,
                exp BIGINT,
                max_devices INTEGER DEFAULT 1,
                accounts TEXT NOT NULL DEFAULT '[]',
                created BIGINT
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS accounts (
                account_id TEXT PRIMARY KEY,
                name TEXT,
                email TEXT,
                password TEXT,
                assigned_key TEXT,
                assigned_exp BIGINT,
                max_devices INTEGER DEFAULT 1,
                deleted BOOLEAN DEFAULT FALSE,
                created BIGINT
            )
        """)
        con.commit()
        cur.close()
        con.close()
    else:
        con = sql_conn()
        cur = con.cursor()
        cur.execute("CREATE TABLE IF NOT EXISTS app_settings (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
        cur.execute("""CREATE TABLE IF NOT EXISTS keys (
            key TEXT PRIMARY KEY, username TEXT, exp INTEGER,
            max_devices INTEGER DEFAULT 1, accounts TEXT NOT NULL DEFAULT '[]',
            created INTEGER)""")
        cur.execute("""CREATE TABLE IF NOT EXISTS accounts (
            account_id TEXT PRIMARY KEY, name TEXT, email TEXT, password TEXT,
            assigned_key TEXT, assigned_exp INTEGER, max_devices INTEGER DEFAULT 1,
            deleted INTEGER DEFAULT 0, created INTEGER)""")
        con.commit()
        con.close()


def now_ms():
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def get_setting(k, default):
    if use_pg():
        con = pg_conn()
        cur = con.cursor()
        cur.execute("SELECT v FROM app_settings WHERE k=%s", (k,))
        row = cur.fetchone()
        cur.close()
        con.close()
    else:
        con = sql_conn()
        cur = con.cursor()
        cur.execute("SELECT v FROM app_settings WHERE k=?", (k,))
        row = cur.fetchone()
        con.close()

    if not row:
        return default
    try:
        return json.loads(row[0])
    except Exception:
        return default


def set_setting(k, value):
    raw = json.dumps(value, ensure_ascii=False)
    if use_pg():
        con = pg_conn()
        cur = con.cursor()
        cur.execute("""
            INSERT INTO app_settings(k,v) VALUES(%s,%s)
            ON CONFLICT(k) DO UPDATE SET v=EXCLUDED.v
        """, (k, raw))
        con.commit()
        cur.close()
        con.close()
    else:
        con = sql_conn()
        cur = con.cursor()
        cur.execute("INSERT OR REPLACE INTO app_settings(k,v) VALUES(?,?)", (k, raw))
        con.commit()
        con.close()


def normalize_pricing(p):
    p = p or {}
    plans = p.get("plans") or {}
    out = dict(DEFAULT_PRICING)
    out["plans"] = {}

    for n in (1, 2, 3):
        x = plans.get(str(n), plans.get(n, {}))
        base = int(x.get("base", p.get(f"base{n}", DEFAULT_PRICING[f"base{n}"])) or 0)
        sale = int(x.get("sale", p.get(f"sale{n}", DEFAULT_PRICING[f"sale{n}"])) or 0)
        expiry = x.get("saleExpiry", p.get("saleExpiry"))
        out[f"base{n}"] = base
        out[f"sale{n}"] = sale
        out["plans"][str(n)] = {"base": base, "sale": sale, "saleExpiry": expiry}

    out["saleExpiry"] = p.get("saleExpiry")
    out["durationMs"] = p.get("durationMs", DEFAULT_PRICING["durationMs"])
    out["durationLabel"] = p.get("durationLabel", DEFAULT_PRICING["durationLabel"])
    return out


@app.get("/")
def home():
    return jsonify({
        "ok": True,
        "service": "Toolmowis API",
        "status": "online"
    })


@app.get("/health")
def health():
    return jsonify({
        "ok": True,
        "database": "postgres" if use_pg() else "sqlite"
    })


@app.get("/pricing")
def get_pricing():
    return jsonify(get_setting("pricing", DEFAULT_PRICING))


@app.post("/pricing")
def save_pricing():
    data = request.get_json(silent=True) or {}
    p = normalize_pricing(data)

    for n in (1, 2, 3):
        base, sale = p[f"base{n}"], p[f"sale{n}"]
        if base <= 0:
            return jsonify({"error": f"base{n} invalid"}), 400
        if sale < 0 or (sale > 0 and sale >= base):
            return jsonify({"error": f"sale{n} must be lower than base{n}"}), 400

    set_setting("pricing", p)
    return jsonify({"ok": True, "pricing": p})


@app.get("/api/status")
def get_status():
    return jsonify(get_setting("status", DEFAULT_STATUS))


@app.post("/api/status")
def save_status():
    data = request.get_json(silent=True) or {}
    status = {
        "locked": bool(data.get("locked", False)),
        "message": str(data.get("message", "") or "")
    }
    set_setting("status", status)
    return jsonify({"ok": True, **status})


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "10000")))
else:
    init_db()


def use_pg():
    return bool(DATABASE_URL)


def pg_conn():
    import psycopg2
    return psycopg2.connect(DATABASE_URL)


def sql_conn():
    return sqlite3.connect(SQLITE_PATH)


def init_db():
    if use_pg():
        con = pg_conn()
        cur = con.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                k TEXT PRIMARY KEY,
                v TEXT NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS keys (
                key TEXT PRIMARY KEY,
                username TEXT,
                exp BIGINT,
                max_devices INTEGER DEFAULT 1,
                accounts TEXT NOT NULL DEFAULT '[]',
                created BIGINT,
                deleted BOOLEAN NOT NULL DEFAULT FALSE
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS accounts (
                account_id TEXT PRIMARY KEY,
                name TEXT,
                email TEXT,
                password TEXT,
                assigned_key TEXT,
                assigned_exp BIGINT,
                max_devices INTEGER DEFAULT 1,
                created BIGINT,
                deleted BOOLEAN NOT NULL DEFAULT FALSE
            )
        """)
        try:
            cur.execute("ALTER TABLE accounts ADD COLUMN deleted BOOLEAN NOT NULL DEFAULT FALSE")
        except Exception:
            con.rollback()
            cur = con.cursor()
        con.commit()
        cur.close()
        con.close()
    else:
        con = sql_conn()
        cur = con.cursor()
        cur.execute("CREATE TABLE IF NOT EXISTS app_settings (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
        cur.execute("""CREATE TABLE IF NOT EXISTS keys (
            key TEXT PRIMARY KEY, username TEXT, exp INTEGER,
            max_devices INTEGER DEFAULT 1, accounts TEXT NOT NULL DEFAULT '[]',
            created INTEGER, deleted INTEGER NOT NULL DEFAULT 0)""")
        cur.execute("""CREATE TABLE IF NOT EXISTS accounts (
            account_id TEXT PRIMARY KEY, name TEXT, email TEXT, password TEXT,
            assigned_key TEXT, assigned_exp INTEGER, max_devices INTEGER DEFAULT 1,
            created INTEGER, deleted INTEGER NOT NULL DEFAULT 0)""")
        try:
            cur.execute("ALTER TABLE accounts ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0")
        except Exception:
            pass
        con.commit()
        con.close()


def get_setting(k, default):
    if use_pg():
        con = pg_conn(); cur = con.cursor()
        cur.execute("SELECT v FROM app_settings WHERE k=%s", (k,))
        row = cur.fetchone(); cur.close(); con.close()
    else:
        con = sql_conn(); cur = con.cursor()
        cur.execute("SELECT v FROM app_settings WHERE k=?", (k,))
        row = cur.fetchone(); con.close()
    if not row:
        return default
    try:
        return json.loads(row[0])
    except Exception:
        return default


def set_setting(k, value):
    raw = json.dumps(value, ensure_ascii=False)
    if use_pg():
        con = pg_conn(); cur = con.cursor()
        cur.execute("""
            INSERT INTO app_settings(k,v) VALUES(%s,%s)
            ON CONFLICT(k) DO UPDATE SET v=EXCLUDED.v
        """, (k, raw))
        con.commit(); cur.close(); con.close()
    else:
        con = sql_conn(); cur = con.cursor()
        cur.execute("INSERT OR REPLACE INTO app_settings(k,v) VALUES(?,?)", (k, raw))
        con.commit(); con.close()


def now_ms():
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def normalize_pricing(p):
    p = p or {}
    plans = p.get("plans") or p.get("pricingByDevices") or {}
    out = dict(DEFAULT_PRICING)
    for n in (1, 2, 3):
        x = plans.get(str(n), plans.get(n, {})) if isinstance(plans, dict) else {}
        base = int(x.get("base", p.get(f"base{n}", DEFAULT_PRICING[f"base{n}"])) or 0)
        sale = int(x.get("sale", p.get(f"sale{n}", DEFAULT_PRICING[f"sale{n}"])) or 0)
        expiry = x.get("saleExpiry", p.get("saleExpiry"))
        out[f"base{n}"] = base
        out[f"sale{n}"] = sale
        out["plans"][str(n)] = {"base": base, "sale": sale, "saleExpiry": expiry}
    out["saleExpiry"] = p.get("saleExpiry")
    out["durationMs"] = p.get("durationMs", out["durationMs"])
    out["durationLabel"] = p.get("durationLabel", out["durationLabel"])
    return out


@app.get("/health")
def health():
    return jsonify({"ok": True, "database": "postgres" if use_pg() else "sqlite"})


@app.get("/pricing")
def get_pricing():
    return jsonify(get_setting("pricing", DEFAULT_PRICING))


@app.post("/pricing")
def save_pricing():
    data = request.get_json(silent=True) or {}
    p = normalize_pricing(data)
    for n in (1, 2, 3):
        base, sale = p[f"base{n}"], p[f"sale{n}"]
        if base <= 0:
            return jsonify({"error": f"base{n} invalid"}), 400
        if sale < 0 or (sale > 0 and sale >= base):
            return jsonify({"error": f"sale{n} must be lower than base{n}"}), 400
    set_setting("pricing", p)
    return jsonify({"ok": True, "pricing": p})


@app.get("/api/status")
def get_status():
    return jsonify(get_setting("status", DEFAULT_STATUS))


@app.post("/api/status")
def save_status():
    data = request.get_json(silent=True) or {}
    status = {
        "locked": bool(data.get("locked", False)),
        "message": str(data.get("message", "") or "")
    }
    set_setting("status", status)
    return jsonify({"ok": True, **status})


def get_key(code):
    if use_pg():
        con = pg_conn(); cur = con.cursor()
        cur.execute("SELECT key,username,exp,max_devices,accounts,created FROM keys WHERE key=%s", (code,))
        row = cur.fetchone(); cur.close(); con.close()
    else:
        con = sql_conn(); cur = con.cursor()
        cur.execute("SELECT key,username,exp,max_devices,accounts,created FROM keys WHERE key=?", (code,))
        row = cur.fetchone(); con.close()
    if not row:
        return None
    return {
        "key": row[0], "user": row[1], "exp": row[2],
        "maxDevices": row[3], "accounts": json.loads(row[4] or "[]"),
        "created": row[5]
    }


def save_key(k):
    accounts = json.dumps(list(dict.fromkeys(k.get("accounts", []))))
    if use_pg():
        con = pg_conn(); cur = con.cursor()
        cur.execute("""
            INSERT INTO keys(key,username,exp,max_devices,accounts,created)
            VALUES(%s,%s,%s,%s,%s,%s)
            ON CONFLICT(key) DO UPDATE SET username=EXCLUDED.username,
            exp=EXCLUDED.exp,max_devices=EXCLUDED.max_devices,
            accounts=EXCLUDED.accounts
        """, (k["key"], k.get("user"), k.get("exp"), k.get("maxDevices",1), accounts, k.get("created",now_ms())))
        con.commit(); cur.close(); con.close()
    else:
        con = sql_conn(); cur = con.cursor()
        cur.execute("""INSERT OR REPLACE INTO keys
            (key,username,exp,max_devices,accounts,created)
            VALUES(?,?,?,?,?,?)""",
            (k["key"], k.get("user"), k.get("exp"), k.get("maxDevices",1), accounts, k.get("created",now_ms())))
        con.commit(); con.close()


@app.post("/create-key")
def create_key():
    d = request.get_json(silent=True) or {}
    code = str(d.get("key","")).strip()
    if not code:
        return jsonify({"error":"missing key"}), 400
    k = {
        "key": code, "user": d.get("user",""),
        "exp": int(d.get("exp") or 0),
        "maxDevices": max(1, int(d.get("maxDevices") or 1)),
        "accounts": [], "created": now_ms()
    }
    save_key(k)
    return jsonify({"ok": True, "key": k})


@app.post("/assign-key")
def assign_key():
    d = request.get_json(silent=True) or {}
    code = str(d.get("key","")).strip()
    k = {
        "key": code, "user": d.get("accountId",""),
        "exp": int(d.get("exp") or 0),
        "maxDevices": max(1, int(d.get("maxDevices") or 1)),
        "accounts": [], "created": now_ms()
    }
    save_key(k)
    return jsonify({"ok": True, "key": k})


@app.post("/verify-key")
def verify_key():
    d = request.get_json(silent=True) or {}
    code = str(d.get("key","")).strip()
    account_id = str(d.get("accountId") or d.get("email") or "").strip()
    if not code or not account_id:
        return jsonify({"ok": False, "error":"missing key/accountId"}), 400

    # Tài khoản đã bị admin xoá không được tiếp tục dùng key.
    if use_pg():
        con=pg_conn(); cur=con.cursor(); cur.execute("SELECT deleted FROM accounts WHERE account_id=%s", (account_id,)); ar=cur.fetchone(); cur.close(); con.close()
    else:
        con=sql_conn(); cur=con.cursor(); cur.execute("SELECT deleted FROM accounts WHERE account_id=?", (account_id,)); ar=cur.fetchone(); con.close()
    if ar and bool(ar[0]):
        return jsonify({"ok":False,"valid":False,"error":"ACCOUNT_DELETED","deleted":True}),410

    k = get_key(code)
    if not k:
        return jsonify({"ok": False, "error":"KEY_NOT_FOUND"}), 404

    if k["exp"] and now_ms() >= int(k["exp"]):
        return jsonify({"ok": False, "error":"KEY_EXPIRED", "exp":k["exp"]}), 403

    accounts = list(dict.fromkeys(k["accounts"]))
    if account_id not in accounts:
        if len(accounts) >= int(k["maxDevices"]):
            return jsonify({
                "ok": False, "error":"KEY_LIMIT_REACHED",
                "used":len(accounts), "maxDevices":k["maxDevices"]
            }), 403
        accounts.append(account_id)
        k["accounts"] = accounts
        save_key(k)

    return jsonify({
        "ok": True,
        "key": code,
        "accountId": account_id,
        "used": len(accounts),
        "maxDevices": k["maxDevices"],
        "status": f"{len(accounts)}/{k['maxDevices']}",
        "exp": k["exp"]
    })


@app.post("/register")
def register():
    d = request.get_json(silent=True) or {}
    aid = str(d.get("id") or d.get("accountId") or "").strip()
    name = str(d.get("name") or "").strip()
    email = str(d.get("email") or "").strip().lower()
    password = str(d.get("password") or "")
    if not aid or not name or not email or not password:
        return jsonify({"ok": False, "error": "Thiếu thông tin tài khoản"}), 400
    if use_pg():
        con=pg_conn(); cur=con.cursor()
        cur.execute("SELECT account_id,deleted FROM accounts WHERE account_id=%s OR email=%s", (aid,email))
        row=cur.fetchone()
        if row:
            cur.close(); con.close()
            if row[1]: return jsonify({"ok":False,"error":"ACCOUNT_DELETED","deleted":True}),410
            return jsonify({"ok":False,"error":"ACCOUNT_EXISTS"}),409
        cur.execute("INSERT INTO accounts(account_id,name,email,password,assigned_key,assigned_exp,max_devices,created,deleted) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,FALSE)", (aid,name,email,password,d.get("assignedKey"),d.get("assignedExp"),int(d.get("maxDevices") or 1),now_ms()))
        con.commit(); cur.close(); con.close()
    else:
        con=sql_conn(); cur=con.cursor()
        cur.execute("SELECT account_id,deleted FROM accounts WHERE account_id=? OR email=?", (aid,email))
        row=cur.fetchone()
        if row:
            con.close()
            if row[1]: return jsonify({"ok":False,"error":"ACCOUNT_DELETED","deleted":True}),410
            return jsonify({"ok":False,"error":"ACCOUNT_EXISTS"}),409
        cur.execute("INSERT INTO accounts(account_id,name,email,password,assigned_key,assigned_exp,max_devices,created,deleted) VALUES(?,?,?,?,?,?,?,?,0)", (aid,name,email,password,d.get("assignedKey"),d.get("assignedExp"),int(d.get("maxDevices") or 1),now_ms()))
        con.commit(); con.close()
    return jsonify({"ok":True,"account":d})


@app.post("/login")
def login():
    d=request.get_json(silent=True) or {}
    email=str(d.get("email") or "").strip().lower(); password=str(d.get("password") or "")
    if use_pg():
        con=pg_conn(); cur=con.cursor(); cur.execute("SELECT account_id,name,email,password,assigned_key,assigned_exp,max_devices,created FROM accounts WHERE email=%s AND deleted=FALSE",(email,)); row=cur.fetchone(); cur.close(); con.close()
    else:
        con=sql_conn(); cur=con.cursor(); cur.execute("SELECT account_id,name,email,password,assigned_key,assigned_exp,max_devices,created FROM accounts WHERE email=? AND deleted=0",(email,)); row=cur.fetchone(); con.close()
    if not row or row[3] != password: return jsonify({"ok":False,"error":"INVALID_LOGIN"}),401
    return jsonify({"ok":True,"account":{"id":row[0],"name":row[1],"email":row[2],"password":row[3],"assignedKey":row[4],"assignedExp":row[5],"maxDevices":row[6],"created":row[7]}})


@app.get("/my-account")
def my_account():
    aid=str(request.args.get("id") or "").strip()
    if not aid: return jsonify({"error":"missing accountId"}),400
    if use_pg():
        con=pg_conn(); cur=con.cursor(); cur.execute("SELECT account_id,name,email,assigned_key,assigned_exp,max_devices,created,deleted FROM accounts WHERE account_id=%s",(aid,)); row=cur.fetchone(); cur.close(); con.close()
    else:
        con=sql_conn(); cur=con.cursor(); cur.execute("SELECT account_id,name,email,assigned_key,assigned_exp,max_devices,created,deleted FROM accounts WHERE account_id=?",(aid,)); row=cur.fetchone(); con.close()
    if not row: return jsonify({"error":"ACCOUNT_NOT_FOUND"}),404
    if row[7]: return jsonify({"error":"ACCOUNT_DELETED","deleted":True}),410
    return jsonify({"id":row[0],"accountId":row[0],"name":row[1],"email":row[2],"assignedKey":row[3],"assignedExp":row[4],"maxDevices":row[5],"created":row[6]})


@app.post("/delete-account")
def delete_account():
    d = request.get_json(silent=True) or {}
    aid = str(d.get("accountId", "")).strip()
    if not aid:
        return jsonify({"ok": False, "error": "missing accountId"}), 400
    if use_pg():
        con = pg_conn(); cur = con.cursor()
        cur.execute("UPDATE accounts SET deleted=TRUE WHERE account_id=%s", (aid,))
        con.commit(); cur.close(); con.close()
    else:
        con = sql_conn(); cur = con.cursor()
        cur.execute("UPDATE accounts SET deleted=1 WHERE account_id=?", (aid,))
        con.commit(); con.close()
    # Also remove this account from every key's account-slot list.
    if use_pg():
        con = pg_conn(); cur = con.cursor()
        cur.execute("SELECT key,accounts FROM keys")
        rows = cur.fetchall()
        for code, raw in rows:
            arr = [x for x in json.loads(raw or "[]") if x != aid]
            cur.execute("UPDATE keys SET accounts=%s WHERE key=%s", (json.dumps(arr), code))
        con.commit(); cur.close(); con.close()
    else:
        con = sql_conn(); cur = con.cursor()
        cur.execute("SELECT key,accounts FROM keys")
        rows = cur.fetchall()
        for code, raw in rows:
            arr = [x for x in json.loads(raw or "[]") if x != aid]
            cur.execute("UPDATE keys SET accounts=? WHERE key=?", (json.dumps(arr), code))
        con.commit(); con.close()
    return jsonify({"ok": True, "deleted": True, "accountId": aid})


@app.get("/accounts")
def accounts():
    if use_pg():
        con = pg_conn(); cur = con.cursor()
        cur.execute("SELECT account_id,name,email,assigned_key,assigned_exp,max_devices,created FROM accounts WHERE deleted=FALSE ORDER BY created DESC")
        rows = cur.fetchall(); cur.close(); con.close()
    else:
        con = sql_conn(); cur = con.cursor()
        cur.execute("SELECT account_id,name,email,assigned_key,assigned_exp,max_devices,created FROM accounts WHERE deleted=0 ORDER BY created DESC")
        rows = cur.fetchall(); con.close()
    return jsonify([{
        "id":r[0], "accountId":r[0], "name":r[1], "email":r[2],
        "assignedKey":r[3], "assignedExp":r[4], "maxDevices":r[5], "created":r[6]
    } for r in rows])


app.add_url_rule("/api/accounts", view_func=accounts)


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT","10000")))
else:
    init_db()
        
