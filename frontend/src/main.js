import React,{useState,useEffect,useRef} from 'react';
import {createRoot} from 'react-dom/client';
import './style.css';
const h=React.createElement;
const el=(tag,props,...children)=>h(tag,props,...children.flat(Infinity).filter(x=>x!==null&&x!==undefined&&x!==false));
const d=(className,...children)=>el('div',{className},...children);
const txt=(x,cl='')=>el('span',{className:cl},String(x??'—'));
const fmt=x=>'Rs '+((Number(x)||0)/100).toLocaleString('en-PK',{maximumFractionDigits:2});
const short=x=>String(x||'').slice(0,8);
const dt=x=>x?new Date(x).toLocaleString('en-PK',{dateStyle:'medium',timeStyle:'short'}):'—';
const uid=()=>crypto.randomUUID?.()||Date.now()+'-'+Math.random().toString(36).slice(2);
const btn=(title,fn,cl='',disabled=false)=>el('button',{type:'button',className:'btn '+cl,onClick:fn,disabled},title);
const field=(label,value,set,type='text',placeholder='')=>el('label',{className:'field'},el('span',{},label),el('input',{type,value,onChange:e=>set(e.target.value),placeholder}));
const select=(value,set,options,label)=>el('select',{value,'aria-label':label,onChange:e=>set(e.target.value)},options.map(o=>el('option',{key:typeof o==='string'?o:o.value,value:typeof o==='string'?o:o.value},typeof o==='string'?o:o.label)));
const badge=(x)=>txt(String(x||'pending').replaceAll('_',' '),'badge '+(/^(online|sent|read|connected)$|confirmed|delivered|approve|done|available|ok|cash|verified/i.test(x)&&!/unavailable|not verified/i.test(x)?'green':/offline|risk|error|out of stock|reject|failed|locked|credit_|packed_edit/i.test(x)?'red':/pending|clarification|fallback|packed|credit|awaiting|unknown|connecting/i.test(x)?'amber':'blue'));
const panel=(title,sub,...children)=>d('panel',title&&d('panel-head',d('',el('h3',{},title),sub&&el('p',{},sub))),...children);
const stat=(label,value,sub,icon='◈',cl='')=>d('stat',d('stat-top',txt(icon,'stat-icon '+cl),txt(label,'muted')),el('strong',{},value),el('small',{},sub));
const empty=x=>d('empty',txt('◇','empty-icon'),el('p',{},x));
function workspaceEmpty(icon, title, description, ...actions) {
  return el('section', { className: 'workspace-empty' },
    el('span', { className: 'workspace-empty-icon', 'aria-hidden': true }, icon),
    el('h2', {}, title), el('p', {}, description),
    actions.some(Boolean) && d('empty-actions', actions));
}
function screenStatus(resource, loadingText) {
  if (resource.loading) return el('p', { className: 'screen-status', role: 'status' }, loadingText);
  if (resource.error) return d('alert red', resource.error, btn('Retry', resource.refresh, 'ghost small'));
  return null;
}
const customerChatLink = (label = 'Open customer chat') =>
  el('a', { className: 'btn primary', href: '/#chat', target: '_blank', rel: 'noopener noreferrer' }, label);
function table(cols,rows){return d('table-wrap',el('table',{},el('thead',{},el('tr',{},cols.map(x=>el('th',{key:x},x)))),el('tbody',{},rows.length?rows.map((r,i)=>el('tr',{key:i},r.map((v,j)=>el('td',{key:j},v)))):el('tr',{},el('td',{colSpan:cols.length,className:'muted'},'No records yet.')))));}
let token='',notify=()=>{};
async function api(path, options = {}) {
  const requestToken = token;
  const headers = { ...options.headers };
  if (requestToken) headers.Authorization = 'Bearer ' + requestToken;
  if (options.body && !(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
    options = { ...options, body: JSON.stringify(options.body) };
  }
  const response = await fetch('/api/v1' + path, { ...options, headers });
  if (response.status === 401 && requestToken && path !== '/auth/logout' && requestToken === token) {
    window.dispatchEvent(new Event('kiryana-session-expired'));
  }
  if (!response.ok) {
    let message;
    try {
      const error = await response.json();
      message = typeof error.detail === 'string' ? error.detail : JSON.stringify(error.detail || error);
    } catch {
      message = response.statusText;
    }
    throw Error(message || 'Request failed');
  }
  return response.json();
}

async function download(path, name, open = false) {
  const preview = open ? window.open('', '_blank') : null;
  if (preview) preview.opener = null;
  if (name.endsWith('.pdf')) notify('Preparing invoice…');
  try {
    const response = await fetch('/api/v1' + path, { headers: { Authorization: 'Bearer ' + token } });
    if (!response.ok) {
      if (response.status === 401) window.dispatchEvent(new Event('kiryana-session-expired'));
      const error = await response.json().catch(() => ({}));
      throw Error(error.detail || 'Download failed');
    }
    const url = URL.createObjectURL(await response.blob());
    if (preview) {
      preview.location.replace(url);
    } else {
      const link = document.createElement('a');
      link.href = url;
      link.download = name;
      link.hidden = true;
      document.body.append(link);
      link.click();
      link.remove();
    }
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
    if (name.endsWith('.pdf')) notify('Invoice ready.');
  } catch (error) {
    preview?.close();
    notify(error.message, true);
  }
}

const action = async (run, refresh = () => {}) => {
  try {
    await run();
    await refresh();
    notify('Saved successfully');
  } catch (error) {
    notify(error.message, true);
  }
};

function useLoad(path, interval = 0) {
  const identity = token;
  const [result, setResult] = useState(null);
  const reload = useRef(null);
  useEffect(() => {
    if (!path) return;
    let active = true;
    let timer;
    let pending;
    const run = async () => {
      clearTimeout(timer);
      pending?.abort();
      const request = new AbortController();
      pending = request;
      const limit = setTimeout(() => request.abort('timeout'), 12_000);
      try {
        const data = await api(path, { signal: request.signal });
        if (active && request === pending) setResult({ path, identity, data, error: '' });
      } catch (error) {
        if (active && request === pending) {
          setResult(previous => ({
            path, identity,
            data: previous?.path === path && previous?.identity === identity ? previous.data : null,
            error: request.signal.reason === 'timeout' ? 'The server took too long to respond.' : error.message,
          }));
        }
      } finally {
        clearTimeout(limit);
        if (active && request === pending && interval) timer = setTimeout(run, interval);
      }
    };
    reload.current = run;
    void run();
    return () => {
      active = false;
      reload.current = null;
      clearTimeout(timer);
      pending?.abort();
    };
  }, [path, identity, interval]);
  const current = result?.path === path && result?.identity === identity ? result : null;
  return {
    data: current?.data ?? null,
    error: current?.error || '',
    loading: Boolean(path && !current),
    refresh: () => reload.current?.(),
  };
}

function Media({ m }) {
  const [state, setState] = useState({ url: '', error: false });
  const [attempt, setAttempt] = useState(0);
  const identity = token;
  useEffect(() => {
    const request = new AbortController();
    let url;
    setState({ url: '', error: false });
    async function load() {
      try {
        const response = await fetch('/api/v1/media/' + m.id, {
          headers: { Authorization: 'Bearer ' + identity }, signal: request.signal,
        });
        if (!response.ok) throw Error('Attachment unavailable');
        const blob = await response.blob();
        if (request.signal.aborted) return;
        url = URL.createObjectURL(blob);
        setState({ url, error: false });
      } catch {
        if (!request.signal.aborted) setState({ url: '', error: true });
      }
    }
    void load();
    return () => {
      request.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [m.id, attempt, identity]);
  if (state.error) return btn('Retry attachment', () => setAttempt(value => value + 1), 'tiny');
  if (!state.url) return txt('Loading attachment…', 'muted');
  return m.kind === 'image'
    ? el('img', { className: 'attachment', src: state.url, alt: 'Customer shopping list' })
    : el('audio', { controls: true, src: state.url, preload: 'metadata' });
}

function Composer({ cid, ownerMode, questionId, busy, run }) {
  const [text, setText] = useState('');
  const [file, setFile] = useState(null);
  const [recording, setRecording] = useState(false);
  const [openingMic, setOpeningMic] = useState(false);
  const [preview, setPreview] = useState('');
  const recorder = useRef(null);
  const mounted = useRef(false);
  const key = useRef(null);
  const kind = !file ? 'text' : /\.(png|jpe?g|webp)$/i.test(file.name) ? 'image' : 'audio';
  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      recorder.current?.stream.getTracks().forEach(track => track.stop());
    };
  }, []);

  function changeFile(attachment) {
    key.current = null;
    setPreview('');
    setFile(attachment);
  }

  async function record() {
    if (recording) {
      recorder.current?.stop();
      return;
    }
    setOpeningMic(true);
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      const active = new MediaRecorder(stream);
      recorder.current = active;
      const chunks = [];
      active.ondataavailable = event => chunks.push(event.data);
      active.onerror = () => {
        active.onstop = null;
        stream.getTracks().forEach(track => track.stop());
        if (mounted.current) {
          setRecording(false);
          notify('Recording stopped. Try again or attach an audio file.', true);
        }
      };
      active.onstop = () => {
        stream.getTracks().forEach(track => track.stop());
        if (!mounted.current) return;
        setRecording(false);
        const mime = active.mimeType || 'audio/webm';
        const ext = mime.includes('ogg') ? 'ogg' : mime.includes('mp4') ? 'm4a' : 'webm';
        const voice = new File(chunks, 'voice.' + ext, { type: mime });
        if (voice.size) changeFile(voice);
      };
      active.start();
      setRecording(true);
    } catch (error) {
      stream?.getTracks().forEach(track => track.stop());
      notify('Microphone unavailable: ' + error.message, true);
    } finally {
      if (mounted.current) setOpeningMic(false);
    }
  }

  function send(event) {
    event.preventDefault();
    if (busy || recording || (!text.trim() && !file)) return;
    void run(async () => {
      const path = '/chat/conversations/' + cid;
      if (ownerMode) {
        await api(path + '/owner-message', { method: 'POST', body: { text } });
      } else {
        const form = new FormData();
        if (!key.current || key.current.questionId !== questionId) key.current = { id: uid(), questionId };
        form.append('client_id', key.current.id);
        form.append('text', text);
        form.append('kind', kind);
        if (questionId) form.append('question_id', questionId);
        if (file) form.append('file', file);
        await api(path + '/messages', { method: 'POST', body: form });
      }
      setText('');
      changeFile(null);
    });
  }

  return el('form', { className: 'composer', onSubmit: send, 'aria-busy': busy },
    file && d('file-preview',
      kind === 'image' ? el('img', { src: preview || undefined, alt: 'Attachment preview' })
        : el('audio', { src: preview || undefined, controls: true }),
      txt(file.name), btn('Remove', () => changeFile(null), 'ghost', busy)),
    d('compose-row',
      !ownerMode && el('label', { className: 'attach-btn', title: 'Attach a photo or audio file' }, '＋',
        el('input', { type: 'file', disabled: busy || recording, 'aria-label': 'Attach a photo or audio file',
          accept: '.png,.jpg,.jpeg,.webp,.opus,.ogg,.wav,.mp3,.m4a,.webm,.mp4',
          onChange: event => {
            if (event.target.files[0]) changeFile(event.target.files[0]);
            event.target.value = '';
          } })),
      !ownerMode && btn(recording ? 'Stop recording' : 'Record audio', record, recording ? 'danger voice-button' : 'ghost voice-button', busy || openingMic),
      el('input', { 'aria-label': ownerMode ? 'Owner reply' : 'Message', value: text,
        placeholder: ownerMode ? 'Type an owner reply…' : 'Type a message…', maxLength: ownerMode ? 2000 : 8000,
        onChange: event => { setText(event.target.value); key.current = null; }, disabled: busy }),
      el('button', { className: 'btn primary', type: 'submit', disabled: busy || recording || (!text.trim() && !file) },
        busy ? 'Sending…' : 'Send')),
    recording && el('p', { className: 'recording-status', role: 'status' }, 'Recording audio'),
    busy && el('p', { className: 'muted', role: 'status' }, ownerMode ? 'Sending your reply…' : 'Processing your message…'));
}

