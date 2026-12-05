from datetime import timedelta,date
from zoneinfo import ZoneInfo
from collections import Counter
from decimal import Decimal,ROUND_HALF_UP
from .db import *
from .catalog import *
from .ai import Extraction,Item,Change,Trace,language,clean_text,decimal_word,local_parse,greeting_language,clarification_language,NUMBER,UNIT
YES={'yes','y','ji','jee','haan','han','confirm','ok','okay','yes please','ji haan','ji confirm hai','ji wohi','ji wohi chahiye','ji haan','جی','ہاں','ٹھیک ہے','منظور'}
NO={'no','nahi','nahin','reject','نہیں'}
DUPLICATE_WINDOW_SECONDS=120
NON_BLOCKING_REVIEWS={'COMPLAINT','PRICE_DISPUTE','OUT_OF_SCOPE','SECURITY_VIOLATION'}
def yes(s):return clean_text(s) in YES
def no(s):return clean_text(s) in NO
def pk(n):return f'Rs {Decimal(n)/100:,.2f}'.removesuffix('.00')
def day(s):
    today=datetime.now(ZoneInfo('Asia/Karachi')).date()
    return (today+timedelta(days=1)).isoformat() if s=='tomorrow' else today.isoformat() if s=='today' else date.fromisoformat(s).isoformat()
def get_order(c,oid):
    o=one(c,'SELECT * FROM orders WHERE id=?',(oid,));
    if not o:raise ValueError('Order not found')
    v=one(c,'SELECT * FROM versions WHERE order_id=? AND version=?',(oid,o['version'])); o['lines']=loads(v['lines'],[]) if v else [];return o
def latest_order(c,cid):
    r=one(c,"SELECT id FROM orders WHERE customer_id=? AND status IN ('confirmed','packed','delivered') ORDER BY updated_at DESC LIMIT 1",(cid,));return get_order(c,r['id']) if r else None
def history(c,cid):
    # Last relevant orders, not drafts. Imported history is independent of live accounting.
    h=rows(c,'SELECT h.*,p.name,p.category FROM history h JOIN products p ON p.sku=h.sku WHERE customer_id=? ORDER BY date DESC',(cid,));
    for o in rows(c,"SELECT id,updated_at FROM orders WHERE customer_id=? AND status IN ('confirmed','packed','delivered') ORDER BY updated_at DESC LIMIT 20",(cid,)):
        for l in get_order(c,o['id'])['lines']:
            p=one(c,'SELECT category FROM products WHERE sku=?',(l['sku'],));h.append({'sku':l['sku'],'qty':l['qty'],'unit':l['unit'],'date':o['updated_at'],'ref':o['id'],'name':l['name'],'category':p['category']})
    return sorted(h,key=lambda x:x['date'],reverse=True)
def context(c,cid):
    s=state(c,cid);o=latest_order(c,cid);return {'pending':s.get('question'),'current_order':{'id':o['id'],'version':o['version'],'lines':o['lines']} if o else None,'recent_items':[{k:h[k] for k in ('sku','qty','unit','category')} for h in history(c,cid)[:8]]}
def candidates(c,cid,item,products):
    found=catalog_matches(item.item,products,item.brand)
    if len(found)<2:
        return [p for _,p in found]
    hist=history(c,cid);pref={r['category']:r['sku'] for r in rows(c,'SELECT * FROM preferences WHERE customer_id=?',(cid,))};rec={h['sku']:i for i,h in reversed(list(enumerate(hist)))}
    return [p for _,p in sorted(found,key=lambda x:(x[0],pref.get(x[1]['category'])==x[1]['sku'],-rec.get(x[1]['sku'],9999)),reverse=True)]

def is_pending_duplicate(c,cid,draft,text,extraction):
    question=draft.get('question')
    now=time.time()
    if not question or question['expires']<=now or now-draft.get('started_at',0)>DUPLICATE_WINDOW_SECONDS:
        return False
    if extraction.payment_intent and extraction.payment_intent!=draft.get('payment'):
        return False
    if draft.get('original_input')==norm(text):
        return True
    if draft.get('todo') or not draft.get('lines'):
        return False
    products=rows(c,'SELECT * FROM products WHERE active=1')
    basket=Counter()
    for item in extraction.items:
        if item.reference or item.quantity is None or item.unit is None:
            return False
        matches=candidates(c,cid,item,products)
        if len(matches)!=1:
            return False
        match=matches[0]
        try:
            basket[match['sku']]+=qtybase(item.quantity,item.unit,match)
        except (ValueError,AssertionError,ArithmeticError):
            return False
    return dict(basket)=={line['sku']:line['qty'] for line in draft['lines']}

