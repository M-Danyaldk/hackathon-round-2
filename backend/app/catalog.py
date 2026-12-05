import csv,io,re,json,unicodedata
from decimal import Decimal
from rapidfuzz.fuzz import ratio
from .db import *
UNITS={'kg':('g',1000),'g':('g',1),'dozen':('piece',12),'piece':('piece',1),'pack':('pack',1),'l':('ml',1000),'ml':('ml',1)}
UNIT_ALIASES={'kilo':'kg','kilos':'kg','kilogram':'kg','kilograms':'kg','کلو':'kg','گرام':'g','gram':'g','grams':'g','darjan':'dozen','درجن':'dozen','dozens':'dozen','pcs':'piece','pieces':'piece','egg':'piece','packs':'pack','packet':'pack','packets':'pack','liter':'l','litre':'l','liters':'l','litres':'l','لیٹر':'l','پیک':'pack'}
PAAO_UNITS={'paao','pao','paau','پاؤ'}
def norm(s):
    s=unicodedata.normalize('NFKC',str(s or '')).casefold().replace('’',"'").replace('ي','ی').replace('ك','ک'); return re.sub(r'\s+',' ',s).strip()
def unit(s):
    s=norm(s); return UNIT_ALIASES.get(s,s)
def normalize_quantity(quantity, entered_unit):
    quantity=Decimal(str(quantity))
    if norm(entered_unit) in PAAO_UNITS:
        return quantity*250,'g'
    return quantity,unit(entered_unit) if entered_unit else None
def qtybase(q,u,p):
    d,u=normalize_quantity(q,u or p['unit']); assert d.is_finite() and d>0,'Quantity must be positive'
    if u not in UNITS or UNITS[u][0]!=UNITS[p['unit']][0]: raise ValueError('Unit is incompatible with product')
    n=d*UNITS[u][1]; assert n==n.to_integral_value(),'Fractional base unit is not allowed'; return int(n)
