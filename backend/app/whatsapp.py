import csv
import hashlib
import hmac
import io
import os
import re
import time
from typing import Literal
from zipfile import BadZipFile, ZipFile

import httpx
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import BaseModel, Field

from . import db

MAX_RECIPIENTS = 250
MAX_UPLOAD = 2 * 1024 * 1024
JOB_TIMEOUT = 120
JID = re.compile(r'[0-9]+@(s\.whatsapp\.net|lid)')
TERMINAL = {'skipped', 'failed', 'unknown', 'sent', 'delivered', 'read'}
DELIVERY_RANK = {'sent': 0, 'failed': 1, 'delivered': 2, 'read': 3}


def bridge_token():
    path = db.DATA / 'whatsapp' / 'bridge-token'
    try:
        return path.read_text(encoding='ascii').strip()
    except (OSError, UnicodeError):
        return ''


def bridge_only(authorization: str = Header(default='')):
    token = bridge_token()
    if not token or not hmac.compare_digest(authorization.encode(), ('Bearer ' + token).encode()):
        raise HTTPException(401, 'WhatsApp bridge authorization required')


def bridge_request(method, path):
    token = bridge_token()
    if not token:
        raise HTTPException(503, 'Start the local WhatsApp Node.js service first')
    port = int(os.getenv('WHATSAPP_BRIDGE_PORT', '3010'))
    try:
        response = httpx.request(method, f'http://127.0.0.1:{port}/{path}',
                                 headers={'Authorization': f'Bearer {token}'}, timeout=8, trust_env=False)
        if response.status_code == 409:
            raise HTTPException(409, 'Another WhatsApp connection action is in progress')
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, 'The local WhatsApp service is unavailable') from None


def recipient_phone(raw):
    raw = str(raw or '').strip()
    if not re.fullmatch(r'\+?[0-9][0-9 ()-]{6,24}', raw):
        raise ValueError('Invalid Pakistani mobile number')
    return db.phone(raw)


def file_numbers(filename, raw):
    extension = filename.lower().rsplit('.', 1)[-1]
    if extension == 'csv':
        table = csv.reader(io.StringIO(raw.decode('utf-8-sig')))
        yield from number_column(table)
        return
    if extension != 'xlsx':
        raise ValueError('Upload a CSV or XLSX file')
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > 16 * 1024 * 1024:
                raise ValueError('The spreadsheet is too large')
        workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        try:
            yield from number_column(workbook.active.values)
        finally:
            workbook.close()
    except (BadZipFile, InvalidFileException):
        raise ValueError('Invalid XLSX file') from None


def number_column(table):
    first = next(table, ())
    headers = {'phone', 'phone_number', 'number', 'mobile', 'mobile_number', 'whatsapp', 'whatsapp_number'}
    for index, value in enumerate(first):
        label = re.sub(r'\s+', '_', str(value or '').strip().lower())
        if label in headers:
            for row in table:
                if len(row) > index:
                    yield row[index]
            return
    if len(first) > 1:
        raise ValueError('Use a phone column in a multi-column file')
    if first:
        yield first[0]
    for row in table:
        if row:
            yield row[0]


async def read_recipients(numbers, file):
    if len(numbers) > 30_000:
        raise ValueError('The pasted list is too large')
    inputs = re.split(r'[,;\n\r]+', numbers)
    if file:
        raw = await file.read(MAX_UPLOAD + 1)
        if len(raw) > MAX_UPLOAD:
            raise ValueError('Upload up to 2 MB')
        inputs.extend(file_numbers(file.filename or '', raw))
    recipients = {}
    duplicates = 0
    for raw in inputs:
        raw = str(raw or '').strip()
        if not raw:
            continue
        try:
            phone = recipient_phone(raw)
        except ValueError:
            phone = raw[:80]
            valid = False
        else:
            valid = True
        if (phone, valid) in recipients:
            duplicates += 1
        recipients[phone, valid] = {'phone': phone, 'valid': valid}
        if len(recipients) > MAX_RECIPIENTS:
            raise ValueError(f'Use at most {MAX_RECIPIENTS} recipients per batch')
    if not recipients:
        raise ValueError('Provide at least one phone number')
    return list(recipients.values()), duplicates


