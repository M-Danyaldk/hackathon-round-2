import asyncio,os,time,hashlib,hmac,io,csv,re,threading
from contextlib import asynccontextmanager
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI,HTTPException,Depends,Request,UploadFile,File,Form,Header
from fastapi.responses import JSONResponse,FileResponse,Response,HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel,Field
from PIL import Image
from .db import *
from .catalog import *
from .engine import *
from .ai import extract,local_parse,transcribe,ocr,get_whisper,ProviderError,Extraction,Trace
from .reports import report,csv_data,snapshot,pdf,confirmation,invoice_html
LOCKS={};LOCK_GUARD=threading.Lock();POOL=ThreadPoolExecutor(max_workers=3);READ_POOL=ThreadPoolExecutor(max_workers=4);MEDIA_LOCK=threading.Semaphore(1)
def customer_lock(cid):
    with LOCK_GUARD:return LOCKS.setdefault(cid,threading.RLock())
@asynccontextmanager
async def lifespan(app):
    init()
    with tx(True) as c:
        pending=rows(c,"SELECT id,customer_id FROM messages WHERE status='processing'")
        for r in pending:c.execute("UPDATE messages SET status='failed' WHERE id=?",(r['id'],));bot(c,r['customer_id'],'Previous processing was interrupted. Please resend the message if needed; check your orders first.')
    if os.getenv('PRELOAD_STT','false').lower()=='true':
        def preload():
            try:get_whisper()
            except Exception:pass
        POOL.submit(preload)
    yield
app=FastAPI(title='KiryanaOS',version='1.0.0',lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=['http://localhost:5173','http://127.0.0.1:5173'],allow_methods=['*'],allow_headers=['*'])
@app.exception_handler(ValueError)
@app.exception_handler(AssertionError)
async def bad(request,exc):return JSONResponse(status_code=422,content={'detail':str(exc) or 'Invalid input'})
def auth(authorization:str|None=Header(None)):
    if not authorization or not authorization.startswith('Bearer '):raise HTTPException(401,'Sign in first')
    hashed=hashlib.sha256(authorization[7:].encode()).hexdigest()
    with tx() as c:s=one(c,'SELECT * FROM sessions WHERE token_hash=? AND expires>?',(hashed,time.time()))
    if not s:raise HTTPException(401,'Session expired')
    return s
def owner(s=Depends(auth)):
    if s['role']!='owner':raise HTTPException(403,'Owner access required')
    return s
def scope(s,cid):
    if s['role']!='owner' and s['customer_id']!=cid:raise HTTPException(403,'Access denied')
def session(c,role,cid=None):
    token=secrets.token_urlsafe(32);c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),role,cid,time.time()+86400));return {'token':token,'role':role,'customer_id':cid}
@app.get('/api/v1/health')
def health():
    try:
        with tx() as c:
            c.execute('SELECT id FROM customers LIMIT 1').fetchone()
    except sqlite3.Error:
        raise HTTPException(503,'The local database is unavailable') from None
    return {'database':'online','groq_configured':bool(os.getenv('GROQ_API_KEY')),'nvidia_configured':bool(os.getenv('NVIDIA_API_KEY')),'local_model':os.getenv('LOCAL_STT_MODEL','small'),'demo_mode':os.getenv('DEMO_MODE','true').lower()=='true','shop':os.getenv('SHOP_NAME','Khan General Store')}
@app.post('/api/v1/auth/owner/login')
def login(b:dict):
    pw=os.getenv('OWNER_PASSWORD','change-this-before-use');u=os.getenv('OWNER_USERNAME','owner')
    username_matches=hmac.compare_digest(str(b.get('username','')).encode(),u.encode())
    password_matches=hmac.compare_digest(str(b.get('password','')).encode(),pw.encode())
    if not username_matches or not password_matches:raise HTTPException(401,'Invalid credentials')
    with tx(True) as c:return session(c,'owner')
@app.post('/api/v1/auth/customer/session')
def customer_session(b:dict):
    if os.getenv('DEMO_MODE','true').lower()!='true':raise HTTPException(403,'Phone-only demo sign-in is disabled. Production identity verification is not implemented.')
    ph=phone(b.get('phone',''))
    with tx(True) as c:
        r=one(c,'SELECT * FROM customers WHERE phone=?',(ph,))
        if not r:
            cid=uid();c.execute('INSERT INTO customers VALUES(?,?,?,?,?,?,?)',(cid,ph,str(b.get('name') or 'New customer')[:100],'unknown',0,0,'mixed'))
        else:cid=r['id']
        return session(c,'customer',cid)