def product(c,sku):
    p=one(c,'SELECT * FROM products WHERE sku=? AND active=1',(sku,));
    if not p:raise ValueError('Product is not in the current catalog')
    return p
def line_price(p,q):
    rate=p['bulk_price'] if p['bulk_min'] is not None and q>=p['bulk_min'] else p['price'];subtotal=int((Decimal(q)*rate/p['factor']).quantize(Decimal('1'),rounding=ROUND_HALF_UP));normal=int((Decimal(q)*p['price']/p['factor']).quantize(Decimal('1'),rounding=ROUND_HALF_UP));return {'sku':p['sku'],'name':p['name'],'qty':q,'display_qty':display(q,p),'unit':p['unit'],'factor':p['factor'],'rate':rate,'total':subtotal,'discount':normal-subtotal,'regular_rate':p['price']}
def ticket(c,cid,code,payload,order=None):
    did=uid(); c.execute('INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?,?,?)',(did,cid,order['id'] if order else None,order['version'] if order else None,code,'pending',dumps(payload),None,now(),None));return did
def say(c,cid,s,text,question=None):
    if question is not None:s['question']=question|{'id':uid(),'expires':time.time()+1800,'text':text}
    else:s.pop('question',None)
    set_state(c,cid,s);bot(c,cid,text);return text
def ask(c,cid,s,text,kind,**kw):return say(c,cid,s,text,{'kind':kind,**kw})
def tr(s,en,roman,ur):return {'roman':roman,'ur':ur}.get(s.get('language'),en)
def flag(trace,code):trace.flag(code)

def question_prompt(question):
    return re.sub(r'^(?:Please answer:\s*)+', '', question['text'])

def remind(c,cid,s,prefix):
    question=s['question']
    prompt=question_prompt(question)
    if prompt!=question['text']:
        # Repair reminders saved as questions by older versions.
        question['text']=prompt
        set_state(c,cid,s)
    reply=f'{prefix} {prompt}'
    bot(c,cid,reply)
    return reply

def catalog_unavailable(c,cid,draft,trace):
    flag(trace,'CATALOG_EMPTY')
    draft.pop('quote',None)
    reply=tr(draft,
        'The shop has not added its catalog yet, so I cannot check availability or place your order. Please resend the list when the owner has added the products.',
        'Shop ka catalog abhi tayyar nahi hai, is liye stock check ya order confirm nahi ho sakta. Owner products add karein to list dobara bhej dein.',
        'دکان کا کیٹلاگ ابھی دستیاب نہیں۔ مالک مصنوعات شامل کر دیں تو فہرست دوبارہ بھیج دیں۔')
    return say(c,cid,draft,reply)

def new_draft(extraction,text):
    return {'language':extraction.language,'todo':[item.model_dump(mode='json') for item in extraction.items],
            'lines':[],'payment':extraction.payment_intent,'original_input':norm(text),'started_at':time.time()}

def review(c,cid,s,code,text,trace,order=None,extra=None):
    flag(trace,code);did=ticket(c,cid,code,{'message':text,'draft':s,**(extra or {})},order)
    reply=tr(s,'I have sent this request to the shop owner for review. Nothing has been changed.','Yeh request owner ko review ke liye bhej di hai. Abhi koi tabdeeli nahi hui.','درخواست مالک کو بھیج دی گئی ہے۔ ابھی کوئی تبدیلی نہیں ہوئی۔')
    if code in NON_BLOCKING_REVIEWS:
        question=s.get('question')
        if question and question['expires']>time.time():
            reminder=tr(s,'To continue your order:','Order jari rakhne ke liye:','آرڈر جاری رکھنے کے لیے:')
            reply+=f'\n\n{reminder} {question_prompt(question)}'
        set_state(c,cid,s)
        bot(c,cid,reply)
        return reply
    s['waiting_decision']=did
    return say(c,cid,s,reply)