function Conversation({ cid, ownerMode = false, review, shop = 'KiryanaOS' }) {
  const path = '/chat/conversations/' + cid + '/messages';
  const data = useLoad(cid ? path : null, 1300);
  const orderData = useLoad(ownerMode ? null : '/orders', 2500);
  const scroll = useRef(null);
  const stickToBottom = useRef(true);
  const busyRef = useRef(false);
  const [busy, setBusy] = useState(false);
  const messages = data.data?.messages || [];
  const question = data.data?.state?.question;
  useEffect(() => {
    stickToBottom.current = true;
  }, [cid]);
  useEffect(() => {
    if (stickToBottom.current && scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [cid, messages.length]);

  async function run(send) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    try {
      await send();
      stickToBottom.current = true;
      await Promise.all([data.refresh(), orderData.refresh()]);
    } catch (error) {
      notify(error.message, true);
      await data.refresh();
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  function answer(text) {
    return run(async () => {
      const form = new FormData();
      form.append('client_id', uid());
      form.append('text', text);
      form.append('kind', 'text');
      form.append('question_id', question.id);
      await api(path, { method: 'POST', body: form });
    });
  }

  const options = {
    confirm: ['Confirm order', 'Cancel quote'],
    substitute: ['Accept substitute', 'Decline'],
    history: ['Use previous order', 'Choose something else'],
    duplicate: ['Place another order', 'Ignore duplicate'],
  };
  let replies;
  if (!ownerMode && question) {
    if (question.kind === 'product') {
      replies = question.options.map((option, index) => btn(option.name, () => answer(String(index + 1)), 'small', busy));
    } else if (question.kind === 'payment') {
      replies = [btn('Cash', () => answer('cash'), 'small', busy), btn('Credit / Udhaar', () => answer('credit'), 'small', busy)];
    } else if (options[question.kind]) {
      const [yes, no] = options[question.kind];
      replies = [btn(yes, () => answer('yes'), 'primary small', busy), btn(no, () => answer('no'), 'small', busy)];
    }
  }

  return d('conversation',
    d('conversation-head', d('avatar', shop.slice(0, 2).toUpperCase()), el('b', {}, ownerMode ? 'Customer conversation' : shop),
      question && badge('awaiting reply')),
    el('div', { className: 'chat-scroll', ref: scroll, role: 'log', 'aria-label': 'Conversation messages',
      onScroll: event => {
        const { scrollHeight, scrollTop, clientHeight } = event.currentTarget;
        stickToBottom.current = scrollHeight - scrollTop - clientHeight < 70;
      } },
    data.error && d('alert red', data.error),
    data.loading && el('p', { className: 'muted', role: 'status' }, 'Loading conversation…'),
    !data.loading && !data.error && !messages.length && empty(ownerMode ? 'No messages in this conversation yet.' : 'Send a text, voice note or handwritten list to start an order.'),
    messages.map(message => {
      const outgoing = ownerMode ? message.direction !== 'customer' : message.direction === 'customer';
      return el('div', { className: 'message ' + (outgoing ? 'out' : 'in'), key: message.id },
        message.media && el(Media, { m: message }),
        message.text && el('div', { className: 'message-text', dir: 'auto' }, message.text),
        d('message-meta', message.kind !== 'text' && txt(message.kind + ' · '),
          el('time', { dateTime: message.created_at }, dt(message.created_at)),
          message.status !== 'done' && badge(message.status),
          ownerMode && message.kind === 'image' && btn('Review handwriting', () => review(message.id), 'tiny')));
    })),
    replies && d('quick-reply', replies),
    el(Composer, { key: cid, cid, ownerMode, questionId: question?.id, busy, run }),
    !ownerMode && d('customer-orders', el('b', {}, 'Your orders'),
      orderData.error && d('alert red', orderData.error),
      !orderData.loading && !orderData.error && !orderData.data?.length && txt('Confirmed orders will appear here.', 'muted'),
      (orderData.data || []).slice(0, 4).map(order => el('div', { className: 'order-mini', key: order.id },
        txt('#' + short(order.id) + ' · ' + fmt(order.total)), badge(order.status),
        btn('English invoice', () => download('/invoices/' + order.id + '/' + order.version, 'invoice.pdf'), 'tiny'),
        btn('اردو PDF', () => download('/invoices/' + order.id + '/' + order.version + '?lang=ur', 'invoice-urdu.pdf'), 'tiny')))));
}
function Overview({ nav }) {
  const summary = useLoad('/dashboard/summary', 2500);
  const orders = useLoad('/orders', 2500);
  const decisions = useLoad('/decisions', 2500);
  const customers = useLoad('/customers', 3500);
  const totals = summary.data;
  const names = Object.fromEntries((customers.data || []).map(customer => [customer.id, customer.name]));
  const openDecisions = (decisions.data || []).filter(decision => decision.status === 'pending');
  const days = Object.entries(totals?.daily || {});
  const scale = Math.max(1, ...days.map(([, value]) => Math.abs(value)));
  const loading = label => el('p', { className: 'muted panel-loading', role: 'status' }, label);
  const waiting = (totals?.pending || []).filter(entry => {
    try { return Boolean(JSON.parse(entry.payload).question); } catch { return false; }
  }).map(entry => ({ id: entry.customer_id, customer_id: entry.customer_id, question: true }));
  const columns = [
    ['New / Confirmed', 'blue', (orders.data || []).filter(order => order.status === 'confirmed')],
    ['Clarification', 'amber', waiting],
    ['Packed', 'purple', (orders.data || []).filter(order => order.status === 'packed')],
    ['Delivered', 'green', (orders.data || []).filter(order => order.status === 'delivered')],
  ];

  return d('page-grid',
    summary.error && d('alert red', 'Could not refresh the shop summary. ' + summary.error),
    d('stats',
      stat("Today's sales", totals ? fmt(totals.sales_today) : '—', 'Confirmed orders and adjustments', '↗', 'green'),
      stat('Active orders', totals?.active_orders ?? '—', 'Confirmed and packed', '▣', 'blue'),
      stat('Needs your decision', totals?.decisions ?? '—', 'Owner review required', '!', 'red'),
      stat('Outstanding credit', totals ? fmt(totals.outstanding) : '—', 'Customer credit balances', '◈', 'amber')),
    d('overview-grid',
      panel('Live orders', 'Track orders from confirmation to delivery',
        orders.error && d('alert red', orders.error),
        orders.loading || summary.loading ? loading('Loading orders…')
          : columns.every(([, , items]) => !items.length) && !orders.error && !summary.error
            ? workspaceEmpty('▣', 'No orders in the pipeline', 'Start in customer chat or connect WhatsApp to receive orders here.',
              customerChatLink(), btn('Open WhatsApp', () => nav('whatsapp'), 'ghost'))
            : d('kanban', columns.map(([label, color, items]) => el('section', { key: label, className: 'kanban-col' },
            d('kanban-title', txt('●', 'dot ' + color), txt(label), txt(items.length, 'count')),
            items.length ? items.map(order => el('div', { key: order.id, className: 'kanban-card' },
              el('b', {}, names[order.customer_id] || 'Customer'), txt(order.question ? 'Awaiting answer' : '#' + short(order.id)),
              order.total !== undefined && el('strong', {}, fmt(order.total)),
              btn('View', () => nav(order.question ? 'inbox' : 'orders', order.id), 'tiny'))) : empty('No orders'))))),
      panel('Needs your decision', 'Prioritize risk and customer requests',
        decisions.error && d('alert red', decisions.error),
        decisions.loading ? loading('Loading decisions…') : openDecisions.length
          ? openDecisions.slice(0, 5).map(decision => el('div', { key: decision.id, className: 'decision-mini' },
            badge(decision.code), el('b', {}, names[decision.customer_id] || 'Customer'),
            el('p', {}, decision.payload.message), btn('Review', () => nav('decisions', decision.id), 'tiny')))
          : !decisions.error && empty('No decisions waiting'),
        btn('Open decision center', () => nav('decisions'), 'primary wide'))),
    d('overview-grid',
      panel('Daily sales', 'Last seven days · PKR',
        summary.loading ? loading('Loading sales…') : days.some(([, value]) => value !== 0)
          ? d('chart', days.map(([day, value]) => el('div', { className: 'bar-col', key: day },
            txt(fmt(value), 'bar-label'), el('div', { className: 'bar' + (value < 0 ? ' negative' : ''),
              style: { height: Math.max(3, Math.abs(value) / scale * 110) + 'px' } }), txt(day.slice(5), 'muted'))))
          : !summary.error && workspaceEmpty('↗', 'No sales recorded this week', 'Confirmed orders and adjustments will appear here.')),
      panel('Stock watch', 'Items needing attention',
        summary.loading ? loading('Loading stock…') : totals?.low_stock?.length
          ? totals.low_stock.map(item => el('div', { key: item.sku, className: 'stock-watch' },
            txt(item.name), badge(item.stock === 0 ? 'out of stock' : 'low stock'), txt(item.stock / item.factor + ' ' + item.unit)))
          : !summary.error && empty('No low stock alerts'))));
}
function Inbox({selected,nav}){const cs=useLoad('/customers',3000),tr=useLoad('/traces',2500),os=useLoad('/orders',2500);const [cid,setCid]=useState(selected||''),[search,setSearch]=useState(''),[tab,setTab]=useState('Order');useEffect(()=>{if(selected)setCid(selected);else if(!cid&&cs.data?.length)setCid(cs.data[0].id)},[selected,cs.data?.length]);const c=useLoad(cid?'/customers/'+cid:null,2500),chat=useLoad(cid?'/chat/conversations/'+cid+'/messages':null,2000);const trace=(tr.data||[]).find(t=>t.customer_id===cid),state=chat.data?.state||{},order=(os.data||[]).find(o=>o.customer_id===cid),lines=state.quote?.lines||state.lines||order?.lines||[];
if (!cs.data?.length) return panel(null, null, screenStatus(cs, 'Loading conversations…') ||
  workspaceEmpty('▤', 'No conversations yet', 'Messages appear here after a customer starts a chat or sends a WhatsApp message.', customerChatLink(), btn('Open WhatsApp', () => nav('whatsapp'), 'ghost')));
return d('inbox-layout',panel('Conversations','Customer messages',el('input',{className:'search',value:search,placeholder:'Search conversations…',onChange:e=>setSearch(e.target.value)}),(cs.data||[]).filter(x=>(x.name+' '+x.phone).toLowerCase().includes(search.toLowerCase())).map(x=>el('button',{key:x.id,className:'customer-row '+(cid===x.id?'selected':''),onClick:()=>setCid(x.id)},d('avatar',x.name.slice(0,2).toUpperCase()),d('',el('b',{},x.name),d('muted',x.phone)),badge(x.type)))),cid?el(Conversation,{cid,ownerMode:true,review:id=>nav('handwriting',id)}):empty('Select a conversation'),panel('Order inspector','Live extraction and customer context',d('tabs',...['Order','Customer','Raw JSON'].map(x=>btn(x,()=>setTab(x),tab===x?'tab active':'tab'))),tab==='Raw JSON'?el('pre',{},JSON.stringify(trace?.extraction??null,null,2)):tab==='Customer'?d('',el('h3',{},c.data?.name),txt(c.data?.phone),d('stock-watch','Outstanding',fmt(c.data?.balance)),d('stock-watch','Credit limit',fmt(c.data?.credit_limit)),btn('View customer profile',()=>nav('customers',cid),'ghost')):d('',lines.length?lines.map(l=>d('inspect-line',el('b',{},l.name||l.sku),txt(l.display_qty?l.display_qty+' '+l.unit:'Base quantity: '+l.qty),l.total!==undefined&&el('strong',{},fmt(l.total)))):empty('No resolved order yet'),state.question&&d('alert amber',state.question.text),d('total-line','Draft / latest total',el('strong',{},state.quote || order ? fmt(state.quote?.total??order?.total) : '—')),order&&btn('Open order →',()=>nav('orders',order.id),'primary wide')),trace&&btn('Inspect latest trace',()=>nav('traces',trace.id),'ghost wide'),trace&&btn('Correct extraction',()=>nav('handwriting',trace.message_id),'ghost wide')));}
function Orders({selected,nav}){const list=useLoad('/orders',2200);const [oid,setOid]=useState(selected||'');useEffect(()=>{if(selected)setOid(selected);else if(!oid&&list.data?.length)setOid(list.data[0].id)},[selected,list.data?.length]);const o=useLoad(oid?'/orders/'+oid:null,2000),v=useLoad(oid?'/orders/'+oid+'/versions':null,2000),moves=useLoad(oid?'/orders/'+oid+'/movements':null,2500);const a=o.data,prev=v.data?.[1];const refresh=async()=>{await Promise.all([o.refresh(),v.refresh(),moves.refresh(),list.refresh()])};if (!list.data?.length) return panel(null, null, screenStatus(list, 'Loading orders…') ||
  workspaceEmpty('▣', 'No confirmed orders yet', 'Confirm a draft in customer chat to see order versions, invoices and stock changes here.', customerChatLink(), btn('Smart inbox', () => nav('inbox'), 'ghost')));return d('page-grid',d('toolbar',select(oid,setOid,(list.data||[]).map(x=>({value:x.id,label:'#'+short(x.id)+' · '+fmt(x.total)+' · '+x.status}))),a&&btn('Invoice',()=>nav('exports',oid),'ghost'),a&&a.status==='confirmed'&&btn('Mark as packed',()=>action(()=>api('/orders/'+oid+'/pack',{method:'POST',body:{version:a.version}}),refresh),'primary'),a&&a.status==='packed'&&btn('Mark delivered',()=>action(()=>api('/orders/'+oid+'/deliver',{method:'POST',body:{version:a.version}}),refresh),'primary')),a&&d('stats',stat('Order status',a.status,'Version '+a.version,'▣'),stat('Previous total',prev?fmt(prev.total):'—','Prior invoice','◈'),stat('Revised total',fmt(a.total),'Current invoice','↗','green'),stat('Difference',fmt(a.total-(prev?.total??a.total)),'Change in total','±','amber')),a&&d('main-aside',d('page-grid',panel('Order revision','Immutable invoice snapshots',table(['Product','Previous qty','Current qty','Unit price','Current total'],[...a.lines.map(l=>{const old=prev?.lines.find(x=>x.sku===l.sku);return [d(old&&old.qty!==l.qty?'changed':'',el('b',{},l.name),d('muted',l.sku)),old?old.display_qty+' '+old.unit:'—',l.display_qty+' '+l.unit,fmt(l.rate),fmt(l.total)]}),...(prev?.lines||[]).filter(l=>!a.lines.some(x=>x.sku===l.sku)).map(l=>[txt(l.name,'removed'),l.display_qty+' '+l.unit,txt('Removed','red-text'),'—',fmt(0)])]),d('total-line','Total',el('strong',{},fmt(a.total)))),panel('Inventory adjustment','Actual signed stock movements',table(['SKU','Version','Base-unit delta','Reason'],(moves.data||[]).map(m=>[m.sku,m.version,txt((m.delta>0?'+':'')+m.delta,m.delta>0?'green-text':'red-text'),m.reason])))),d('page-grid',panel('Order state','Fulfilment lifecycle',...['confirmed','packed','delivered'].map(x=>d('timeline-item',badge(x),txt(x===a.status?'Current':'—'))),a.status==='packed'&&d('alert amber','Packed orders are locked. Customer edits require owner approval.')),panel('Version history','Prior snapshots',(v.data||[]).map(x=>d('stock-watch',txt('V'+x.version),fmt(x.total),btn('PDF',()=>download('/invoices/'+oid+'/'+x.version,'invoice-v'+x.version+'.pdf'),'tiny'))),d('muted','Delivery: '+(a.delivery||'Not scheduled'))))));}
function Decisions({selected,packed=false,nav}){const list=useLoad('/decisions',2000),cs=useLoad('/customers',2500);const [id,setId]=useState(selected||''),[note,setNote]=useState('');const all=list.data||[];const ds=packed?all.filter(x=>['PACKED_EDIT','PRICE_DISPUTE','CANCELLATION','DELIVERED_EDIT','DUPLICATE_ORDER','UNIT_CONFLICT'].includes(x.code)):all;useEffect(()=>{if(selected)setId(selected);else if(!id&&ds.length)setId(ds[0].id)},[selected,ds.length]);const x=ds.find(y=>y.id===id),c=cs.data?.find(z=>z.id===x?.customer_id);const run=a=>action(()=>api('/decisions/'+id+'/resolve',{method:'POST',body:{action:a,note}}),list.refresh);
if (!ds.length) return panel(null, null, screenStatus(list, 'Loading approvals…') ||
  workspaceEmpty('◇', packed ? 'No fulfillment exceptions' : 'No requests awaiting review',
    packed ? 'Requests to change a packed or delivered order will appear here.' : 'Requests that need an owner decision will appear here, along with their review history.',
    btn(packed ? 'View orders' : 'Open Smart inbox', () => nav(packed ? 'orders' : 'inbox'), 'ghost')));
return d('page-grid',d('stats three',stat('Awaiting review',ds.filter(x=>x.status==='pending').length,'Owner action required','!','red'),stat('Critical',ds.filter(x=>x.status==='pending'&&/CREDIT|PACKED/.test(x.code)).length,'Credit and packed edits','▣','red'),stat('Review history',ds.filter(x=>x.status!=='pending').length,'Resolved requests','✓','green')),d('decision-layout',panel(packed?'Exception queue':'Review queue','Select a request',ds.length?ds.map(x=>el('button',{key:x.id,className:'decision-row '+(id===x.id?'selected':''),onClick:()=>setId(x.id)},badge(x.code),el('b',{},cs.data?.find(c=>c.id===x.customer_id)?.name||'Customer'),txt(x.payload.message),d('muted',dt(x.created_at)+' · '+x.status))):empty('No owner requests yet')),x?panel(x.code.replaceAll('_',' ')+' review','Human decision required',d('alert '+(x.code==='PACKED_EDIT'?'red':'amber'),x.code==='PACKED_EDIT'?'Packed: no automatic modification was applied.':'This request needs owner review before any privileged change.'),d('detail-grid',d('',txt('Customer','muted'),el('b',{},c?.name||'Customer')),d('',txt('Request status','muted'),badge(x.status)),d('',txt('Credit limit','muted'),el('b',{},fmt(c?.credit_limit))),d('',txt('Outstanding','muted'),el('b',{},fmt(c?.balance)))),el('h4',{},'Original request'),d('quote-block',x.payload.message),x.payload.amount!==undefined&&d('stock-watch','Requested amount',el('b',{},fmt(x.payload.amount))),x.payload.changes&&table(['Operation','Item / delivery','Quantity'],x.payload.changes.map(y=>[y.operation,y.item||y.delivery,y.quantity||'—'])),x.order_id&&btn('View locked order',()=>nav('orders',x.order_id),'ghost'),x.status==='pending'&&d('page-grid',field('Owner note / correction',note,setNote),d('toolbar',btn('Approve',()=>run('approve'),'primary'),btn('Request prepayment',()=>run('prepayment')),btn('Ask clarification',()=>run('clarify')),btn('Reject request',()=>run('reject'),'danger'))),x.resolved_at&&d('alert green','Resolved '+dt(x.resolved_at)+' · '+(x.note||x.status))):panel('Request detail','Select an item',empty('Nothing selected'))));}
function Inventory({selected}){const data=useLoad('/catalog',2500);const [search,setSearch]=useState(''),[stockFilter,setStockFilter]=useState('all'),[edit,setEdit]=useState(null),[importKind,setImportKind]=useState(selected==='customers'?'customers':'catalog'),[file,setFile]=useState(null),[mapping,setMapping]=useState('{}'),[preview,setPreview]=useState(null);useEffect(() => {
  if (selected === 'customers' || selected === 'catalog') {
    setImportKind(selected);
    document.getElementById('inventory-import')?.scrollIntoView({ block: 'nearest' });
  }
}, [selected]);
const ps=data.data||[];const out=ps.filter(p=>p.stock===0);const newItem=()=>setEdit({sku:'',name:'',category:'',brand:'',aliases:'',unit:'kg',price:'',stock:'',low_stock:2,household_max:50,bulk_min_qty:'',bulk_unit_price:''});const change=(key,val)=>setEdit(x=>({...x,[key]:val}));const save=()=>action(async()=>{await api('/catalog',{method:'POST',body:{...edit,bulk_min_qty:edit.bulk_min_qty===''?null:edit.bulk_min_qty,bulk_unit_price:edit.bulk_unit_price===''?null:edit.bulk_unit_price}});setEdit(null)},data.refresh);async function pre(){try{const f=new FormData();f.append('kind',importKind);f.append('file',file);f.append('mapping',mapping);setPreview(await api('/imports/preview',{method:'POST',body:f}))}catch(e){notify(e.message,true)}}return d('page-grid',d('stats two',stat('Catalog products',data.data ? ps.length : '—','Active catalog items','▣','green'),stat('Out of stock',data.data ? out.length : '—','Substitution may be needed','!','red')),panel('Product catalog','Stock, pricing, and bulk rules',
screenStatus(data, 'Loading products…'),
data.data && !ps.length && workspaceEmpty('▥', 'Build your product catalog', 'Add a product manually or import a list to start taking stock-aware orders.',
  btn('Add first product',newItem,'primary'),
  btn('Import a catalog',()=>{setImportKind('catalog');document.getElementById('inventory-import')?.scrollIntoView({block:'nearest'})},'ghost')),
ps.length > 0 && d('toolbar',el('input',{className:'search',value:search,onChange:e=>setSearch(e.target.value),placeholder:'Search SKU, item or alias…'}),select(stockFilter,setStockFilter,['all','in stock','out of stock']),btn('+ Add product',newItem,'primary'),btn('Export stock',()=>download('/exports/stock','stock.csv'),'ghost')),ps.length > 0 && table(['Product / SKU','Aliases','Price / unit','Bulk rule','Available','Status','Action'],ps.filter(p=>(p.name+' '+p.sku+' '+p.aliases.join(' ')).toLowerCase().includes(search.toLowerCase())&&(stockFilter==='all'||(stockFilter==='in stock'?p.stock>0:p.stock===0))).map(p=>[d('',el('b',{},p.name),d('muted',p.sku)),p.aliases.slice(0,5).join(', '),fmt(p.price)+' / '+p.unit,p.bulk_min?`${p.display_bulk_min}+ ${p.unit}: ${fmt(p.bulk_price)}`:'—',p.display_stock+' '+p.unit,badge(p.stock===0?'out of stock':p.stock<=p.low_stock?'low stock':'available'),btn('Edit',()=>setEdit({...p,aliases:p.aliases.join(', '),price:p.price/100,stock:p.stock/p.factor,low_stock:p.low_stock/p.factor,household_max:p.household_max/p.factor,bulk_min_qty:p.bulk_min?p.bulk_min/p.factor:'',bulk_unit_price:p.bulk_price===null?'':p.bulk_price/100}),'tiny')]))),edit&&panel('Product editor','Create or update a real catalog record',d('form-grid',...['sku','name','category','brand','aliases','price','stock','low_stock','household_max','bulk_min_qty','bulk_unit_price'].map(k=>field(k.replaceAll('_',' '),edit[k]??'',v=>change(k,v))),el('label',{className:'field'},'Sale unit',select(edit.unit,v=>change('unit',v),['kg','g','piece','dozen','pack','l','ml']))),d('toolbar',btn('Save product',save,'primary'),btn('Cancel',()=>setEdit(null)))),panel('Import data','CSV, Excel and JSON · preview before applying',d('toolbar',el('span',{id:'inventory-import'}),select(importKind,setImportKind,['catalog','stock','customers','history'],'Import data type'),el('input',{type:'file',accept:'.csv,.xlsx,.json',onChange:e=>{setFile(e.target.files[0]);setPreview(null)}}),btn('Validate & preview',pre,'primary',!file)),field('Optional column mapping (JSON: source → canonical)',mapping,setMapping),preview&&d('page-grid',d('alert green',preview.count+' records validated; not applied yet.'),el('pre',{},JSON.stringify(preview.preview,null,2)),btn('Apply import',()=>action(async()=>{await api('/imports/'+preview.id+'/apply',{method:'POST'});setPreview(null);setFile(null)},data.refresh),'primary'))),panel('Substitution inspector','Same-category candidates; customer approval required',out.length?out.map(p=>d('substitution',d('alert red',el('b',{},p.name),d('',fmt(p.price)+' / '+p.unit)),txt('→'),d('alert green',ps.filter(x=>x.category===p.category&&x.sku!==p.sku&&x.stock>0&&x.unit===p.unit).map(x=>d('',el('b',{},x.name),d('',fmt(x.price)+' · '+fmt(Math.abs(x.price-p.price))+(x.price<p.price?' cheaper':' more expensive'))))||'No alternatives'))):empty('No unavailable items')));}
function Customers({selected,nav}){const cs=useLoad('/customers',2500);const [cid,setCid]=useState(selected||''),[search,setSearch]=useState(''),[edit,setEdit]=useState(null),[payment,setPayment]=useState('');useEffect(()=>{if(selected)setCid(selected);else if(!cid&&cs.data?.length)setCid(cs.data[0].id)},[selected,cs.data?.length]);const profile=useLoad(cid?'/customers/'+cid:null,2500),c=profile.data;const refresh=()=>Promise.all([profile.refresh(),cs.refresh()]);
if (!cs.data?.length) return panel(null, null, screenStatus(cs, 'Loading customers…') ||
  workspaceEmpty('♙', 'No customer profiles yet', 'Import an existing customer list or open customer chat to create the first profile.',
    btn('Import customers', () => nav('inventory', 'customers'), 'primary'), customerChatLink()));
return d('customer-layout',panel('Customers','Search and select a profile',el('input',{value:search,placeholder:'Search phone or name…',onChange:e=>setSearch(e.target.value)}),(cs.data||[]).filter(x=>(x.name+' '+x.phone).toLowerCase().includes(search.toLowerCase())).map(x=>el('button',{className:'customer-row '+(cid===x.id?'selected':''),onClick:()=>{setCid(x.id);setEdit(null)}},d('avatar',x.name.slice(0,2).toUpperCase()),d('',el('b',{},x.name),d('muted',x.phone),txt(fmt(x.balance)+' outstanding','muted'))))),c?d('page-grid',panel(c.name,c.phone+' · '+c.type,d('toolbar',badge(c.verified?'verified':'not verified'),btn('Edit profile',()=>setEdit({...c,credit_limit:c.credit_limit/100}),'ghost'),btn('Export ledger',()=>download('/exports/credit','credit.csv'),'ghost')),edit&&d('form-grid',field('Name',edit.name,v=>setEdit({...edit,name:v})),field('Credit limit (Rs)',edit.credit_limit,v=>setEdit({...edit,credit_limit:v}),'number'),select(edit.type,v=>setEdit({...edit,type:v}),['household','wholesale','unknown']),el('label',{},el('input',{type:'checkbox',checked:!!edit.verified,onChange:e=>setEdit({...edit,verified:e.target.checked})}),' Verified'),btn('Save',()=>action(async()=>{await api('/customers/'+cid,{method:'PATCH',body:edit});setEdit(null)},refresh),'primary'),btn('Cancel',()=>setEdit(null)))),d('stats three',stat('Credit limit',fmt(c.credit_limit),'Owner-defined limit','◈'),stat('Outstanding',fmt(c.balance),'Credit balance','!','amber'),stat('Available credit',fmt(c.credit_limit-c.balance),'Remaining credit','✓','green')),panel('Customer memory','Actual history and owner corrections',table(['Product','Quantity (base units)','Source','Date'],c.history.map(x=>[x.name,x.qty,x.ref,dt(x.date)])),el('h4',{},'Learned preferences'),table(['Category','SKU'],c.preferences.map(x=>[x.category,x.sku]))),panel('Credit ledger','Opening balances, purchases, edits and payments',d('toolbar',field('Record payment (Rs)',payment,setPayment,'number'),btn('Record payment',()=>action(async()=>{await api('/customers/'+cid+'/payments',{method:'POST',body:{amount:payment,operation_id:uid()}});setPayment('')},refresh),'primary',!payment)),table(['Date','Reference','Type','Signed amount'],c.ledger.map(x=>[dt(x.created_at),short(x.order_id),x.kind,fmt(x.amount)])))):empty('No customer selected'));}
const reportNames = { stock: 'Stock on hand', sales: 'Daily sales & adjustments', credit: 'Customer credit ledger' };

function Exports({ selected, nav }) {
  const orders = useLoad('/orders', 2000);
  const [oid, setOid] = useState(selected || '');
  const [lang, setLang] = useState('en');
  const [report, setReport] = useState('stock');
  const [choice, setChoice] = useState(null);
  const [preview, setPreview] = useState(null);

  useEffect(() => {
    if (selected) setOid(selected);
    else if (!oid && orders.data?.length) setOid(orders.data[0].id);
  }, [selected, orders.data?.length, oid]);

  const versions = useLoad(oid ? '/orders/' + oid + '/versions' : null, 2000);
  const version = choice?.order === oid ? choice.version : String(versions.data?.[0]?.version || '');
  const url = oid && version ? '/invoices/' + oid + '/' + version : null;
  const invoice = useLoad(url ? url + '/data' : null);
  const reports = useLoad('/exports/' + report + '?preview=true');

  useEffect(() => {
    if (!url) return;
    const controller = new AbortController();
    const key = url + lang;
    fetch('/api/v1' + url + '?preview=true&lang=' + lang, {
      headers: { Authorization: 'Bearer ' + token }, signal: controller.signal,
    }).then(response => {
      if (!response.ok) throw new Error('Could not load this invoice preview.');
      return response.text();
    }).then(html => {
      if (!controller.signal.aborted) setPreview({ key, html });
    }).catch(error => {
      if (!controller.signal.aborted) setPreview({ key, error: error.message });
    });
    return () => controller.abort();
  }, [url, lang]);

  const currentPreview = preview?.key === url + lang ? preview : null;
  const rows = reports.data || [];
  const columns = Object.keys(rows[0] || {});
  const reportOptions = Object.entries(reportNames).map(([value, label]) => ({ value, label }));

  return d('page-grid', d('main-aside',
    panel('Invoices', 'Preview and download confirmed orders in English or Urdu.',
      screenStatus(orders, 'Loading orders…'),
      orders.data?.length ? d('page-grid',
        d('toolbar',
          select(oid, value => { setOid(value); setChoice(null); }, [{ value: '', label: 'Select an order' },
            ...orders.data.map(order => ({ value: order.id, label: '#' + short(order.id) + ' · ' + fmt(order.total) }))], 'Invoice order'),
          select(version, value => setChoice({ order: oid, version: value }),
            [{ value: '', label: 'Version' }, ...(versions.data || []).map(item => ({ value: String(item.version), label: 'V' + item.version }))], 'Invoice version'),
          select(lang, setLang, [{ value: 'en', label: 'English' }, { value: 'ur', label: 'Urdu' }], 'Invoice language'),
          btn('Download PDF', () => download(url + '?lang=' + lang, 'invoice-' + short(oid) + '-v' + version + '-' + lang + '.pdf'), 'primary', !url)),
        currentPreview?.html ? el('iframe', { title: 'Invoice preview', className: 'invoice-frame', srcDoc: currentPreview.html, sandbox: '' })
          : currentPreview?.error ? d('alert red', currentPreview.error)
          : url ? el('p', { className: 'screen-status', role: 'status' }, 'Preparing preview…')
          : screenStatus(versions, 'Loading versions…') || empty('Select an order and version.'))
        : orders.data && workspaceEmpty('▧', 'No invoices yet', 'Confirm an order to make its invoice available here.',
          btn('View orders', () => nav('orders'), 'ghost'))),
    d('page-grid',
      invoice.data && panel('Order confirmation', 'Copy the confirmation text for this invoice.',
        d('confirmation', invoice.data.confirmation),
        btn('Copy confirmation', async () => {
          try { await navigator.clipboard.writeText(invoice.data.confirmation); notify('Copied confirmation.'); }
          catch { notify('Clipboard unavailable', true); }
        }, 'ghost')),
      panel('Business exports', 'Review a report or download its CSV file.',
        reportOptions.map(({ value, label }) => el('div', { key: value, className: 'report-card' },
          el('b', {}, label),
          d('toolbar',
            btn('Download CSV', () => download('/exports/' + value, value + '.csv'), 'small'),
            btn('Preview', () => setReport(value), 'small'))))))),
    panel('Report preview', null,
      select(report, setReport, reportOptions, 'Report type'),
      screenStatus(reports, 'Loading report…'),
      rows.length ? table(columns.map(column => column.replaceAll('_', ' ')),
        rows.slice(0, 100).map(row => columns.map(column => String(row[column] ?? '—'))))
        : reports.data && workspaceEmpty('▤', 'No records in this report',
          report === 'stock' ? 'Add or import products to see stock levels here.' : 'Relevant shop activity will appear here.',
          report === 'stock' && btn('Open inventory', () => nav('inventory'), 'ghost'))));
}
function Traces({selected,nav}){const traces=useLoad('/traces',2000);const [id,setId]=useState(selected||'');const all=traces.data||[];useEffect(()=>{if(selected)setId(selected);else if(!id&&all.length)setId(all[0].id)},[selected,all.length]);if (!all.length) return panel(null, null, screenStatus(traces, 'Loading executions…') ||
  workspaceEmpty('◷', 'No executions to inspect', 'Open a customer conversation and send an order to record its processing steps.',
    customerChatLink(), btn('Refresh trace', traces.refresh, 'ghost')));
const t=all.find(x=>x.id===id);const steps=t?.steps||[],calls=steps.reduce((s,x)=>s+(x.api_calls||0),0),usage=steps.filter(x=>x.usage&&typeof x.usage==='object'),sum=k=>usage.length?usage.reduce((s,x)=>s+(x.usage[k]||0),0):null;return d('page-grid',d('toolbar',select(id,setId,[{value:'',label:'Select execution trace'},...all.map(x=>({value:x.id,label:dt(x.created_at)+' · '+short(x.message_id)+' · '+x.elapsed+' ms'}))]),btn('Refresh trace',traces.refresh,'primary')),d('stats',stat('Cloud API calls',t?calls:'—','Observed provider requests','◈'),stat('Input / output tokens',usage.length?`${sum('prompt_tokens')} / ${sum('completion_tokens')}`:'Unavailable','Provider-reported usage only','▤'),stat('Processing latency',t?t.elapsed+' ms':'—','Wall clock','◷','green'),stat('Estimated API cost','Unavailable','No configured rate card','Rs','amber')),d('main-aside',panel('Execution pipeline','Real dependency steps and recorded evidence',steps.length?steps.map((s,i)=>d('trace-step '+(s.status==='error'?'trace-error':''),d('step-num',String(i+1).padStart(2,'0')),d('',el('b',{},s.stage),el('p',{},[s.provider,s.model,s.route,s.reason,s.error].filter(Boolean).join(' · ')||'Local processing'),s.duration_ms!=null&&txt(s.duration_ms+' ms','muted')),badge(s.status))):empty('No executions recorded. Send a customer message.')),d('page-grid',panel('Structured extraction','Validated order data',t?.extraction ? el('pre',{className:'json-view'},JSON.stringify(t.extraction,null,2)) : empty('This execution produced no structured order.')),panel('Evidence & runtime','Risk flags and provider details',t?.flags?.length?t.flags.map(badge):txt('No recorded risk flags','muted'),steps.some(x=>x.provider) && el('pre',{},JSON.stringify(steps.filter(x=>x.provider),null,2))))));}
function Handwriting({selected,nav}){const traces=useLoad('/traces',2000);const [mid,setMid]=useState(selected||''),[value,setValue]=useState(''),[pref,setPref]=useState(''),[question,setQuestion]=useState('');const ms=useLoad(mid?'/chat/messages/'+mid+'/status':null,2500);const t=(traces.data||[]).find(x=>x.message_id===mid),m=ms.data;useEffect(()=>{if(selected)setMid(selected)},[selected]);useEffect(()=>{if(t?.extraction)setValue(JSON.stringify(t.extraction,null,2));else setValue(JSON.stringify({intent:'create_order',language:'mixed',items:[]},null,2))},[t?.id]);
if (!m) return panel(null, null,
  mid && screenStatus(ms, 'Loading the selected message…'),
  workspaceEmpty('▨', 'Select a customer message', 'Open a conversation in Smart inbox and choose Review handwriting on a photo.',
    btn('Open Smart inbox', () => nav('inbox'), 'primary')),
  el('details', { className: 'advanced-lookup' }, el('summary', {}, 'Look up a message by ID'), field('Message ID', mid, setMid)));
return d('page-grid',d('toolbar',field('Message ID',mid,setMid),btn('Back to inbox',()=>nav('inbox',m?.customer_id),'ghost')),d('main-aside reversed',panel('Source attachment','Original customer image',m?.kind==='image'||m?.kind==='audio'?el(Media,{m}):m?d('quote-block',m.text):empty('Open a message from Smart inbox to review it.'),m&&d('stock-watch','Processing status',badge(m.status)),m&&d('quote-block',m.text||'No transcription yet.')),panel('Extraction & clarification','Review exact quantities and units',t?.extraction?.items?.length?table(['Source','Product','Quantity','Unit','Review'],t.extraction.items.map(x=>[x.source_text,x.item,x.quantity??'Unknown',x.unit??'Unknown',badge(x.quantity&&x.unit?'available':'clarification')])):empty('No verified extraction available.'),el('label',{className:'field'},'Correct structured extraction',el('textarea',{rows:12,value,onChange:e=>setValue(e.target.value)})),field('Optional learned preference SKU',pref,setPref),btn('Apply correction & revalidate',()=>action(()=>api('/extractions/'+mid+'/correct',{method:'POST',body:{extraction:JSON.parse(value),preference_sku:pref||null}}),traces.refresh),'primary',!m),field('One clarification question for customer',question,setQuestion),btn('Send question',()=>action(()=>api('/chat/conversations/'+m.customer_id+'/owner-message',{method:'POST',body:{text:question}})),'ghost',!m||!question))));}
const whatsappReasons = {
  invalid_number: 'Invalid phone number',
  opt_in_required: 'Opt-in required',
  opted_out: 'Recipient opted out',
  no_whatsapp: 'Number is not registered',
  whatsapp_unconfirmed: 'WhatsApp registration unconfirmed',
  check_failed: 'WhatsApp check failed',
  bridge_disconnected: 'WhatsApp disconnected',
  send_outcome_unknown: 'Delivery outcome needs review',
  delivery_failed: 'WhatsApp reported delivery failure',
};

const whatsappConnectionLabels = {
  loading: 'Checking connection', offline: 'Bridge offline', disconnected: 'Ready to pair',
  connecting: 'Connecting', pairing: 'Waiting for QR scan', connected: 'Connected',
  reconnecting: 'Reconnecting', disconnecting: 'Disconnecting', logged_out: 'Pairing expired',
};

function WhatsApp() {
  const connection = useLoad('/whatsapp/status', 1800);
  const batches = useLoad('/whatsapp/batches', 4000);
  const [numbers, setNumbers] = useState('');
  const [message, setMessage] = useState('');
  const [file, setFile] = useState(null);
  const [consent, setConsent] = useState(false);
  const [preview, setPreview] = useState(null);
  const [activeBatch, setActiveBatch] = useState('');
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const batchKey = useRef('');
  const batch = useLoad(activeBatch ? '/whatsapp/batches/' + activeBatch : null, 1800);
  const connectionStatus = connection.error ? 'offline' : connection.data?.state || 'loading';

  function edit(set, value) {
    set(value);
    setPreview(null);
    batchKey.current = '';
  }

  function batchForm() {
    const form = new FormData();
    form.append('numbers', numbers);
    form.append('permission_confirmed', String(consent));
    if (file) form.append('file', file);
    return form;
  }

  async function perform(task) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    try { await task(); } catch (error) { notify(error.message, true); }
    finally { busyRef.current = false; setBusy(false); }
  }

  function review() {
    return perform(async () => {
      setPreview(await api('/whatsapp/preview', { method: 'POST', body: batchForm() }));
    });
  }

  function startBatch() {
    return perform(async () => {
      batchKey.current ||= uid();
      const form = batchForm();
      form.append('request_id', batchKey.current);
      form.append('message', message);
      const result = await api('/whatsapp/batches', { method: 'POST', body: form });
      setActiveBatch(result.id);
      setPreview(null);
      await batches.refresh();
      notify('WhatsApp batch queued.');
    });
  }

  const recipients = batch.data?.recipients || [];
  const ready = preview?.recipients.filter(row => !row.reason).length || 0;
  const sendCount = recipients.filter(row => ['sent', 'delivered', 'read'].includes(row.status)).length;
  const skippedCount = recipients.filter(row => row.status === 'skipped').length;
  const reviewCount = recipients.filter(row => ['failed', 'unknown'].includes(row.status)).length;
  const pendingCount = recipients.length - sendCount - skippedCount - reviewCount;

  return d('whatsapp-layout',
    panel('WhatsApp connection', 'Pair the shop phone to send and receive messages.',
      d('toolbar', el('span', {
        className: 'badge ' + (connectionStatus === 'connected' ? 'green' : connectionStatus === 'offline' ? 'red' : 'amber'),
        role: 'status',
      }, whatsappConnectionLabels[connectionStatus] || connectionStatus),
        connection.data?.sender?.endsWith('@s.whatsapp.net') && txt('+' + connection.data.sender.split('@')[0]),
        ['disconnected', 'logged_out'].includes(connectionStatus) &&
          btn('Connect WhatsApp', () => perform(async () => {
            await api('/whatsapp/connect', { method: 'POST' });
            await connection.refresh();
          }), 'primary', busy),
        ['connected', 'pairing', 'connecting', 'reconnecting'].includes(connectionStatus) &&
          btn('Unlink WhatsApp', () => {
            if (window.confirm('Unlink the shop WhatsApp account from KiryanaOS?')) {
              void perform(async () => {
                await api('/whatsapp/unlink', { method: 'POST' });
                await connection.refresh();
              });
            }
          }, 'ghost', busy)),
      connection.error && d('alert red', connection.error),
      connection.data?.message && d('alert amber', connection.data.message),
      !connection.data?.qr && ['connecting', 'reconnecting'].includes(connectionStatus) &&
        el('p', { className: 'muted panel-loading', role: 'status' }, 'The pairing QR code will appear here.'),
      connection.data?.qr && d('whatsapp-qr',
        el('p', {}, 'On the shop phone, open WhatsApp, choose Linked devices, then Link a device. Scan this QR code.'),
        el('img', { src: connection.data.qr, alt: 'WhatsApp pairing QR code', width: 240, height: 240 }))),
    panel('Send WhatsApp messages', 'Send one message to each eligible number in your list.',
      el('fieldset', { className: 'whatsapp-fields', disabled: busy },
        el('label', { className: 'field' }, 'Phone numbers', el('textarea', {
          rows: 4, maxLength: 30000, value: numbers, placeholder: 'One number per line',
          onChange: event => edit(setNumbers, event.target.value),
        })),
        el('label', { className: 'field' }, 'Or upload CSV or Excel',
          el('input', { type: 'file', accept: '.csv,.xlsx',
            onChange: event => edit(setFile, event.target.files[0] || null) })),
        el('label', { className: 'field' }, 'Message', el('textarea', {
          rows: 4, maxLength: 3500, value: message, placeholder: 'Write the WhatsApp message',
          onChange: event => edit(setMessage, event.target.value),
        })),
        el('label', { className: 'whatsapp-consent' },
          el('input', { type: 'checkbox', checked: consent, onChange: event => edit(setConsent, event.target.checked) }),
          txt('I confirm the recipients on this list gave permission to receive this type of WhatsApp message.')),
        d('toolbar',
          btn('Preview recipients', review, 'ghost', !numbers.trim() && !file),
          btn('Start batch', startBatch, 'primary', !message.trim() || !ready || connectionStatus !== 'connected'))),
      preview && d('page-grid',
        d('alert green', `${ready} ready for WhatsApp lookup. ${preview.duplicates} ${preview.duplicates === 1 ? 'duplicate' : 'duplicates'} removed.`),
        table(['Phone', 'Status'], preview.recipients.map(row =>
          [row.phone, row.reason ? whatsappReasons[row.reason] : 'Ready to check WhatsApp'])))),
    panel('Batch results', 'Review each recipient delivery status.',
      (batches.data || []).length > 0 && el('label', { className: 'field' }, 'Batch', select(activeBatch, setActiveBatch,
        [{ value: '', label: 'Select a batch' }, ...batches.data.map(item => ({
          value: item.id, label: dt(item.created_at) + ' / ' + item.body.slice(0, 60),
        }))])),
      batches.error && d('alert red', batches.error),
      batch.error && d('alert red', batch.error),
      batch.data ? d('page-grid',
        d('toolbar', badge(pendingCount + ' pending'), badge(sendCount + ' sent'),
          badge(skippedCount + ' skipped'), badge(reviewCount + ' need review')),
        table(['Phone', 'Status', 'Details'], recipients.map(row => [
          row.phone, badge(row.status), whatsappReasons[row.reason] || '',
        ]))) : batch.loading || batches.loading ? el('p', { className: 'muted', role: 'status' }, 'Loading batches…')
        : empty(batches.data?.length ? 'Choose a batch to see its recipients.' : 'Results will appear after you start a batch.')));
}

const PAGES=[['overview','▦','Overview','Operations overview','Monitor orders, revenue and risk in real time.'],['whatsapp','◉','WhatsApp','WhatsApp','Connect a shop account and send messages to customer lists.'],['inbox','▤','Smart inbox','Smart inbox','WhatsApp-style conversations / Multimodal order understanding'],['orders','▣','Orders','Order revision','Track order versions, inventory movements and fulfilment.'],['decisions','◇','Decision center','Decision center','Human-in-the-loop decisions / Review before committing changes'],['inventory','▥','Inventory','Inventory & catalog','Manage live availability, daily prices, aliases and bulk rules.'],['customers','♙','Customers & credit','Customers & credit','Purchase history, preferences and outstanding balances.'],['exports','▧','Invoices & exports','Invoices & exports','Bilingual invoices, in-app confirmations and business exports.'],['traces','⌁','Intelligence trace','Intelligence trace','Inspect actual processing steps, evidence and model usage.'],['handwriting','▨','Handwriting review','Handwritten list review','Review unclear text and correct extracted order details.'],['packed','▣','Packed-order control','Packed-order control','Safe order changes / Explicit owner approval']];
function Login({ onLogin, health, initialMode }) {
  const [mode, setMode] = useState(initialMode);
  const [user, setUser] = useState('owner');
  const [password, setPassword] = useState('');
  const [phone, setPhone] = useState('');
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const owner = mode === 'owner';
  const customerDisabled = health.data?.demo_mode === false;
  useEffect(() => { setMode(initialMode); }, [initialMode]);
  async function submit(event) {
    event.preventDefault();
    if (busy || (!owner && customerDisabled)) return;
    setBusy(true);
    try {
      const result = await api(owner ? '/auth/owner/login' : '/auth/customer/session', {
        method: 'POST',
        body: owner ? { username: user.trim(), password } : { phone: phone.trim(), name: name.trim() },
      });
      onLogin(result);
    } catch (error) {
      notify(error.message, true);
    } finally {
      setBusy(false);
    }
  }

  return d('login-shell',
    d('login-brand', d('brand-mark', 'K'), el('h1', {}, 'KiryanaOS'),
      d('login-hero', el('h2', {}, 'Shop operations and customer orders'),
        el('p', {}, 'Manage inventory, orders, and customer credit from the owner dashboard.'))),
    d('login-main', el('form', { className: 'login-form', onSubmit: submit },
      el('h2', {}, owner ? 'Owner sign in' : 'Customer chat'),
      d('tabs', ...['owner', 'customer'].map(value => el('button', {
        className: 'btn tab ' + (mode === value ? 'active' : ''), key: value, type: 'button',
        'aria-pressed': mode === value, disabled: busy, onClick: () => setMode(value),
      }, value === 'owner' ? 'Store owner' : 'Customer chat'))),
      health.error && d('alert red', 'Backend unavailable. Retrying the connection…'),
      owner ? [
        el('label', { className: 'field', key: 'username' }, 'Username', el('input', {
          autoComplete: 'username', required: true, maxLength: 100, value: user,
          onChange: event => setUser(event.target.value),
        })),
        el('label', { className: 'field', key: 'password' }, 'Password', el('input', {
          autoComplete: 'current-password', type: 'password', required: true, value: password,
          onChange: event => setPassword(event.target.value),
        })),
      ] : [
        el('label', { className: 'field', key: 'phone' }, 'Mobile number', el('input', {
          type: 'tel', autoComplete: 'tel', placeholder: '03xxxxxxxxx', required: true,
          value: phone, onChange: event => setPhone(event.target.value),
        })),
        el('label', { className: 'field', key: 'name' }, 'Name (new customer)', el('input', {
          autoComplete: 'name', maxLength: 100, value: name, onChange: event => setName(event.target.value),
        })),
        d('alert amber', customerDisabled ? 'Customer demo sign-in is disabled.' : 'Use a practice phone number in the customer demo.'),
      ],
      el('button', { className: 'btn primary wide', type: 'submit', disabled: busy || (!owner && customerDisabled) },
        busy ? 'Signing in…' : 'Continue'))));
}

const views = {
  overview: Overview, whatsapp: WhatsApp, inbox: Inbox, orders: Orders, decisions: Decisions,
  inventory: Inventory, customers: Customers, exports: Exports, traces: Traces,
  handwriting: Handwriting, packed: Decisions,
};

function readRoute() {
  const [route, selected] = location.hash.slice(1).split('/');
  return { route: route || 'overview', selected: selected || '' };
}

function readSession() {
  try {
    const session = JSON.parse(sessionStorage.getItem('kiryana-session'));
    return session?.token && ['owner', 'customer'].includes(session.role) ? session : null;
  } catch {
    return null;
  }
}

function App() {
  const [session, setSession] = useState(readSession);
  const [{ route, selected }, setRoute] = useState(readRoute);
  const [toast, setToast] = useState(null);
  token = session?.token || '';
  notify = (text, error = false) => setToast({ text, error });
  const health = useLoad('/health', 5000);
  const store = health.data?.shop || 'KiryanaOS';
  const page = PAGES.find(view => view[0] === route) || PAGES[0];

  function clearSession() {
    sessionStorage.removeItem('kiryana-session');
    token = '';
    setSession(null);
  }
  function nav(target, id = '') {
    setRoute({ route: target, selected: id });
    location.hash = target + (id ? '/' + id : '');
  }
  function login(current) {
    sessionStorage.setItem('kiryana-session', JSON.stringify(current));
    setSession(current);
    if (current.role === 'customer') nav('chat');
    else if (!views[route]) nav('overview');
  }
  function logout() {
    void api('/auth/logout', { method: 'POST' }).catch(() => {});
    clearSession();
    nav(session.role === 'customer' ? 'chat' : 'overview');
  }

  useEffect(() => {
    const hashChanged = () => setRoute(readRoute());
    function sessionExpired() {
      if (!token) return;
      clearSession();
      setToast({ text: 'Your session expired. Sign in again to continue.', error: true });
    }
    window.addEventListener('hashchange', hashChanged);
    window.addEventListener('kiryana-session-expired', sessionExpired);
    return () => {
      window.removeEventListener('hashchange', hashChanged);
      window.removeEventListener('kiryana-session-expired', sessionExpired);
    };
  }, []);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 6500);
    return () => clearTimeout(timer);
  }, [toast]);
  useEffect(() => {
    document.title = (session?.role === 'owner' ? page[2] + ' | ' : '') + 'KiryanaOS';
  }, [session?.role, page]);

  let content;
  if (!session) {
    content = el(Login, { onLogin: login, health, initialMode: route === 'chat' ? 'customer' : 'owner' });
  } else if (session.role === 'customer') {
    content = d('customer-shell',
      el('header', { className: 'customer-top' }, d('brand-mark', 'K'), el('b', {}, 'KiryanaOS'),
        btn('Sign out', logout, 'ghost')),
      health.error && d('alert red', 'Backend unavailable. Reconnecting…'),
      el(Conversation, { cid: session.customer_id, shop: store }));
  } else {
    content = d('app-shell',
      el('aside', { className: 'sidebar' },
        d('brand', d('brand-mark', 'K'), d('', el('strong', {}, 'KiryanaOS'), d('brand-sub', 'Store operations'))),
        d('shop-selector', d('shop-avatar', store.slice(0, 2).toUpperCase()),
          d('', el('b', {}, store), d('brand-sub', 'Owner workspace'))),
        el('nav', { 'aria-label': 'Owner workspace' }, PAGES.map(([key, icon, label]) =>
          el('button', { type: 'button', key, className: 'nav-item ' + (page[0] === key ? 'active' : ''),
            onClick: () => nav(key), 'aria-current': page[0] === key ? 'page' : undefined,
            'aria-label': label, title: label },
          el('span', { className: 'nav-icon', 'aria-hidden': true }, icon), txt(label)))),
        d('side-bottom', d('online-dot', 'Local workspace'))),
      el('main', { className: 'workspace' },
        el('header', { className: 'topbar' },
          d('breadcrumb', el('b', {}, page[2])),
          el('label', { className: 'mobile-nav' }, el('span', {}, 'Workspace'),
            select(page[0], value => nav(value), PAGES.map(([value, , label]) => ({ value, label })), 'Workspace')),
          d('top-right',
            el('a', { href: '/#chat', target: '_blank', rel: 'noopener noreferrer' }, 'Customer chat'),
            badge(health.error ? 'offline' : health.loading ? 'connecting' : 'online'),
            btn('Sign out', logout, 'ghost'))),
        el('div', { className: 'workspace-content', 'data-page': page[0] },
          d('page-header', d('', el('h1', {}, page[3]), el('p', {}, page[4])),
            d('toolbar', health.data && d('provider-status',
              txt(health.data.groq_configured ? 'Groq configured' : 'Groq not configured'),
              txt(health.data.nvidia_configured ? 'Vision configured' : 'Vision not configured')),
            page[0] === 'overview' && el('a', { className: 'btn primary', href: '/#chat', target: '_blank',
              rel: 'noopener noreferrer' }, 'New order'))),
          health.error && d('alert red', 'Backend unavailable. Reconnecting…'),
          el(views[page[0]], { key: page[0], selected, nav, packed: page[0] === 'packed' }))));
  }

  return el(React.Fragment, null, content,
    toast && el('div', { className: 'toast ' + (toast.error ? 'toast-error' : ''),
      role: toast.error ? 'alert' : 'status' }, toast.text,
    el('button', { type: 'button', className: 'btn tiny', 'aria-label': 'Dismiss notification',
      onClick: () => setToast(null) }, '×')));
}
createRoot(document.getElementById('root')).render(el(App,{}));