@app.post('/api/v1/auth/logout')
def logout(s=Depends(auth)):
    with tx(True) as c:c.execute('DELETE FROM sessions WHERE token_hash=?',(s['token_hash'],));return {'ok':True}
@app.get('/api/v1/customers')
def customers(s=Depends(owner)):
    with tx() as c:return [r|{'balance':balance(c,r['id'])} for r in rows(c,'SELECT * FROM customers ORDER BY name')]
@app.get('/api/v1/customers/{cid}')
def customer(cid,s=Depends(auth)):
    scope(s,cid)
    with tx() as c:
        r=one(c,'SELECT * FROM customers WHERE id=?',(cid,));assert r,'Customer not found';return r|{'balance':balance(c,cid),'history':history(c,cid),'ledger':rows(c,'SELECT * FROM ledger WHERE customer_id=? ORDER BY created_at',(cid,)),'preferences':rows(c,'SELECT * FROM preferences WHERE customer_id=?',(cid,))}
@app.patch('/api/v1/customers/{cid}')
def edit_customer(cid,b:dict,s=Depends(owner)):
    with tx(True) as c:
        old=one(c,'SELECT * FROM customers WHERE id=?',(cid,));assert old,'Customer not found';typ=b.get('type',old['type']);assert typ in ('household','wholesale','unknown'),'Invalid type';c.execute('UPDATE customers SET name=?,type=?,credit_limit=?,verified=? WHERE id=?',(str(b.get('name',old['name']))[:100],typ,money(b.get('credit_limit',Decimal(old['credit_limit'])/100)),int(bool(b.get('verified',old['verified']))),cid));audit(c,'owner','edit_customer',cid,{'before':old});return {'ok':True}
@app.post('/api/v1/customers/{cid}/payments')
def pay(cid,b:dict,s=Depends(owner)):
    amount=money(b['amount']);op=str(b.get('operation_id') or uid())
    with tx(True) as c:
        existing=one(c,'SELECT * FROM ledger WHERE id=?',(op,));
        if existing:
            if existing['customer_id']!=cid or existing['amount']!=-amount or existing['kind']!='payment':raise HTTPException(409,'Payment key conflict')
            return {'balance':balance(c,cid)}
        assert 0<amount<=balance(c,cid),'Payment must be positive and not exceed outstanding credit';c.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)',(op,cid,None,None,-amount,'payment',now()));audit(c,'owner','payment',cid,{'amount':amount});return {'balance':balance(c,cid)}
@app.get('/api/v1/catalog')
def catalog(s=Depends(owner)):
    with tx() as c:return [p|{'aliases':aliases(p),'display_stock':display(p['stock'],p),'display_low_stock':display(p['low_stock'],p),'display_bulk_min':display(p['bulk_min'],p) if p['bulk_min'] is not None else None} for p in rows(c,'SELECT * FROM products ORDER BY sku')]
@app.post('/api/v1/catalog')
def save_product(b:dict,s=Depends(owner)):
    with tx(True) as c:return upsert_product(c,b)
@app.patch('/api/v1/catalog/{sku}')
def patch_product(sku,b:dict,s=Depends(owner)):
    with tx(True) as c:
        product(c,sku)
        return upsert_product(c,b|{'sku':sku})
@app.post('/api/v1/inventory/{sku}/adjust')
def adjust(sku,b:dict,s=Depends(owner)):
    with tx(True) as c:
        p=product(c,sku);d=Decimal(str(b['delta']))*p['factor'];assert d==d.to_integral_value() and p['stock']+d>=0,'Invalid stock change';c.execute('UPDATE products SET stock=stock+?,revision=revision+1 WHERE sku=?',(int(d),sku));c.execute('INSERT INTO stock_movements VALUES(?,?,?,?,?,?,?)',(uid(),sku,None,None,int(d),str(b.get('reason','manual')),now()));return {'ok':True}