def resolve_draft(c,cid,s,trace):
    products=rows(c,'SELECT * FROM products WHERE active=1')
    if not products:
        return catalog_unavailable(c,cid,s,trace)
    cust=one(c,'SELECT * FROM customers WHERE id=?',(cid,));old=get_order(c,s['order_id']) if s.get('order_id') else None
    if old and old['version']!=s['expected_version']:return say(c,cid,{},'The order changed. Please send the edit again.')
    if old and old['status'] not in ('confirmed','packed'):return say(c,cid,{},'This order can no longer be edited here.')
    # Work items are kept separately from resolved lines, so a clarification never loses other items.
    while s.get('todo'):
        i=Item.model_validate(s['todo'][0]); cs=candidates(c,cid,i,products) if i.item!='*' else []
        if i.reference=='last_order':
            h=history(c,cid); possible=h if i.item=='*' else [v for v in h if v['sku'] in {p['sku'] for p in cs}]
            if not possible:
                flag(trace,'LOW_CONFIDENCE');return ask(c,cid,s,'I could not find that previous purchase. Which item and quantity do you want?', 'replace_item')
            hh=[x for x in possible if x['ref']==possible[0]['ref']] if i.item=='*' else possible[:1]
            proposed=[{'sku':x['sku'],'qty':x['qty']} for x in hh];desc=', '.join(f"{display(x['qty'],product(c,x['sku']))} {product(c,x['sku'])['unit']} {x['name']}" for x in hh)
            return ask(c,cid,s,tr(s,f'Last time: {desc}. Same again?',f'Pichli baar: {desc}. Wohi chahiye?',f'پچھلی بار: {desc}۔ یہی چاہیے؟'),'history',lines=proposed)
        if not cs:
            flag(trace,'AMBIGUOUS_PRODUCT')
            return ask(c,cid,s,f'I could not find "{i.item}" in the shop catalog. Please enter a catalog name or SKU with quantity, or reply remove to continue without it.','replace_item')
        if i.quantity is None:
            return ask(c,cid,s,f'What quantity of {i.item} do you need?','replace_quantity')
        p=cs[0]
        if len(cs)>1:
            options=[{'sku':x['sku'],'name':x['name'],'price':x['price'],'unit':x['unit']} for x in cs];flag(trace,'AMBIGUOUS_PRODUCT')
            return ask(c,cid,s,'Which product? '+ '; '.join(f"{j+1}. {x['name']} ({pk(x['price'])}/{x['unit']})" for j,x in enumerate(options))+' . Reply with its number or SKU.','product',options=options)
        if i.unit is None:
            flag(trace,'UNIT_CONFLICT');return ask(c,cid,s,f'{i.quantity} {i.item}: which unit ({p["unit"]}'+(' or piece' if p['unit']=='dozen' else '')+')?','unit',sku=p['sku'])
        try:q=qtybase(i.quantity,i.unit,p)
        except (ValueError,AssertionError,ArithmeticError):
            flag(trace,'UNIT_CONFLICT');return ask(c,cid,s,f'Please specify the correct quantity and unit for {p["name"]} (sold per {p["unit"]}).','replace_quantity')
        s.setdefault('lines',[]).append({'sku':p['sku'],'qty':q});s['todo'].pop(0)
    # Merge duplicates within basket, but ambiguous repeated lines should be clarified before this stage.
    merged=Counter()
    for x in s.get('lines',[]):merged[x['sku']]+=x['qty']
    s['lines']=[{'sku':sku,'qty':q} for sku,q in merged.items() if q>0]
    if not s['lines']:return say(c,cid,{},'No products remain. Ask the owner if you want to cancel an existing order.')
    if not old and s.get('duplicate_override')!=dict(merged):
        cutoff=(datetime.now(timezone.utc)-timedelta(seconds=DUPLICATE_WINDOW_SECONDS)).isoformat()
        for o in rows(c,"SELECT id FROM orders WHERE customer_id=? AND created_at>=? AND status!='cancelled'",(cid,cutoff)):
            other=get_order(c,o['id'])
            if {l['sku']:l['qty'] for l in other['lines']}==dict(merged):
                flag(trace,'DUPLICATE_ORDER')
                return ask(c,cid,s,f'This matches order {o["id"][:8]} placed within two minutes. Do you intend a second separate order?','duplicate',original=o['id'],basket=dict(merged))
    oldqty={l['sku']:l['qty'] for l in old['lines']} if old else {}
    for x in s['lines']:
        p=product(c,x['sku']);q=x['qty'];avail=p['stock']+oldqty.get(p['sku'],0)
        if cust['type']!='wholesale' and q>p['household_max'] and s.get('quantity_approved',{}).get(p['sku'])!=q:
            flag(trace,'QUANTITY_ANOMALY');return ask(c,cid,s,f'{display(q,p)} {p["unit"]} {p["name"]} is unusually large for a household. Please enter the exact intended quantity and unit (e.g. 5 {p["unit"]}).','anomaly',sku=p['sku'],qty=q)
        if q>avail:
            flag(trace,'OUT_OF_STOCK');alts=[a for a in products if a['category']==p['category'] and a['unit']==p['unit'] and a['sku']!=p['sku'] and a['stock']+oldqty.get(a['sku'],0)>=q and not any(l['sku']==a['sku'] for l in s['lines'])]
            if alts:
                a=sorted(alts,key=lambda a:line_price(a,q)['total'])[0];diff=line_price(a,q)['total']-line_price(p,q)['total'];delta=f'{pk(abs(diff))} '+('cheaper' if diff<0 else 'more expensive') if diff else 'same price'
                return ask(c,cid,s,f'{p["name"]} is unavailable in the requested quantity. {a["name"]} is available for {pk(line_price(a,q)["total"])} ({delta}). Accept this alternative?', 'substitute',sku=p['sku'],alternative=a['sku'],qty=q)
            if avail==0:
                return ask(c,cid,s,f'{p["name"]} is out of stock with no available substitute. Reply remove to leave it out of the order.','stock',sku=p['sku'])
            return ask(c,cid,s,f'Only {display(avail,p)} {p["unit"]} {p["name"]} available. Enter a smaller quantity and unit, or reply remove.','stock',sku=p['sku'])
    if not s.get('payment'):return ask(c,cid,s,tr(s,'How will you pay: cash or credit?','Payment cash ya udhaar?','ادائیگی نقد یا ادھار؟'),'payment')
    # Keep prior snapshot pricing for unaffected lines; reprice changed lines at current rates.
    previous={l['sku']:l for l in old['lines']} if old else {}
    quoted=[previous[x['sku']] if x['sku'] in previous and previous[x['sku']]['qty']==x['qty'] else line_price(product(c,x['sku']),x['qty']) for x in s['lines']]
    total=sum(l['total'] for l in quoted);out=balance(c,cid);charge=(total if s['payment']=='credit' else 0)-(old['total'] if old and old['payment']=='credit' else 0)
    approval={'total':total,'lines':s['lines'],'expected_version':s.get('expected_version'),'payment':s['payment']}
    if s['payment']=='credit' and (not cust['verified'] or out+charge>cust['credit_limit']) and s.get('credit_approval')!=approval:
        code='CREDIT_NEW_CUSTOMER' if not cust['verified'] else 'CREDIT_LIMIT';return review(c,cid,s,code,f'Credit request: {pk(total)}; projected balance {pk(out+charge)}; limit {pk(cust["credit_limit"])}',trace,old,{'approval':approval,'amount':total,'balance':out,'limit':cust['credit_limit']})
    s['quote']={'id':uid(),'lines':quoted,'total':total,'payment':s['payment'],'delivery':s.get('delivery'),'credit_projection':out+charge,'expires':time.time()+600,'version':s.get('expected_version',0)}
    trace.add('stock, price and credit validation',total_paisa=total,projected_credit=out+charge)
    desc='\n'.join(f"{l['display_qty']} {l['unit']} {l['name']} — {pk(l['total'])}" for l in quoted)
    return ask(c,cid,s,desc+'\n'+tr(s,f'Total: {pk(total)} ({s["payment"]}). Confirm?',f'Total: {pk(total)} ({s["payment"]}). Confirm kar dein?',f'کل: {pk(total)}۔ کیا آرڈر منظور ہے؟'),'confirm',quote_id=s['quote']['id'])
