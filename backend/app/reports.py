import csv,io,html,os
from pathlib import Path
from .db import *
from .engine import pk,get_order
from .catalog import display
from playwright.sync_api import sync_playwright
from datetime import datetime
from zoneinfo import ZoneInfo

def safe_cell(x):
    s=str(x if x is not None else '')
    return "'"+s if s.startswith(('=','+','-','@','\t','\r')) and not (isinstance(x,(int,float))) else s

def report(c,kind):
    if kind=='stock':return [{'sku':p['sku'],'product':p['name'],'unit':p['unit'],'available':display(p['stock'],p),'price_pkr':str(Decimal(p['price'])/100),'low_stock':p['stock']<=p['low_stock']} for p in rows(c,'SELECT * FROM products ORDER BY sku')]
    if kind=='sales':return rows(c,'SELECT s.order_id,s.version,o.status,o.payment,s.amount AS signed_amount_paisa,s.created_at FROM sales s JOIN orders o ON o.id=s.order_id ORDER BY s.created_at')
    if kind=='credit':
        result=[];running={}
        for x in rows(c,'SELECT l.*,c.name,c.phone FROM ledger l JOIN customers c ON c.id=l.customer_id ORDER BY l.created_at,l.id'):
            cid=x['customer_id'];running[cid]=running.get(cid,0)+x['amount'];result.append(x|{'running_balance_paisa':running[cid]})
        return result
    raise ValueError('Unknown export')
def csv_data(data):
    f=io.StringIO();fields=list(data[0]) if data else ['no_records'];w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows({k:safe_cell(v) for k,v in x.items()} for x in data);return '\ufeff'+f.getvalue()
def snapshot(c,oid,version):
    o=get_order(c,oid);v=one(c,'SELECT * FROM versions WHERE order_id=? AND version=?',(oid,version));assert v,'Invoice version not found';v['lines']=loads(v['lines'],[]);cust=one(c,'SELECT name,phone FROM customers WHERE id=?',(o['customer_id'],));prev=one(c,'SELECT * FROM versions WHERE order_id=? AND version=?',(oid,version-1));return v|{'customer':cust,'status':o['status'],'previous':loads(prev['lines'],[]) if prev else [],'previous_total':prev['total'] if prev else None}
def confirmation(v):return '\n'.join([f'Order {v["order_id"][:8]} · Invoice V{v["version"]}',*[f"{l['display_qty']} {l['unit']} {l['name']} — {pk(l['total'])}" for l in v['lines']],f"Total: {pk(v['total'])}",f"Payment: {v['payment']}",f"Delivery: {v['delivery'] or 'Not scheduled'}"])
def invoice_html(v,lang):
    esc=lambda x:html.escape(str(x or ''))
    ur=lang=='ur';labels=['رسید','گاہک','تاریخ','سامان','مقدار','قیمت','رقم','کل رقم','ادائیگی','رعایت','تبدیلی','حالت'] if ur else ['Invoice','Customer','Date','Product','Quantity','Rate','Amount','Total','Payment','Discount','Revision','Status']
    prev={l['sku']:l for l in v['previous']};lines=[]
    for l in v['lines']:
        change=v['version']>1 and prev.get(l['sku'])!=l;lines.append(f'<tr class="{"change" if change else ""}"><td>{esc(l["name"])}</td><td>{esc(l["display_qty"])} {esc(l["unit"])}</td><td>{pk(l["rate"])}</td><td>{pk(l["total"])}</td></tr>')
    for l in v['previous']:
        if l['sku'] not in {a['sku'] for a in v['lines']}:lines.append(f'<tr class="removed"><td>{esc(l["name"])}</td><td>{esc(l["display_qty"])} {esc(l["unit"])}</td><td>—</td><td>{"حذف" if ur else "Removed"}</td></tr>')
    delta='' if v['previous_total'] is None else f'<p class="change">{labels[10]}: {pk(v["previous_total"])} → {pk(v["total"])}</p>'
    return f'''<!DOCTYPE html><html lang="{lang}" dir="{'rtl' if ur else 'ltr'}"><meta charset="utf-8"><style>body{{font-family:"Noto Nastaliq Urdu","Noto Naskh Arabic","Segoe UI",Arial,sans-serif;color:#101838;padding:32px;font-size:14px;line-height:1.7}}h1{{color:#008d81}}header{{border-bottom:4px solid #00a99c;padding-bottom:12px}}table{{border-collapse:collapse;width:100%;margin-top:20px}}td,th{{text-align:start;padding:10px;border-bottom:1px solid #ddd}}th{{background:#eef2fb}}.change{{background:#d8f5e8}}.removed{{background:#ffe5e9;text-decoration:line-through}}.total{{text-align:end;font-size:25px;color:#007d70}}footer{{border-top:1px solid #ccc;color:#526079;margin-top:35px}}</style><header><h1>{esc(os.getenv('SHOP_NAME','Khan General Store'))}</h1><h2>{labels[0]} · V{v['version']} · {esc(v['order_id'][:8])}</h2></header><p>{labels[1]}: {esc(v['customer']['name'])}<br>{labels[2]}: {esc(v['created_at'][:10])}<br>{labels[8]}: {esc(('ادھار' if v['payment']=='credit' else 'نقد') if ur else v['payment'])}</p><table><thead><tr>{''.join(f'<th>{x}</th>' for x in labels[3:7])}</tr></thead><tbody>{''.join(lines)}</tbody></table><p>{labels[9]}: {pk(sum(l['discount'] for l in v['lines']))}</p><h2 class="total">{labels[7]}: {pk(v['total'])}</h2>{delta}<footer>KiryanaOS · {esc(v['order_id'])} · V{v['version']}</footer></html>'''
def pdf(v,lang):
    folder=DATA/'invoices';folder.mkdir(parents=True,exist_ok=True);path=folder/f'{v["order_id"]}-{v["version"]}-{lang}.pdf'
    if path.exists():return path
    with sync_playwright() as pw:
        opts={'headless':True,'args':['--no-sandbox']};exe=os.getenv('CHROMIUM_PATH')
        if exe:opts['executable_path']=exe
        browser=pw.chromium.launch(**opts)
        try:
            page=browser.new_page();page.set_content(invoice_html(v,lang));page.evaluate('document.fonts.ready');data=page.pdf(format='A4',print_background=True,margin={'top':'10mm','bottom':'10mm','left':'10mm','right':'10mm'})
        finally:browser.close()
    tmp=folder/(path.name+'.'+uid()+'.tmp');tmp.write_bytes(data);os.replace(tmp,path);return path