@app.post('/api/v1/imports/preview')
async def preview(kind:str=Form(...),file:UploadFile=File(...),mapping:str=Form('{}'),s=Depends(owner)):
    raw=await file.read(5*1024*1024+1);assert len(raw)<=5*1024*1024,'Import too large';ext=Path(file.filename or '').suffix.lower()
    if ext=='.json':data=json.loads(raw);data=data.get(kind,data.get('records',[])) if isinstance(data,dict) else data
    elif ext=='.csv':data=list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
    elif ext=='.xlsx':
        import openpyxl
        wb=openpyxl.load_workbook(io.BytesIO(raw),read_only=True,data_only=True);it=wb.active.values;cols=[str(x) for x in next(it)];data=[dict(zip(cols,row)) for row in it];wb.close()
    else:raise ValueError('Use CSV, XLSX or JSON')
    assert isinstance(data,list) and 0<len(data)<=10000 and all(isinstance(x,dict) for x in data),'Expected 1–10000 records';m=json.loads(mapping);data=[{m.get(k,k):v for k,v in r.items()} for r in data]
    iid=uid()
    with tx(True) as c:
        c.execute('SAVEPOINT validation')
        try:apply_rows(c,kind,data)
        finally:c.execute('ROLLBACK TO validation');c.execute('RELEASE validation')
        c.execute('INSERT INTO imports VALUES(?,?,?,?,?)',(iid,kind,dumps(data),'preview',now()))
    return {'id':iid,'count':len(data),'preview':data[:10]}
@app.post('/api/v1/imports/{iid}/apply')
def import_apply(iid,s=Depends(owner)):
    with tx(True) as c:
        r=one(c,'SELECT * FROM imports WHERE id=?',(iid,));assert r,'Import not found'
        if r['status']=='applied':return {'ok':True,'already_applied':True}
        apply_rows(c,r['kind'],loads(r['payload']));c.execute("UPDATE imports SET status='applied' WHERE id=?",(iid,));audit(c,'owner','import',iid,{'kind':r['kind']});return {'ok':True}
@app.get('/api/v1/chat/conversations/{cid}/messages')
def messages(cid,s=Depends(auth)):
    scope(s,cid)
    with tx() as c:return {'messages':[r|{'media':bool(r['media'])} for r in rows(c,'SELECT id,direction,kind,text,media,mime,status,created_at FROM messages WHERE customer_id=? ORDER BY created_at',(cid,))],'state':state(c,cid)}
def trace_save(c,mid,cid,t):
    c.execute('INSERT INTO traces VALUES(?,?,?,?,?,?,?,?)',(uid(),mid,cid,dumps(t.steps),dumps(t.extraction),dumps(t.flags),round((time.perf_counter()-t.start)*1000,2),now()))
def run_message(cid,mid,text,path,kind):
    with customer_lock(cid):
        t=Trace();t.add('intake and transport deduplication',api_calls=0,kind=kind)
        try:
            if kind in ('audio','image'):
                with MEDIA_LOCK:text=transcribe(path,t) if kind=='audio' else ocr(path,t)
            if not text or not text.strip():raise ProviderError('No readable text was found.')
            t.add('language and normalization',language=language(text));
            start=time.perf_counter()
            def read_products():
                with tx() as c:return rows(c,'SELECT * FROM products WHERE active=1')
            def read_context():
                with tx() as c:return context(c,cid),state(c,cid)
            pjob=READ_POOL.submit(read_products);cjob=READ_POOL.submit(read_context);products=pjob.result();ctx,st=cjob.result()
            t.add('selective context retrieval',start,candidate_catalog_count=len(products),recent_items=len(ctx['recent_items']),parallel_reads=True)
            # State answers should not trigger language inference; try deterministic answer first in transaction.
            if st.get('question'):
                with tx(True) as c:
                    current=state(c,cid)
                    try:ans=handle_answer(c,cid,current,text,t)
                    except (ValueError,AssertionError,ArithmeticError):ans=None
                    if ans is not None:
                        t.add('state answer / deterministic rules',api_calls=0);c.execute("UPDATE messages SET text=?,status='done' WHERE id=?",(text,mid));trace_save(c,mid,cid,t);return
            e=extract(text,products,ctx,t);t.extraction=e.model_dump(mode='json');t.add('structured extraction and validation',intent=e.intent)
            with tx(True) as c:
                process(c,cid,text,e,t);c.execute("UPDATE messages SET text=?,status='done' WHERE id=?",(text,mid));trace_save(c,mid,cid,t)
        except Exception as e:
            t.add('safe recovery',status='error',error=type(e).__name__);t.flag('LOW_CONFIDENCE')
            msg=str(e) if isinstance(e,ProviderError) else 'The request could not be safely completed. Please clarify your order or ask the owner.'
            with tx(True) as c:
                c.execute("UPDATE messages SET text=?,status='failed' WHERE id=?",(text,mid));bot(c,cid,msg);trace_save(c,mid,cid,t)
