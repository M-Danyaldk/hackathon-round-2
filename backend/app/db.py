import os, sqlite3, json, secrets, hashlib, time, re
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parents[2]
load_dotenv(ROOT/'.env')
DATA=Path(os.getenv('KIRYANA_DATA_DIR',str(ROOT/'data')))
DB=DATA/'kiryana.db'
def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return secrets.token_hex(12)
def dumps(x): return json.dumps(x,ensure_ascii=False,separators=(',',':'),default=str)
def loads(x,default=None): return json.loads(x) if x else default
def money(x):
    d=Decimal(str(x)); assert d.is_finite() and d>=0,'Invalid price'
    return int((d*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
def phone(x):
    s=re.sub(r'[^0-9+]','',str(x)); s='+92'+s[1:] if s.startswith('03') else ('+'+s if s.startswith('92') else s)
    if not re.fullmatch(r'\+923\d{9}',s): raise ValueError('Use a valid Pakistani mobile number, e.g. 03xxxxxxxxx.')
    return s
def connect():
    DATA.mkdir(parents=True,exist_ok=True); c=sqlite3.connect(DB,timeout=10,isolation_level=None); c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA busy_timeout=10000'); return c
@contextmanager
def tx(write=False):
    c=connect()
    try:
        c.execute('BEGIN IMMEDIATE' if write else 'BEGIN'); yield c; c.commit()
    except BaseException: c.rollback(); raise
    finally: c.close()
def rows(c,q,args=()): return [dict(r) for r in c.execute(q,args)]
def one(c,q,args=()):
    r=c.execute(q,args).fetchone(); return dict(r) if r else None
def audit(c,actor,action,entity,data): c.execute('INSERT INTO audit VALUES(?,?,?,?,?,?)',(uid(),actor,action,entity,dumps(data),now()))
SCHEMA='''
CREATE TABLE IF NOT EXISTS customers(id TEXT PRIMARY KEY,phone TEXT UNIQUE NOT NULL,name TEXT NOT NULL,type TEXT NOT NULL CHECK(type IN ('household','wholesale','unknown')),verified INTEGER NOT NULL DEFAULT 0,credit_limit INTEGER NOT NULL CHECK(credit_limit>=0),language TEXT DEFAULT 'mixed');
CREATE TABLE IF NOT EXISTS products(sku TEXT PRIMARY KEY,name TEXT NOT NULL,category TEXT NOT NULL,brand TEXT,aliases TEXT NOT NULL,unit TEXT NOT NULL,factor INTEGER NOT NULL CHECK(factor>0),price INTEGER NOT NULL CHECK(price>=0),stock INTEGER NOT NULL CHECK(stock>=0),low_stock INTEGER NOT NULL,bulk_min INTEGER,bulk_price INTEGER,household_max INTEGER NOT NULL,revision INTEGER NOT NULL DEFAULT 1,active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS preferences(customer_id TEXT REFERENCES customers(id),category TEXT,sku TEXT REFERENCES products(sku),PRIMARY KEY(customer_id,category));
CREATE TABLE IF NOT EXISTS history(id TEXT PRIMARY KEY,customer_id TEXT REFERENCES customers(id),ref TEXT,sku TEXT REFERENCES products(sku),qty INTEGER,unit TEXT,date TEXT,UNIQUE(customer_id,ref,sku));
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,customer_id TEXT REFERENCES customers(id),status TEXT,version INTEGER NOT NULL,total INTEGER NOT NULL,payment TEXT,delivery TEXT,created_at TEXT,updated_at TEXT);
CREATE TABLE IF NOT EXISTS versions(order_id TEXT REFERENCES orders(id),version INTEGER,lines TEXT,total INTEGER,payment TEXT,delivery TEXT,created_at TEXT,PRIMARY KEY(order_id,version));
CREATE TABLE IF NOT EXISTS states(customer_id TEXT PRIMARY KEY REFERENCES customers(id),payload TEXT NOT NULL,updated_at TEXT);
CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY,customer_id TEXT REFERENCES customers(id),client_id TEXT,hash TEXT,direction TEXT,kind TEXT,text TEXT,media TEXT,mime TEXT,status TEXT,created_at TEXT,UNIQUE(customer_id,client_id));
CREATE TABLE IF NOT EXISTS traces(id TEXT PRIMARY KEY,message_id TEXT REFERENCES messages(id),customer_id TEXT,steps TEXT,extraction TEXT,flags TEXT,elapsed REAL,created_at TEXT);
CREATE TABLE IF NOT EXISTS decisions(id TEXT PRIMARY KEY,customer_id TEXT REFERENCES customers(id),order_id TEXT,expected_version INTEGER,code TEXT,status TEXT,payload TEXT,note TEXT,created_at TEXT,resolved_at TEXT);
CREATE TABLE IF NOT EXISTS stock_movements(id TEXT PRIMARY KEY,sku TEXT REFERENCES products(sku),order_id TEXT,version INTEGER,delta INTEGER,reason TEXT,created_at TEXT);
CREATE TABLE IF NOT EXISTS ledger(id TEXT PRIMARY KEY,customer_id TEXT REFERENCES customers(id),order_id TEXT,version INTEGER,amount INTEGER,kind TEXT,created_at TEXT);
CREATE TABLE IF NOT EXISTS sales(id TEXT PRIMARY KEY,order_id TEXT REFERENCES orders(id),version INTEGER,amount INTEGER,created_at TEXT,UNIQUE(order_id,version));
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY,role TEXT,customer_id TEXT,expires REAL);
CREATE TABLE IF NOT EXISTS imports(id TEXT PRIMARY KEY,kind TEXT,payload TEXT,status TEXT,created_at TEXT);
CREATE TABLE IF NOT EXISTS audit(id TEXT PRIMARY KEY,actor TEXT,action TEXT,entity TEXT,data TEXT,created_at TEXT);
CREATE TABLE IF NOT EXISTS wa_contacts(customer_id TEXT PRIMARY KEY REFERENCES customers(id),jid TEXT NOT NULL,sender TEXT NOT NULL,active INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS wa_consent(phone TEXT PRIMARY KEY,allowed INTEGER NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS wa_batches(id TEXT PRIMARY KEY,request_hash TEXT NOT NULL,sender TEXT NOT NULL,body TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS wa_jobs(
 id TEXT PRIMARY KEY,batch_id TEXT REFERENCES wa_batches(id),phone TEXT NOT NULL,jid TEXT,sender TEXT NOT NULL,
 body TEXT NOT NULL,status TEXT NOT NULL,reason TEXT,provider_id TEXT,attempts INTEGER NOT NULL DEFAULT 0,
 available REAL NOT NULL DEFAULT 0,updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_wa_jobs_queue ON wa_jobs(sender,status,available);
CREATE INDEX IF NOT EXISTS idx_wa_jobs_batch ON wa_jobs(batch_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_wa_jobs_provider ON wa_jobs(sender,provider_id) WHERE provider_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS wa_receipts(sender TEXT NOT NULL,provider_id TEXT NOT NULL,status TEXT NOT NULL,updated REAL NOT NULL,PRIMARY KEY(sender,provider_id));
CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id,status,updated_at);
CREATE INDEX IF NOT EXISTS idx_messages_customer ON messages(customer_id,created_at);
CREATE INDEX IF NOT EXISTS idx_ledger_customer ON ledger(customer_id,created_at);
CREATE INDEX IF NOT EXISTS idx_product_category ON products(category);
CREATE INDEX IF NOT EXISTS idx_decisions_status ON decisions(status,created_at);
CREATE INDEX IF NOT EXISTS idx_history ON history(customer_id,date);
'''
def init():
    c=connect(); c.execute('PRAGMA journal_mode=WAL'); c.executescript(SCHEMA); c.close()
def balance(c,cid): return c.execute('SELECT coalesce(sum(amount),0) FROM ledger WHERE customer_id=?',(cid,)).fetchone()[0]
def state(c,cid):
    r=one(c,'SELECT payload FROM states WHERE customer_id=?',(cid,)); return loads(r['payload'],{}) if r else {}
def set_state(c,cid,s): c.execute('INSERT INTO states VALUES(?,?,?) ON CONFLICT(customer_id) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at',(cid,dumps(s),now()))
def bot(c,cid,text):
    mid=uid(); c.execute('INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?,?)',(mid,cid,None,None,'bot','text',text,None,None,'done',now()))
    contact=one(c,'SELECT w.jid,w.sender,c.phone FROM wa_contacts w JOIN customers c ON c.id=w.customer_id WHERE w.customer_id=? AND w.active=1',(cid,))
    if contact:
        c.execute("INSERT INTO wa_jobs(id,phone,jid,sender,body,status,updated) VALUES(?,?,?,?,?,'queued',?)",
                  (mid,contact['phone'],contact['jid'],contact['sender'],text,time.time()))
    return mid