def eligibility(connection, row, permission_confirmed):
    if not row['valid']:
        return 'invalid_number'
    consent = db.one(connection, 'SELECT allowed FROM wa_consent WHERE phone=?', (row['phone'],))
    if consent:
        return None if consent['allowed'] else 'opted_out'
    return None if permission_confirmed else 'opt_in_required'


def set_consent(connection, phone, allowed):
    connection.execute(
        'INSERT INTO wa_consent VALUES(?,?,?) ON CONFLICT(phone) DO UPDATE SET allowed=excluded.allowed,updated_at=excluded.updated_at',
        (phone, int(allowed), db.now()),
    )


def expire_jobs(connection, sender, now):
    connection.execute("UPDATE wa_jobs SET status='queued',updated=?,available=? WHERE sender=? AND status='checking' AND updated<?",
                       (now, now, sender, now - JOB_TIMEOUT))
    connection.execute("UPDATE wa_jobs SET status='unknown',reason='send_outcome_unknown',updated=? WHERE sender=? AND status='sending' AND updated<?",
                       (now, sender, now - JOB_TIMEOUT))


def update_delivery(connection, sender, provider_id, status, now):
    receipt = db.one(connection, 'SELECT status FROM wa_receipts WHERE sender=? AND provider_id=?', (sender, provider_id))
    if receipt and DELIVERY_RANK[receipt['status']] >= DELIVERY_RANK[status]:
        return
    connection.execute(
        'INSERT INTO wa_receipts VALUES(?,?,?,?) ON CONFLICT(sender,provider_id) DO UPDATE SET status=excluded.status,updated=excluded.updated',
        (sender, provider_id, status, now),
    )
    connection.execute('UPDATE wa_jobs SET status=?,reason=?,updated=? WHERE sender=? AND provider_id=?',
                       (status, 'delivery_failed' if status == 'failed' else None, now, sender, provider_id))


class BridgeAccount(BaseModel):
    sender: str = Field(pattern=r'^[0-9]+@(s\.whatsapp\.net|lid)$')


class BeginSend(BridgeAccount):
    jid: str = Field(pattern=r'^[0-9]+@(s\.whatsapp\.net|lid)$')
    attempt: int = Field(ge=1)


class JobResult(BridgeAccount):
    attempt: int = Field(ge=1)
    status: Literal['sent', 'skipped', 'retry', 'unknown']
    reason: Literal['no_whatsapp', 'whatsapp_unconfirmed', 'check_failed', 'bridge_disconnected', 'send_outcome_unknown'] | None = None
    provider_id: str | None = Field(default=None, min_length=1, max_length=150)


class Receipt(BridgeAccount):
    provider_id: str = Field(min_length=1, max_length=150)
    status: Literal['sent', 'delivered', 'read', 'failed']