@app.post('/api/v1/chat/conversations/{cid}/messages')
async def send(cid,client_id:str=Form(...),text:str=Form(''),question_id:str=Form(''),file:UploadFile|None=File(None),kind:str=Form('text'),s=Depends(auth)):
    scope(s,cid)
    return await ingest_message(cid,client_id,text,question_id,file,kind)

async def ingest_message(cid,client_id,text,question_id,file,kind,whatsapp=None):
    assert kind in ('text','audio','image'),'Invalid input kind';assert len(text)<=8000 and len(client_id)<=100,'Message too large';assert (kind=='text' and text.strip() and file is None) or (kind!='text' and file is not None),'Provide text or the correct media type'
    raw=b'';path=None;mime=None;mid=uid()
    if file:
        limit=(10 if kind=='image' else 20)*1024*1024;raw=await file.read(limit+1);assert 0<len(raw)<=limit,'File too large or empty';ext=Path(file.filename or '').suffix.lower();
        if kind=='image':
            assert ext in ('.png','.jpg','.jpeg','.webp'),'Unsupported image';
            try:
                im=Image.open(io.BytesIO(raw));assert im.width*im.height<=20000000,'Image resolution too high';im.verify()
            except (OSError,Image.DecompressionBombError):raise ValueError('Invalid image data')
            mime={'png':'image/png','jpg':'image/jpeg','jpeg':'image/jpeg','webp':'image/webp'}[ext[1:]]
        else:
            assert ext in ('.ogg','.opus','.wav','.mp3','.m4a','.webm','.mp4'),'Unsupported audio';mime={'.ogg':'audio/ogg','.opus':'audio/ogg','.wav':'audio/wav','.mp3':'audio/mpeg','.m4a':'audio/mp4','.mp4':'audio/mp4','.webm':'audio/webm'}[ext]
        if kind=='audio':
            try:
                import av
            except ImportError:av=None
            if av:
                try:
                    with av.open(io.BytesIO(raw)) as audio:
                        assert audio.streams.audio,'No audio stream found'
                        assert audio.duration is None or audio.duration/1000000<=120,'Maximum voice note length is 120 seconds'
                except (ValueError,AssertionError):raise
                except Exception:raise ValueError('Invalid audio data')
        path=DATA/'media'/(mid+ext);path.parent.mkdir(parents=True,exist_ok=True)
    sha=hashlib.sha256(kind.encode()+b'\0'+text.encode()+b'\0'+question_id.encode()+b'\0'+raw).hexdigest()
    with tx(True) as c:
        assert one(c,'SELECT id FROM customers WHERE id=?',(cid,)),'Customer not found';existing=one(c,'SELECT id,hash,status FROM messages WHERE customer_id=? AND client_id=?',(cid,client_id))
        if existing:
            if existing['hash']!=sha:raise HTTPException(409,'Message key reused with different input')
            return {'id':existing['id'],'status':existing['status'],'duplicate_transport':True}
        if question_id and state(c,cid).get('question',{}).get('id')!=question_id:raise HTTPException(409,'That question is no longer current. Refresh the conversation.')
        if one(c,"SELECT id FROM messages WHERE customer_id=? AND status='processing'",(cid,)):raise HTTPException(409,'Previous message is still processing. Try again shortly.')
        if path:path.write_bytes(raw)
        if whatsapp:
            c.execute('INSERT INTO wa_contacts VALUES(?,?,?,1) ON CONFLICT(customer_id) DO UPDATE SET jid=excluded.jid,sender=excluded.sender,active=1',(cid,*whatsapp))
        else:
            c.execute('UPDATE wa_contacts SET active=0 WHERE customer_id=?',(cid,))
        c.execute('INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?,?)',(mid,cid,client_id,sha,'customer',kind,text,str(path) if path else None,mime,'processing',now()))
    await asyncio.get_running_loop().run_in_executor(POOL,run_message,cid,mid,text,path,kind)
    with tx() as c:return {'id':mid,'status':one(c,'SELECT status FROM messages WHERE id=?',(mid,))['status']}