def display(q,p): return str((Decimal(q)/p['factor']).normalize()) if q==0 else format(Decimal(q)/p['factor'],'f').rstrip('0').rstrip('.') if Decimal(q)/p['factor']%1 else str(q//p['factor'])
def pick(r,*names,default=None):
    for n in names:
        if n in r and r[n] not in ('',None): return r[n]
    return default
def aliases(p): return loads(p['aliases'],[])

def catalog_matches(name,products,brand=None,min_score=78):
    label=norm(name)
    brand=norm(brand)
    if not label:
        return []
    eligible=[p for p in products if not brand or brand in norm(p['name']) or brand==norm(p['brand'])]
    exact_skus=[(100,p) for p in eligible if label==norm(p['sku'])]
    if exact_skus:
        return exact_skus
    # Accept labels shown in the app, such as "Sella Rice (RICE-02)".
    sku_label=re.fullmatch(r'(.*?)\s*\(([^()]+)\)',label)
    if sku_label:
        product_name,sku=sku_label.groups()
        labelled=[p for p in eligible if norm(p['sku'])==norm(sku)]
        if labelled:
            return catalog_matches(product_name or sku,labelled,brand,100)
    words=set(re.findall(r'\w+',label))
    found=[]
    for p in eligible:
        terms=aliases(p)
        if label in terms:
            score=100
        elif len(words)>1 and words<=set(re.findall(r'\w+',' '.join(terms))):
            # A composite alias can identify a variety and category together.
            score=100
        else:
            score=max((ratio(label,alias) for alias in terms),default=0)
        if score>=min_score:
            found.append((score,p))
    if not found:
        return []
    best=max(score for score,_ in found)
    return [(score,p) for score,p in found if score>=best-5]

def product_record(r,old=None):
    previous=old or {}
    sku=str(pick(r,'sku','SKU',default='')).strip()
    name=str(pick(r,'name','item_name','Item Name',default=previous.get('name',''))).strip()
    u=unit(pick(r,'unit','Unit',default=previous.get('unit','')))
    assert sku and name and u in UNITS,'SKU, name, and supported unit required'
    if old and old['unit']!=u:
        raise ValueError('Cannot change existing SKU unit; create a new SKU')
    factor=UNITS[u][1]
    cat=str(pick(r,'category',default=previous.get('category',name))).lower()
    aa=pick(r,'aliases','Aliases',default=aliases(old) if old else [])
    aa=re.split(r'[,;|]',aa) if isinstance(aa,str) else aa
    aa=list(dict.fromkeys([norm(v) for v in [name,sku,*aa] if norm(v)]))
    price=money(pick(r,'price','Price',default=Decimal(previous.get('price',0))/100))
    p={'sku':sku,'name':name,'category':cat,'brand':r.get('brand',previous.get('brand')),'aliases':dumps(aa),'unit':u,'factor':factor,'price':price,'bulk_min':None,'bulk_price':None}
    for key,default in [('stock',0),('low_stock',2),('household_max',50 if UNITS[u][0]=='g' else 30)]:
        current=Decimal(old[key])/factor if old else default
        val=Decimal(str(pick(r,key,'low_stock_threshold' if key=='low_stock' else key,default=current)))*factor
        assert val>=0 and val==val.to_integral_value(),f'Invalid {key}'
        p[key]=int(val)
    min_keys=('bulk_min_qty','bulk_min')
    price_keys=('bulk_unit_price','bulk_price')
    b=pick(r,*min_keys)
    bp=pick(r,*price_keys)
    clear_bulk=any(k in r and r[k] is None for k in min_keys) and any(k in r and r[k] is None for k in price_keys)
    if old and old['bulk_min'] is not None and not clear_bulk:
        b=Decimal(old['bulk_min'])/factor if b is None else b
        bp=Decimal(old['bulk_price'])/100 if bp is None else bp
    if b is not None or bp is not None:
        assert b is not None and bp is not None,'Both bulk fields required'; p['bulk_min']=qtybase(b,u,p); p['bulk_price']=money(bp); assert p['bulk_price']<=p['price'],'Bulk rate cannot exceed normal rate'
    return p
def upsert_product(c,r):
    sku=str(pick(r,'sku','SKU',default='')).strip()
    old=one(c,'SELECT * FROM products WHERE sku=?',(sku,))
    p=product_record(r,old)
    keys=list(p); c.execute(f"INSERT INTO products({','.join(keys)}) VALUES({','.join('?' for _ in keys)}) ON CONFLICT(sku) DO UPDATE SET "+','.join(k+'=excluded.'+k for k in keys if k!='sku')+',revision=revision+1',list(p.values()))
    delta=p['stock']-(old['stock'] if old else 0)
    if delta:c.execute('INSERT INTO stock_movements VALUES(?,?,?,?,?,?,?)',(uid(),p['sku'],None,None,delta,'catalog import/adjustment',now()))
    audit(c,'owner','catalog_upsert',p['sku'],{'before':old,'after':p}); return p
def apply_rows(c,kind,records):
    for i,r in enumerate(records,1):
        try:
            if kind=='catalog':
                upsert_product(c,{key:value for key,value in r.items() if value not in ('',None)})
            elif kind=='stock':
                p=one(c,'SELECT * FROM products WHERE sku=?',(r['sku'],)); assert p,'Unknown SKU'; val=Decimal(str(r['stock']))*p['factor']; assert val>=0 and val==val.to_integral_value(),'Invalid stock'; delta=int(val)-p['stock']; c.execute('UPDATE products SET stock=?,revision=revision+1 WHERE sku=?',(int(val),p['sku'])); c.execute('INSERT INTO stock_movements VALUES(?,?,?,?,?,?,?)',(uid(),p['sku'],None,None,delta,'stock import',now()))
            elif kind=='customers':
                ph=phone(r['phone']); old=one(c,'SELECT * FROM customers WHERE phone=?',(ph,)); cid=old['id'] if old else uid(); typ=r.get('customer_type',r.get('type','household')); assert typ in ['household','wholesale','unknown'],'Invalid customer type'; lim=money(r.get('credit_limit',0)); verified=int(str(r.get('verified','true')).lower() in ('1','true','yes')); c.execute('INSERT INTO customers VALUES(?,?,?,?,?,?,?) ON CONFLICT(phone) DO UPDATE SET name=excluded.name,type=excluded.type,verified=excluded.verified,credit_limit=excluded.credit_limit,language=excluded.language',(cid,ph,str(r.get('name') or ph),typ,verified,lim,r.get('preferred_language','mixed')))
                if not old and money(r.get('current_balance',0)): c.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)',(uid(),cid,None,None,money(r['current_balance']),'opening',now()))
            elif kind=='history':
                cust=one(c,'SELECT * FROM customers WHERE phone=?',(phone(r['customer_phone']),)); p=one(c,'SELECT * FROM products WHERE sku=?',(r['sku'],)); assert cust and p,'Unknown customer or SKU'; q=qtybase(r['quantity'],r.get('unit',p['unit']),p); c.execute('INSERT INTO history VALUES(?,?,?,?,?,?,?) ON CONFLICT(customer_id,ref,sku) DO UPDATE SET qty=excluded.qty,date=excluded.date',(uid(),cust['id'],r['order_ref'],p['sku'],q,p['unit'],r.get('order_date',now())))
            else: raise ValueError('Unknown dataset type')
        except (ValueError,AssertionError,KeyError,ArithmeticError,TypeError) as e: raise ValueError(f'Row {i}: {e}') from e