def create_router(owner, ingest_message):
    router = APIRouter()
    public = '/api/v1/whatsapp'
    private = '/api/v1/internal/whatsapp'
    owner_only = [Depends(owner)]
    worker_only = [Depends(bridge_only)]

    @router.get(public + '/status', dependencies=owner_only)
    def status():
        try:
            current = bridge_request('GET', 'status')
        except HTTPException as error:
            current = {'state': 'offline', 'message': error.detail}
        return JSONResponse(current, headers={'Cache-Control': 'no-store'})

    @router.post(public + '/connect', dependencies=owner_only)
    def connect():
        return JSONResponse(bridge_request('POST', 'connect'), headers={'Cache-Control': 'no-store'})

    @router.post(public + '/unlink', dependencies=owner_only)
    def unlink():
        return bridge_request('POST', 'unlink')

    @router.post(public + '/preview', dependencies=owner_only)
    async def preview(numbers: str = Form(''), permission_confirmed: bool = Form(False), file: UploadFile | None = File(None)):
        recipients, duplicates = await read_recipients(numbers, file)
        with db.tx() as connection:
            results = [{**row, 'reason': eligibility(connection, row, permission_confirmed)} for row in recipients]
        return {'recipients': results, 'duplicates': duplicates}

    @router.post(public + '/batches', dependencies=owner_only)
    async def create_batch(request_id: str = Form(...), message: str = Form(...), numbers: str = Form(''),
                           permission_confirmed: bool = Form(False), file: UploadFile | None = File(None)):
        if not re.fullmatch(r'[A-Za-z0-9-]{12,80}', request_id):
            raise ValueError('Invalid batch request ID')
        body = message.strip()
        if not 1 <= len(body) <= 3500:
            raise ValueError('Enter a message of up to 3500 characters')
        recipients, duplicates = await read_recipients(numbers, file)
        request_hash = hashlib.sha256(db.dumps([body, recipients, permission_confirmed]).encode()).hexdigest()
        with db.tx() as connection:
            existing = db.one(connection, 'SELECT request_hash FROM wa_batches WHERE id=?', (request_id,))
        if not existing:
            bridge = bridge_request('GET', 'status')
            sender = bridge.get('sender', '')
            if bridge.get('state') != 'connected' or not isinstance(sender, str) or not JID.fullmatch(sender):
                raise HTTPException(409, 'Connect WhatsApp before starting a batch')
        with db.tx(True) as connection:
            existing = db.one(connection, 'SELECT request_hash FROM wa_batches WHERE id=?', (request_id,))
            if existing:
                if existing['request_hash'] != request_hash:
                    raise HTTPException(409, 'This batch ID was used for a different message or recipient list')
                return {'id': request_id, 'duplicates': duplicates}
            connection.execute('INSERT INTO wa_batches VALUES(?,?,?,?,?)', (request_id, request_hash, sender, body, db.now()))
            now = time.time()
            for row in recipients:
                phone = row['phone']
                reason = eligibility(connection, row, permission_confirmed)
                if permission_confirmed and not reason:
                    connection.execute('INSERT OR IGNORE INTO wa_consent VALUES(?,?,?)', (phone, 1, db.now()))
                connection.execute('INSERT INTO wa_jobs(id,batch_id,phone,sender,body,status,reason,updated) VALUES(?,?,?,?,?,?,?,?)',
                                   (db.uid(), request_id, phone, sender, body, 'skipped' if reason else 'queued', reason, now))
            db.audit(connection, 'owner', 'whatsapp_batch_started', request_id, {'recipients': len(recipients), 'duplicates': duplicates})
        return {'id': request_id, 'duplicates': duplicates}

    @router.get(public + '/batches', dependencies=owner_only)
    def batches():
        with db.tx() as connection:
            return db.rows(connection, 'SELECT id,sender,body,created_at FROM wa_batches ORDER BY created_at DESC LIMIT 30')

    @router.get(public + '/batches/{batch_id}', dependencies=owner_only)
    def batch(batch_id):
        with db.tx(True) as connection:
            result = db.one(connection, 'SELECT id,sender,body,created_at FROM wa_batches WHERE id=?', (batch_id,))
            if not result:
                raise HTTPException(404, 'Batch not found')
            expire_jobs(connection, result['sender'], time.time())
            result['recipients'] = db.rows(connection, 'SELECT phone,status,reason,updated FROM wa_jobs WHERE batch_id=? ORDER BY rowid', (batch_id,))
            return result

    @router.post(private + '/claim', dependencies=worker_only)
    def claim(account: BridgeAccount):
        now = time.time()
        with db.tx(True) as connection:
            expire_jobs(connection, account.sender, now)
            job = db.one(connection, """SELECT id,batch_id,phone,jid,body,attempts FROM wa_jobs
                WHERE sender=? AND status='queued' AND available<=? ORDER BY batch_id IS NOT NULL,rowid LIMIT 1""", (account.sender, now))
            if job:
                connection.execute("UPDATE wa_jobs SET status='checking',reason=NULL,updated=?,attempts=attempts+1 WHERE id=?", (now, job['id']))
                job['attempts'] += 1
            return job

    @router.post(private + '/jobs/{job_id}/begin', dependencies=worker_only)
    def begin(job_id, request: BeginSend):
        now = time.time()
        with db.tx(True) as connection:
            job = db.one(connection, 'SELECT * FROM wa_jobs WHERE id=? AND sender=?', (job_id, request.sender))
            if not job or job['status'] != 'checking' or job['attempts'] != request.attempt:
                raise HTTPException(409, 'That job is no longer reserved')
            if job['batch_id']:
                reason = eligibility(connection, {'phone': job['phone'], 'valid': True}, False)
                if reason:
                    connection.execute("UPDATE wa_jobs SET status='skipped',reason=?,updated=? WHERE id=?", (reason, now, job_id))
                    return {'send': False}
                if request.jid != job['phone'][1:] + '@s.whatsapp.net':
                    raise HTTPException(422, 'WhatsApp recipient did not match the batch number')
            elif job['jid'] != request.jid:
                raise HTTPException(422, 'WhatsApp recipient did not match the conversation')
            connection.execute("UPDATE wa_jobs SET status='sending',jid=?,updated=? WHERE id=?", (request.jid, now, job_id))
            return {'send': True}

    @router.post(private + '/jobs/{job_id}/result', dependencies=worker_only)
    def result(job_id, request: JobResult):
        now = time.time()
        with db.tx(True) as connection:
            job = db.one(connection, 'SELECT * FROM wa_jobs WHERE id=? AND sender=?', (job_id, request.sender))
            if not job or job['attempts'] != request.attempt:
                raise HTTPException(409, 'That WhatsApp job is no longer reserved')
            late_ack = job['status'] == 'unknown' and request.status == 'sent' and request.provider_id
            if job['status'] in TERMINAL and not late_ack:
                return {'status': job['status']}
            reason = request.reason
            provider_id = request.provider_id
            next_at = 0
            if request.status in ('sent', 'unknown'):
                if (job['status'] != 'sending' and not late_ack) or (request.status == 'sent' and not provider_id):
                    raise HTTPException(409, 'No WhatsApp send was recorded for that job')
                receipt = db.one(connection, 'SELECT status FROM wa_receipts WHERE sender=? AND provider_id=?', (request.sender, provider_id))
                status = receipt['status'] if receipt else request.status
                if status == 'failed':
                    reason = 'delivery_failed'
            else:
                if job['status'] != 'checking':
                    raise HTTPException(409, 'A possible send requires review')
                if request.status == 'retry':
                    status = 'failed' if job['attempts'] >= 3 and reason != 'bridge_disconnected' else 'queued'
                    next_at = now + min(5 * job['attempts'], 30)
                else:
                    status = 'skipped'
            connection.execute('UPDATE wa_jobs SET status=?,reason=?,provider_id=?,available=?,updated=? WHERE id=?',
                               (status, reason, provider_id, next_at, now, job_id))
            return {'status': status}

    @router.post(private + '/receipt', dependencies=worker_only)
    def receipt(request: Receipt):
        with db.tx(True) as connection:
            update_delivery(connection, request.sender, request.provider_id, request.status, time.time())
        return {'ok': True}

    @router.post(private + '/incoming', dependencies=worker_only)
    async def incoming(sender: str = Form(...), jid: str = Form(...), phone: str = Form(...),
                       message_id: str = Form(...), kind: str = Form('text'), text: str = Form(''),
                       file: UploadFile | None = File(None)):
        phone = recipient_phone(phone)
        if not JID.fullmatch(sender) or not JID.fullmatch(jid) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', message_id):
            raise ValueError('Invalid WhatsApp message address')
        if jid.endswith('@s.whatsapp.net') and jid != phone[1:] + '@s.whatsapp.net':
            raise ValueError('WhatsApp sender and phone do not match')
        client_id = 'wa-' + hashlib.sha256(f'{sender}|{message_id}'.encode()).hexdigest()
        command = text.strip().casefold() if kind == 'text' else ''
        with db.tx(True) as connection:
            customer = db.one(connection, 'SELECT id FROM customers WHERE phone=?', (phone,))
            cid = customer['id'] if customer else db.uid()
            if not customer:
                connection.execute('INSERT INTO customers VALUES(?,?,?,?,?,?,?)', (cid, phone, 'WhatsApp customer', 'unknown', 0, 0, 'mixed'))
            if command in ('stop', 'unsubscribe', 'start'):
                stored = db.one(connection, 'SELECT id FROM messages WHERE customer_id=? AND client_id=?', (cid, client_id))
                if not stored:
                    set_consent(connection, phone, command == 'start')
                    connection.execute('INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                                       (db.uid(), cid, client_id, None, 'customer', 'text', text.strip(), None, None, 'done', db.now()))
                return {'status': 'done'}
        return await ingest_message(cid, client_id, text, '', file, kind, whatsapp=(jid, sender))

    return router