def commit(c,cid,s,trace):
    q=s.get('quote'); old=get_order(c,s['order_id']) if s.get('order_id') else None
    if not q or q['expires']<time.time():return resolve_draft(c,cid,s,trace)
    if old and (old['version']!=s.get('expected_version') or old['status'] not in ('confirmed','packed') or (old['status']=='packed' and not s.get('packed_approval'))):return say(c,cid,{},'Order status changed; please request owner review again.')
    prev={l['sku']:l for l in old['lines']} if old else {};new={l['sku']:l for l in q['lines']}
    for sku in set(prev)|set(new):
        p=one(c,'SELECT * FROM products WHERE sku=? AND active=1',(sku,))
        if not p:
            flag(trace,'CATALOG_CHANGED')
            return say(c,cid,{},'The catalog changed during checkout. Please resend your list for a fresh stock check.')
        delta=new.get(sku,{}).get('qty',0)-prev.get(sku,{}).get('qty',0)
        if delta>p['stock'] or (sku in new and (sku not in prev or delta!=0) and line_price(p,new[sku]['qty'])!=new[sku]):
            s.pop('quote',None);return resolve_draft(c,cid,s,trace)
    cust=one(c,'SELECT * FROM customers WHERE id=?',(cid,));charge=(q['total'] if q['payment']=='credit' else 0)-(old['total'] if old and old['payment']=='credit' else 0)
    approval={'total':q['total'],'lines':s['lines'],'expected_version':s.get('expected_version'),'payment':q['payment']}
    if q['payment']=='credit' and (not cust['verified'] or balance(c,cid)+charge>cust['credit_limit']) and s.get('credit_approval')!=approval:return resolve_draft(c,cid,s,trace)
    oid=old['id'] if old else uid();ver=old['version']+1 if old else 1;st=old['status'] if old else 'confirmed';stamp=now()
    if old:c.execute('UPDATE orders SET version=?,total=?,payment=?,delivery=?,updated_at=? WHERE id=?',(ver,q['total'],q['payment'],q['delivery'],stamp,oid))
    else:c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)',(oid,cid,st,ver,q['total'],q['payment'],q['delivery'],stamp,stamp))
    c.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?)',(oid,ver,dumps(q['lines']),q['total'],q['payment'],q['delivery'],stamp))
    for sku in set(prev)|set(new):
        delta=prev.get(sku,{}).get('qty',0)-new.get(sku,{}).get('qty',0)
        if delta:
            result=c.execute('UPDATE products SET stock=stock+?,revision=revision+1 WHERE sku=? AND stock+?>=0',(delta,sku,delta));assert result.rowcount==1,'Insufficient stock';c.execute('INSERT INTO stock_movements VALUES(?,?,?,?,?,?,?)',(uid(),sku,oid,ver,delta,'edit' if old else 'confirmation',stamp))
    if charge:c.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)',(uid(),cid,oid,ver,charge,'adjustment' if old else 'order',stamp))
    c.execute('INSERT INTO sales VALUES(?,?,?,?,?)',(uid(),oid,ver,q['total']-(old['total'] if old else 0),stamp));audit(c,cid,'commit_order',oid,{'version':ver,'total':q['total']})
    trace.add('atomic order commit',order_id=oid,version=ver,total_paisa=q['total']);lang=s.get('language');return say(c,cid,{'language':lang,'last_order':oid},tr(s,f'Order {oid[:8]} confirmed, invoice V{ver}. Total {pk(q["total"])}. Outstanding credit {pk(balance(c,cid))}.',f'Order {oid[:8]} confirm hai, invoice V{ver}. Total {pk(q["total"])}. Udhaar {pk(balance(c,cid))}.',f'آرڈر {oid[:8]} منظور۔ کل {pk(q["total"])}۔'))