@app.get('/api/v1/chat/messages/{mid}/status')
def message_status(mid,s=Depends(auth)):
    with tx() as c:
        r=one(c,'SELECT id,customer_id,status,text,kind FROM messages WHERE id=?',(mid,));assert r,'Message not found';scope(s,r['customer_id']);return r
@app.get('/api/v1/media/{mid}')
def media(mid,s=Depends(auth)):
    with tx() as c:
        r=one(c,'SELECT * FROM messages WHERE id=?',(mid,));assert r and r['media'],'Media not found';scope(s,r['customer_id']);return FileResponse(r['media'],media_type=r['mime'])
@app.post('/api/v1/chat/conversations/{cid}/owner-message')
def owner_message(cid,b:dict,s=Depends(owner)):
    text=b.get('text')
    if not isinstance(text,str) or not 1<=len(text.strip())<=2000:
        raise HTTPException(422,'Enter a reply of up to 2000 characters')
    with customer_lock(cid),tx(True) as c:
        if not one(c,'SELECT id FROM customers WHERE id=?',(cid,)):
            raise HTTPException(404,'Customer conversation not found')
        bot(c,cid,text.strip())
        audit(c,'owner','manual_reply',cid,{})
        return {'ok':True}
@app.get('/api/v1/orders')
def orders(s=Depends(auth)):
    with tx() as c:
        rr=rows(c,'SELECT id FROM orders ORDER BY updated_at DESC') if s['role']=='owner' else rows(c,'SELECT id FROM orders WHERE customer_id=? ORDER BY updated_at DESC',(s['customer_id'],));return [get_order(c,r['id']) for r in rr]
@app.get('/api/v1/orders/{oid}')
def order(oid,s=Depends(auth)):
    with tx() as c:o=get_order(c,oid);scope(s,o['customer_id']);return o
@app.get('/api/v1/orders/{oid}/versions')
def versions(oid,s=Depends(auth)):
    with tx() as c:
        o=get_order(c,oid);scope(s,o['customer_id']);return [v|{'lines':loads(v['lines'])} for v in rows(c,'SELECT * FROM versions WHERE order_id=? ORDER BY version DESC',(oid,))]
@app.get('/api/v1/orders/{oid}/movements')
def movements(oid,s=Depends(owner)):
    with tx() as c:return rows(c,'SELECT * FROM stock_movements WHERE order_id=? ORDER BY created_at',(oid,))
@app.post('/api/v1/orders/{oid}/{action}')
def order_action(oid,action,b:dict,s=Depends(owner)):
    with tx(True) as c:
        o=get_order(c,oid);assert b.get('version')==o['version'],'Stale order version';nextst={'pack':('confirmed','packed'),'deliver':('packed','delivered')}.get(action);assert nextst and o['status']==nextst[0],'Invalid order status transition';c.execute('UPDATE orders SET status=?,updated_at=? WHERE id=?',(nextst[1],now(),oid));bot(c,o['customer_id'],f'Order {oid[:8]} is now {nextst[1]}.');audit(c,'owner',action,oid,{});return {'ok':True}
@app.get('/api/v1/decisions')
def decisions(s=Depends(owner)):
    with tx() as c:return [d|{'payload':loads(d['payload'])} for d in rows(c,"SELECT * FROM decisions ORDER BY CASE WHEN status='pending' THEN 0 ELSE 1 END,created_at DESC")]
@app.post('/api/v1/decisions/{did}/resolve')
def decide(did,b:dict,s=Depends(owner)):
    with tx() as c:d=one(c,'SELECT customer_id FROM decisions WHERE id=?',(did,));assert d,'Decision not found'
    with customer_lock(d['customer_id']),tx(True) as c:
        t=Trace();result=resolve_decision(c,did,b['action'],str(b.get('note',''))[:2000],t);return {'message':result}
