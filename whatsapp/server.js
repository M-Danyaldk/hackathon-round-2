import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { createServer } from 'node:http';
import { access, mkdir, readFile, readdir, rename, unlink, writeFile } from 'node:fs/promises';
import { dirname, isAbsolute, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import makeWASocket, {
  DisconnectReason, downloadMediaMessage, fetchLatestBaileysVersion, fetchLatestWaWebVersion, makeCacheableSignalKeyStore, proto, useMultiFileAuthState,
} from 'baileys';
import pino from 'pino';
import QRCode from 'qrcode';
import { deliverJob, normalizeJid } from './delivery.js';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const configuredData = process.env.KIRYANA_DATA_DIR;
const data = !configuredData ? join(root, 'data') : isAbsolute(configuredData) ? configuredData : resolve(root, 'backend', configuredData);
const workspace = join(data, 'whatsapp');
const authDirectory = join(workspace, 'auth');
const inboundDirectory = join(workspace, 'inbound');
const updatesDirectory = join(workspace, 'updates');
const tokenPath = join(workspace, 'bridge-token');
await mkdir(authDirectory, { recursive: true, mode: 0o700 });
await mkdir(inboundDirectory, { recursive: true, mode: 0o700 });
await mkdir(updatesDirectory, { recursive: true, mode: 0o700 });
try {
  await writeFile(tokenPath, randomBytes(32).toString('hex'), { flag: 'wx', mode: 0o600 });
} catch (error) {
  if (error.code !== 'EEXIST') throw error;
}
const token = (await readFile(tokenPath, 'ascii')).trim();
if (!/^[a-f0-9]{64}$/.test(token)) throw new Error('Invalid local WhatsApp bridge token file');
const backendPort = Number(process.env.WHATSAPP_BACKEND_PORT || 8000);
const port = Number(process.env.WHATSAPP_BRIDGE_PORT || 3010);
const logger = pino({ level: 'silent' });
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

let socket;
let state = 'disconnected';
let qr = null;
let sender = null;
let generation = 0;
let reconnectTimer;
let actions = false;
let stopping = false;
let outgoingBusy = false;
let inboundBusy = false;
let updatesBusy = false;
let lastInboundOrder = 0;
let incomingEvents = Promise.resolve();
let webVersion;
let versionExpires = 0;

const status = () => ({ state, qr, sender });
const current = (connection, account) => socket === connection && state === 'connected' && sender === account && !stopping;

async function request(path, body, timeout = 10_000) {
  const multipart = body instanceof FormData;
  const response = await fetch(`http://127.0.0.1:${backendPort}/api/v1/internal/whatsapp/${path}`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}`, ...(!multipart && { 'Content-Type': 'application/json' }) },
    body: multipart ? body : JSON.stringify(body),
    signal: AbortSignal.timeout(timeout),
  });
  if (!response.ok) {
    const error = new Error(`Backend returned ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

async function writeQueuedFile(path, entry) {
  const temporary = path + '.tmp';
  await writeFile(temporary, JSON.stringify(entry), { mode: 0o600 });
  await rename(temporary, path);
}

async function queueUpdate(path, body) {
  const filename = Date.now() + '-' + randomBytes(8).toString('hex') + '.json';
  await writeQueuedFile(join(updatesDirectory, filename), { path, body });
}

async function forwardUpdates() {
  if (updatesBusy) return;
  updatesBusy = true;
  try {
    const files = await readdir(updatesDirectory);
    for (const name of files.filter(name => /^\d{13}-[a-f0-9]{16}\.json$/.test(name)).sort()) {
      if (stopping) return;
      const file = join(updatesDirectory, name);
      try {
        const { path, body } = JSON.parse(await readFile(file, 'utf8'));
        if (!/^(receipt|jobs\/[a-f0-9]{24}\/result)$/.test(path)) throw new SyntaxError('Invalid update route');
        await request(path, body);
        await unlink(file);
      } catch (error) {
        if (error instanceof SyntaxError || [400, 404, 409, 422].includes(error.status)) {
          await rename(file, file + '.rejected');
          console.warn('KiryanaOS rejected a queued WhatsApp status update.');
        } else {
          return;
        }
      }
    }
  } finally {
    updatesBusy = false;
  }
}

function scheduleReconnect() {
  clearTimeout(reconnectTimer);
  if (!stopping) {
    reconnectTimer = setTimeout(() => {
      if (!actions && !socket) void connect().catch(() => {});
    }, 4000);
  }
}

async function clearCredentials() {
  for (const entry of await readdir(authDirectory, { withFileTypes: true })) {
    if (entry.isFile() && entry.name.endsWith('.json')) await unlink(join(authDirectory, entry.name));
  }
}

async function lookupVersion(fetchVersion) {
  let timer;
  try {
    return await Promise.race([
      fetchVersion(),
      new Promise(resolve => { timer = setTimeout(() => resolve(null), 4500); }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

async function getWebVersion() {
  if (Date.now() < versionExpires) return webVersion;
  let result = await lookupVersion(fetchLatestBaileysVersion);
  if (!result?.isLatest) result = await lookupVersion(fetchLatestWaWebVersion);
  if (result?.isLatest) webVersion = result.version;
  versionExpires = Date.now() + (result?.isLatest ? 60 * 60_000 : 15_000);
  return webVersion;
}

async function connect() {
  if (actions) return false;
  if (socket || stopping) return true;
  actions = true;
  clearTimeout(reconnectTimer);
  const version = ++generation;
  state = 'connecting';
  qr = null;
  try {
    const { state: credentials, saveCreds } = await useMultiFileAuthState(authDirectory);
    const versionToUse = await getWebVersion();
    if (stopping || generation !== version) return false;
    const connection = makeWASocket({
      auth: { creds: credentials.creds, keys: makeCacheableSignalKeyStore(credentials.keys, logger) },
      ...(versionToUse && { version: versionToUse }),
      logger, markOnlineOnConnect: false, syncFullHistory: false,
      shouldSyncHistoryMessage: () => false,
      getMessage: async () => undefined,
    });
    socket = connection;
    let savedCredentials = Promise.resolve();
    connection.ev.on('creds.update', () => {
      if (generation === version) {
        savedCredentials = savedCredentials.then(saveCreds).catch(() => {
          console.warn('Could not persist the WhatsApp session.');
        });
      }
    });
    connection.ev.on('connection.update', update => {
      void (async () => {
        if (generation !== version || socket !== connection || stopping) return;
        if (update.connection === 'open') {
          sender = normalizeJid(connection.user?.id);
          state = sender ? 'connected' : 'disconnected';
          qr = null;
        } else if (update.connection === 'close') {
          socket = undefined;
          qr = null;
          sender = null;
          const disconnectCode = update.lastDisconnect?.error?.output?.statusCode;
          const loggedOut = disconnectCode === DisconnectReason.loggedOut;
          if (disconnectCode === 405) versionExpires = 0;
          if (loggedOut) {
            actions = true;
            state = 'disconnecting';
            try {
              await savedCredentials;
              await clearCredentials();
            } finally {
              actions = false;
              state = 'logged_out';
            }
          } else {
            state = 'reconnecting';
            scheduleReconnect();
          }
        } else if (update.qr) {
          const code = await QRCode.toDataURL(update.qr, { width: 320, margin: 2 });
          if (generation === version && socket === connection && state !== 'connected') {
            state = 'pairing';
            qr = code;
          }
        }
      })().catch(() => console.warn('Could not update WhatsApp connection status.'));
    });
    connection.ev.on('messages.upsert', ({ type, messages }) => {
      if (type !== 'notify' || generation !== version || socket !== connection) return;
      const account = sender || normalizeJid(connection.user?.id);
      if (!account) return;
      incomingEvents = incomingEvents.then(async () => {
        for (const message of messages) {
          try {
            await storeIncoming(connection, account, message);
          } catch {
            console.warn('Could not read or store an incoming WhatsApp message.');
          }
        }
      });
    });
    connection.ev.on('messages.update', messages => {
      if (generation !== version || socket !== connection || !sender) return;
      const account = sender;
      for (const { key, update } of messages) {
        if (!key.fromMe || !key.id) continue;
        const states = proto.WebMessageInfo.Status;
        const mapped = {
          [states.ERROR]: 'failed', [states.SERVER_ACK]: 'sent',
          [states.DELIVERY_ACK]: 'delivered', [states.READ]: 'read', [states.PLAYED]: 'read',
        }[update.status];
        if (mapped) void queueUpdate('receipt', { sender: account, provider_id: key.id, status: mapped })
          .catch(() => console.warn('Could not store a WhatsApp delivery receipt.'));
      }
    });
    connection.awaitSavedCredentials = () => savedCredentials;
    return true;
  } catch {
    state = 'reconnecting';
    scheduleReconnect();
    return true;
  } finally {
    actions = false;
  }
}

async function disconnect() {
  if (actions) return false;
  actions = true;
  clearTimeout(reconnectTimer);
  const connection = socket;
  ++generation;
  socket = undefined;
  sender = null;
  state = 'disconnected';
  qr = null;
  try {
    if (connection) {
      try {
        await Promise.race([connection.logout(), pause(4000)]);
      } catch {
        console.warn('Remove the device in WhatsApp if it still appears under Linked devices.');
      }
      connection.end(undefined);
      await connection.awaitSavedCredentials();
    }
    await clearCredentials();
    return true;
  } finally {
    actions = false;
  }
}

function messageContent(message) {
  let content = message;
  for (let depth = 0; content?.ephemeralMessage && depth < 4; depth++) content = content.ephemeralMessage.message;
  return content ?? {};
}

const mimeFiles = {
  'audio/ogg': 'voice.ogg', 'audio/opus': 'voice.opus', 'audio/mp4': 'voice.m4a',
  'audio/mpeg': 'voice.mp3', 'audio/wav': 'voice.wav', 'audio/webm': 'voice.webm',
  'image/jpeg': 'list.jpg', 'image/png': 'list.png', 'image/webp': 'list.webp',
};

async function storeIncoming(connection, account, message) {
  const { key } = message;
  const jid = normalizeJid(key?.remoteJid);
  if (key?.fromMe || !key?.id || !jid) return;
  let number = jid.endsWith('@lid') ? normalizeJid(key.remoteJidAlt) : jid;
  if (jid.endsWith('@lid') && !number?.endsWith('@s.whatsapp.net')) {
    number = normalizeJid(await connection.signalRepository.lidMapping.getPNForLID(jid));
  }
  if (!/^923\d{9}@s\.whatsapp\.net$/.test(number ?? '')) return;
  const content = messageContent(message.message);
  const media = content.imageMessage || content.audioMessage;
  const kind = content.imageMessage ? 'image' : content.audioMessage ? 'audio' : 'text';
  const text = (content.conversation || content.extendedTextMessage?.text || '').trim().slice(0, 8000);
  if (!text && !media) return;
  const entry = { sender: account, jid, phone: '+' + number.split('@')[0], message_id: key.id, kind, text };
  if (media) {
    const mime = media.mimetype?.split(';')[0]?.trim();
    const filename = mimeFiles[mime];
    if (!filename || !mime.startsWith(kind + '/')) return;
    const maximum = (kind === 'image' ? 10 : 20) * 1024 * 1024;
    if (Number(media.fileLength) > maximum) return;
    const stream = await downloadMediaMessage({ ...message, message: content }, 'stream', {}, {
      logger, reuploadRequest: connection.updateMediaMessage,
    });
    const chunks = [];
    let length = 0;
    for await (const chunk of stream) {
      length += chunk.length;
      if (length > maximum) return;
      chunks.push(chunk);
    }
    if (!length) return;
    entry.attachment = { filename, mime, data: Buffer.concat(chunks).toString('base64') };
  }
  const name = createHash('sha256').update([account, jid, key.id].join('|')).digest('hex');
  lastInboundOrder = Math.max(Date.now() * 1000, lastInboundOrder + 1);
  const file = join(inboundDirectory, lastInboundOrder + '-' + name + '.json');
  await writeQueuedFile(file, entry);
}

async function forwardIncoming() {
  if (inboundBusy) return;
  inboundBusy = true;
  try {
    const files = await readdir(inboundDirectory);
    for (const name of files.filter(name => /^\d{16}-[a-f0-9]{64}\.json$/.test(name)).sort()) {
      if (stopping) return;
      const path = join(inboundDirectory, name);
      const { attachment, ...fields } = JSON.parse(await readFile(path, 'utf8'));
      const form = new FormData();
      for (const [key, value] of Object.entries(fields)) form.append(key, value);
      if (attachment) {
        form.append('file', new Blob([Buffer.from(attachment.data, 'base64')], { type: attachment.mime }), attachment.filename);
      }
      try {
        await request('incoming', form, 150_000);
        await unlink(path);
      } catch (error) {
        if ([400, 413, 422].includes(error.status)) {
          console.warn('KiryanaOS rejected an incoming WhatsApp message.');
          await rename(path, path + '.rejected');
          continue;
        }
        return;
      }
    }
  } finally {
    inboundBusy = false;
  }
}

async function sendQueued() {
  const connection = socket;
  const account = sender;
  if (outgoingBusy || !current(connection, account)) return;
  outgoingBusy = true;
  try {
    const job = await request('claim', { sender: account });
    if (job) await deliverJob({
      job, connection, sender: account, connected: () => current(connection, account),
      request: (path, body) => path.endsWith('/result') ? queueUpdate(path, body) : request(path, body),
    });
  } finally {
    outgoingBusy = false;
  }
}

const server = createServer(async (req, res) => {
  if (req.method === 'GET' && req.url === '/') {
    res.writeHead(302, { Location: `http://127.0.0.1:${backendPort}/#whatsapp`, 'Cache-Control': 'no-store' });
    res.end();
    return;
  }
  const reply = (code, value) => {
    res.writeHead(code, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' });
    res.end(JSON.stringify(value));
  };
  const provided = Buffer.from(req.headers.authorization ?? '');
  const expected = Buffer.from('Bearer ' + token);
  if (provided.length !== expected.length || !timingSafeEqual(provided, expected)) return reply(401, { error: 'Unauthorized' });
  try {
    if (req.method === 'GET' && req.url === '/status') return reply(200, status());
    if (req.method === 'POST' && req.url === '/connect') {
      if (actions) return reply(409, status());
      void connect();
      return reply(200, status());
    }
    if (req.method === 'POST' && req.url === '/unlink') return reply(await disconnect() ? 200 : 409, status());
    return reply(404, { error: 'Unknown route' });
  } catch {
    return reply(503, { error: 'WhatsApp action unavailable' });
  }
});

const timer = setInterval(() => {
  void forwardIncoming().catch(() => console.warn('Could not process the WhatsApp inbox queue.'));
  void forwardUpdates().catch(() => console.warn('Could not process the WhatsApp status queue.'));
  void sendQueued().catch(() => {});
}, 1500);
server.listen(port, '127.0.0.1', async () => {
  console.log(`KiryanaOS WhatsApp service ready on 127.0.0.1:${port}`);
  try {
    await access(join(authDirectory, 'creds.json'));
    await connect();
  } catch {
    // First-time pairing starts from the owner dashboard.
  }
});
function shutdown() {
  stopping = true;
  ++generation;
  clearInterval(timer);
  clearTimeout(reconnectTimer);
  socket?.end(undefined);
  server.close();
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