def parse_single_catalog_line(c,text):
    products=rows(c,'SELECT * FROM products WHERE active=1')
    parsed=local_parse(text,products)
    if not parsed or parsed.intent!='create_order' or len(parsed.items)!=1:
        return None
    item=parsed.items[0]
    return item if item.quantity is not None and not item.reference else None

def handle_answer(c,cid,s,text,trace):
    if greeting_language(text) or clarification_language(text):
        return None
    question=s.get('question');kind=question['kind'];t=clean_text(text)
    if question['expires']<time.time():return say(c,cid,{},'That question expired. Please send the order again.')
    if kind=='confirm':
        if yes(t):return commit(c,cid,s,trace)
        if no(t):return say(c,cid,{},'Quote cancelled. No stock or credit was changed.')
        if t in ('cash','credit','udhaar'):s['payment']='cash' if t=='cash' else 'credit';return resolve_draft(c,cid,s,trace)
        return None
    if kind=='payment':
        if t not in ('cash','credit','udhaar','udhar','ادھار','نقد'):return None
        s['payment']='cash' if t in ('cash','نقد') else 'credit'
    elif kind=='history':
        if yes(t):s.setdefault('lines',[]).extend(question['lines']);s['todo'].pop(0)
        elif no(t):return ask(c,cid,s,'What product and quantity would you prefer?','replace_item')
        else:return None
    elif kind=='product':
        opts=question['options'];p=None
        if t.isdigit() and 1<=int(t)<=len(opts):p=opts[int(t)-1]
        elif yes(t):return None
        else:p=next((x for x in opts if t in (norm(x['sku']),norm(x['name']))),None)
        if p:
            s['todo'][0]['item']=p['sku'];s['todo'][0]['brand']=None
        else:
            corrected=parse_single_catalog_line(c,text)
            if not corrected:
                return None
            products=rows(c,'SELECT * FROM products WHERE active=1')
            matches=candidates(c,cid,corrected,products)
            if len(matches)!=1 or not any(x['sku']==matches[0]['sku'] for x in opts):
                return None
            s['todo'][0]=corrected.model_copy(update={'item':matches[0]['sku'],'brand':None}).model_dump(mode='json')
    elif kind=='unit':
        item=s['todo'][0]
        quantity,entered_unit=normalize_quantity(item['quantity'],t)
        if entered_unit not in UNITS:return None
        item.update(quantity=str(quantity),unit=entered_unit,item=question['sku'])
    elif kind in ('replace_quantity','anomaly','stock'):
        if kind=='stock' and t=='remove':s['lines']=[x for x in s['lines'] if x['sku']!=question['sku']]
        else:
            m=re.fullmatch(r'('+NUMBER+r')\s*('+UNIT+r')',t)
            if not m:return None
            n,u=normalize_quantity(decimal_word(m[1]),m[2])
            if kind=='replace_quantity':s['todo'][0]['quantity']=str(n);s['todo'][0]['unit']=u
            else:
                p=product(c,question['sku']);q=qtybase(n,u,p);next(x for x in s['lines'] if x['sku']==p['sku'])['qty']=q
                if kind=='anomaly':s.setdefault('quantity_approved',{})[p['sku']]=q
    elif kind=='substitute':
        if yes(t):next(x for x in s['lines'] if x['sku']==question['sku'])['sku']=question['alternative']
        elif no(t):return ask(c,cid,s,'Would you like to remove this unavailable item? Reply remove, or enter a smaller quantity and unit.','stock',sku=question['sku'])
        else:return None
    elif kind=='duplicate':
        if yes(t):
            s['duplicate_override']=question.get('basket') or {line['sku']:line['qty'] for line in s['lines']}
            audit(c,cid,'duplicate_override',question['original'],{})
        elif no(t):return say(c,cid,{},'Duplicate ignored. Your existing order is unchanged.')
        else:return None
    elif kind=='replace_item':
        if t=='remove' or t=='remove it':
            s['todo'].pop(0)
        else:
            corrected=parse_single_catalog_line(c,text)
            if not corrected:return None
            s['todo'][0]=corrected.model_dump(mode='json')
    else:return None
    s.pop('question',None);s.pop('quote',None);return resolve_draft(c,cid,s,trace)