@app.post('/api/v1/extractions/{mid}/correct')
def correct(mid,b:dict,s=Depends(owner)):
    e=Extraction.model_validate(b['extraction']);
    with tx() as c:m=one(c,'SELECT * FROM messages WHERE id=?',(mid,));assert m and m['direction']=='customer','Message not found'
    with customer_lock(m['customer_id']),tx(True) as c:
        cid=m['customer_id'];t=Trace();t.extraction=e.model_dump(mode='json');t.add('owner correction',actor='owner');
        if b.get('preference_sku'):
            p=product(c,b['preference_sku']);c.execute('INSERT INTO preferences VALUES(?,?,?) ON CONFLICT(customer_id,category) DO UPDATE SET sku=excluded.sku',(cid,p['category'],p['sku']))
        audit(c,'owner','correction',mid,{'extraction':t.extraction,'preference_sku':b.get('preference_sku')});set_state(c,cid,{});process(c,cid,m['text'],e,t);trace_save(c,mid,cid,t);return {'ok':True}
@app.get('/api/v1/traces')
def traces(s=Depends(owner)):
    with tx() as c:return [r|{'steps':loads(r['steps']),'extraction':loads(r['extraction']),'flags':loads(r['flags'])} for r in rows(c,'SELECT * FROM traces ORDER BY created_at DESC LIMIT 200')]
@app.get('/api/v1/dashboard/summary')
def dashboard(s=Depends(owner)):
    today=datetime.now(ZoneInfo('Asia/Karachi')).date();daily={str(today-timedelta(days=i)):0 for i in reversed(range(7))}
    with tx() as c:
        for r in rows(c,'SELECT amount,created_at FROM sales'):
            datekey=str(datetime.fromisoformat(r['created_at']).astimezone(ZoneInfo('Asia/Karachi')).date());
            if datekey in daily:daily[datekey]+=r['amount']
        return {'sales_today':daily[str(today)],'daily':daily,'outstanding':c.execute('SELECT coalesce(sum(amount),0) FROM ledger').fetchone()[0],'active_orders':c.execute("SELECT count(*) FROM orders WHERE status IN ('confirmed','packed')").fetchone()[0],'decisions':c.execute("SELECT count(*) FROM decisions WHERE status='pending'").fetchone()[0],'low_stock':rows(c,'SELECT * FROM products WHERE stock<=low_stock ORDER BY stock'),'pending':rows(c,'SELECT customer_id,payload FROM states')}
@app.get('/api/v1/invoices/{oid}/{version}')
def invoice(oid,version:int,lang:str='en',preview:bool=False,s=Depends(auth)):
    assert lang in ('en','ur'),'Invalid language'
    with tx() as c:
        o=get_order(c,oid);scope(s,o['customer_id']);v=snapshot(c,oid,version)
    if preview:return HTMLResponse(invoice_html(v,lang))
    try:return FileResponse(pdf(v,lang),media_type='application/pdf',filename=f'Invoice-{oid[:8]}-V{version}-{lang}.pdf')
    except Exception:raise HTTPException(503,'Invoice renderer unavailable. Install Chromium using the setup instructions and retry.')
@app.get('/api/v1/invoices/{oid}/{version}/data')
def invoice_data(oid,version:int,s=Depends(auth)):
    with tx() as c:
        o=get_order(c,oid);scope(s,o['customer_id']);v=snapshot(c,oid,version);return v|{'confirmation':confirmation(v)}
@app.get('/api/v1/exports/{kind}')
def exports(kind,preview:bool=False,s=Depends(owner)):
    with tx() as c:data=report(c,kind)
    if preview:return data
    return Response(csv_data(data),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename={kind}.csv'})
from .whatsapp import create_router
app.include_router(create_router(owner,ingest_message))

# Serve a production Vite build when available; dev server proxies /api.
DIST=ROOT/'frontend'/'dist'
if DIST.exists():
    if (DIST/'assets').exists():app.mount('/assets',StaticFiles(directory=DIST/'assets'),name='assets')
    @app.get('/{path:path}')
    def frontend(path):
        if path.startswith('api/'):raise HTTPException(404,'API route not found')
        return FileResponse(DIST/'index.html')