def edit_draft(c,cid,s,changes,trace,order=None,packed_approval=False):
    if not order:
        active=rows(c,"SELECT id FROM orders WHERE customer_id=? AND status IN ('confirmed','packed') ORDER BY updated_at DESC",(cid,))
        if len(active)>1:return say(c,cid,{},'More than one order is active. Please contact the owner to identify the order before editing.')
    old=order or latest_order(c,cid)
    if not old:return say(c,cid,{},'No confirmed order was found to edit.')
    if old['status']=='delivered':return review(c,cid,s,'DELIVERED_EDIT','Delivered order change requested',trace,old)
    if old['status']=='packed' and not packed_approval:return review(c,cid,s,'PACKED_EDIT','Packed order modification requested: '+str([x.model_dump(mode='json') for x in changes]),trace,old,{'changes':[x.model_dump(mode='json') for x in changes]})
    p=rows(c,'SELECT * FROM products WHERE active=1');lines={l['sku']:l['qty'] for l in old['lines']};delivery=old['delivery']
    for change in changes:
        if change.operation=='delivery':delivery=day(change.delivery);continue
        cs=candidates(c,cid,Item(item=change.item or '?'),p);cs=[a for a in cs if a['sku'] in lines] if change.operation!='add' else cs
        if len(cs)!=1:return say(c,cid,{},'Which exact product in the order do you want to change? Please name the product and the requested change.')
        sku=cs[0]['sku'];
        if change.operation=='remove':lines.pop(sku,None)
        else:
            if change.quantity is None or not change.unit:return say(c,cid,{},'Please provide the exact new quantity and unit.')
            q=qtybase(change.quantity,change.unit,cs[0]);lines[sku]=q+(lines.get(sku,0) if change.operation=='add' else 0)
    s={'language':s.get('language'),'order_id':old['id'],'expected_version':old['version'],'lines':[{'sku':k,'qty':v} for k,v in lines.items()],'todo':[],'payment':old['payment'],'delivery':delivery,'packed_approval':packed_approval}
    return resolve_draft(c,cid,s,trace)
def process(c,cid,text,e,trace):
    s=state(c,cid);s['language']=language(text) if not s.get('language') else s['language']
    if e and e.intent=='greeting':
        greeting={'language':e.language}
        reply=tr(greeting,
                 'Hi! Send your shopping list with quantities, or upload a photo or voice note.',
                 'Wa alaikum assalam! Apni list quantity ke saath bhej dein, ya photo ya voice note send karein.',
                 'وعلیکم السلام! اپنی خریداری کی فہرست مقدار کے ساتھ بھیجیں، یا تصویر یا وائس نوٹ بھیجیں۔')
        question=s.get('question')
        if question and question['expires']>time.time():
            reply=tr(greeting,'Hi!', 'Wa alaikum assalam!', 'وعلیکم السلام!')+' '+question_prompt(question)
        bot(c,cid,reply)
        return reply
    if s.get('waiting_decision') and e and e.intent not in ('complaint','price_dispute','cancel_request'):
        return say(c,cid,s,'An owner decision is pending. Please wait for the owner or ask to cancel the request.')
    if e and e.intent in ('create_order','modify_order') and not one(c,'SELECT 1 FROM products WHERE active=1 LIMIT 1'):
        return catalog_unavailable(c,cid,new_draft(e,text) if e.intent=='create_order' else s,trace)
    if e and e.intent=='clarification_request':
        locale={'language':e.language}
        if s.get('question') and not one(c,'SELECT 1 FROM products WHERE active=1 LIMIT 1'):
            return catalog_unavailable(c,cid,s|locale,trace)
        if s.get('question') and s['question']['expires']>time.time():
            return remind(c,cid,s,tr(locale,'I understand. To continue your order:',
                                    'Ji, aap ki baat samajh aa rahi hai. Order jari rakhne ke liye:',
                                    'جی، آپ کی بات سمجھ آ رہی ہے۔ آرڈر جاری رکھنے کے لیے:'))
        reply=tr(locale,'Please send the items and quantities you want to order.',
                 'Apne order ki items aur quantities dobara bhej dein.',
                 'براہ کرم مطلوبہ اشیا اور ان کی مقدار بھیج دیں۔')
        if s.get('question'):
            s.pop('quote',None)
            return say(c,cid,s,reply)
        bot(c,cid,reply)
        return reply
    if s.get('question'):
        answer=handle_answer(c,cid,s,text,trace)
        if answer is not None:return answer
        # Explicit full edit or new order replaces pending quote only if not an ambiguous answer.
        if e is None or e.intent not in ('create_order','modify_order','complaint','price_dispute','cancel_request'):
            return remind(c,cid,s,'Please answer:')
    if e is None:return say(c,cid,s,'Please specify the product, quantity and unit.')
    if e.intent in ('complaint','price_dispute','general_question','unknown','credit_request'):
        code={'complaint':'COMPLAINT','price_dispute':'PRICE_DISPUTE','general_question':'OUT_OF_SCOPE','unknown':'SECURITY_VIOLATION' if e.unresolved_fields else 'OUT_OF_SCOPE','credit_request':'CREDIT_NEW_CUSTOMER'}[e.intent]
        return review(c,cid,s,code,text,trace)
    if e.intent=='cancel_request':
        if s.get('waiting_decision'):
            c.execute("UPDATE decisions SET status='withdrawn',resolved_at=? WHERE id=? AND status='pending'",(now(),s['waiting_decision']));return say(c,cid,{},'Pending request cancelled. No financial records changed.')
        if s.get('question'):return say(c,cid,{},'Draft cancelled.')
        return review(c,cid,s,'CANCELLATION',text,trace,latest_order(c,cid))
    if e.unresolved_fields:return say(c,cid,s,'Some details are unclear. Please restate the exact items, quantities and units.')
    if e.intent=='modify_order':return edit_draft(c,cid,s,e.changes,trace)
    if e.intent=='create_order':
        if not e.items:return say(c,cid,s,'Please provide a shopping list with quantities.')
        # Conflicting repeated mention: ask for the full corrected order rather than summing.
        seen={}
        for it in e.items:
            key=norm(it.item)
            if key in seen and (it.quantity,it.unit)!=(seen[key].quantity,seen[key].unit):
                flag(trace,'UNIT_CONFLICT');return say(c,cid,{},f'Conflicting quantities for {it.item}. Please send the correct list with one quantity and unit per item.')
            seen[key]=it
        if is_pending_duplicate(c,cid,s,text,e):
            trace.flag('DUPLICATE_ORDER')
            reply='Possible duplicate within two minutes. Your existing draft is unchanged.\n\n'+s['question']['text']
            bot(c,cid,reply)
            return reply
        return resolve_draft(c,cid,new_draft(e,text),trace)
    return say(c,cid,s,'Please provide your order details.')
def resolve_decision(c,did,action,note,trace):
    d=one(c,'SELECT * FROM decisions WHERE id=?',(did,));assert d and d['status']=='pending','Decision no longer pending';cid=d['customer_id'];p=loads(d['payload'],{});s=p.get('draft',{});old=get_order(c,d['order_id']) if d['order_id'] else None
    if old and old['version']!=d['expected_version']:raise ValueError('Decision is stale; order version changed')
    if action not in ('approve','reject','prepayment','clarify'):raise ValueError('Invalid decision action')
    if action in ('approve','prepayment') and (d['code'] in ('PACKED_EDIT','CREDIT_NEW_CUSTOMER','CREDIT_LIMIT') and (p.get('approval') or d['code']=='PACKED_EDIT')) and state(c,cid).get('waiting_decision')!=did:raise ValueError('Request no longer matches the current conversation')
    if action=='approve' and d['code']=='CANCELLATION':
        assert old and old['status'] in ('confirmed','packed'),'Order cannot be cancelled automatically'
        charge=old['total'] if old['payment']=='credit' else 0
        assert balance(c,cid)>=charge,'Credit was already collected; manual refund review required'
        ver=old['version']+1;stamp=now()
        for l in old['lines']:
            c.execute('UPDATE products SET stock=stock+?,revision=revision+1 WHERE sku=?',(l['qty'],l['sku']));c.execute('INSERT INTO stock_movements VALUES(?,?,?,?,?,?,?)',(uid(),l['sku'],old['id'],ver,l['qty'],'cancellation',stamp))
        if charge:c.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)',(uid(),cid,old['id'],ver,-charge,'cancellation',stamp))
        c.execute('UPDATE orders SET status=?,version=?,total=0,updated_at=? WHERE id=?',('cancelled',ver,stamp,old['id']))
        c.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?)',(old['id'],ver,'[]',0,old['payment'],old['delivery'],stamp));c.execute('INSERT INTO sales VALUES(?,?,?,?,?)',(uid(),old['id'],ver,-old['total'],stamp));result=say(c,cid,{},'Order cancelled by the owner; stock and unpaid credit adjusted.')
    elif action=='approve' and d['code']=='PACKED_EDIT':
        changes=[Change.model_validate(x) for x in p.get('changes',[])];assert old and old['status']=='packed','Order no longer packed';result=edit_draft(c,cid,s,changes,trace,old,True)
    elif action=='approve' and d['code'] in ('CREDIT_NEW_CUSTOMER','CREDIT_LIMIT') and p.get('approval'):
        s['credit_approval']=p['approval'];s.pop('waiting_decision',None);result=resolve_draft(c,cid,s,trace)
    elif action=='prepayment' and s.get('lines') and d['code'] not in NON_BLOCKING_REVIEWS:
        s['payment']='cash';s.pop('waiting_decision',None);result=resolve_draft(c,cid,s,trace)
    else:
        result='Owner declined this request.' if action=='reject' else 'Owner response: '+(note or 'Please provide the full item list and payment details.')
        if d['code'] in NON_BLOCKING_REVIEWS:bot(c,cid,result)
        else:say(c,cid,{},result)
    c.execute('UPDATE decisions SET status=?,note=?,resolved_at=? WHERE id=?',(action,note,now(),did));audit(c,'owner','decision_'+action,did,{'code':d['code'],'note':note});return result
