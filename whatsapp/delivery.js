export function phoneJid(number) {
  return number.slice(1) + '@s.whatsapp.net';
}

export function normalizeJid(value) {
  const match = /^(\d+)(?::\d+)?@(s\.whatsapp\.net|lid)$/.exec(value ?? '');
  return match ? match[1] + '@' + match[2] : null;
}

export async function deliverJob({ job, connection, sender, connected, request }) {
  const attempt = job.attempts;
  const result = (status, reason, provider_id) =>
    request(`jobs/${job.id}/result`, { sender, attempt, status, reason, provider_id });
  let jid = job.jid;
  if (!jid) {
    let matches;
    try {
      matches = await connection.onWhatsApp(job.phone);
    } catch {
      return result('retry', 'check_failed');
    }
    if (!connected()) return result('retry', 'bridge_disconnected');
    if (!Array.isArray(matches)) return result('retry', 'check_failed');
    const expected = phoneJid(job.phone);
    const match = matches.find(entry => normalizeJid(entry.jid) === expected);
    if (match?.exists !== true) {
      return result('skipped', match?.exists === false ? 'no_whatsapp' : 'whatsapp_unconfirmed');
    }
    jid = expected;
  }
  if (!connected()) return result('retry', 'bridge_disconnected');
  const reservation = await request(`jobs/${job.id}/begin`, { sender, attempt, jid });
  if (!reservation.send) return;
  // The server treats a reserved send as ambiguous if this worker is interrupted.
  if (!connected()) return result('unknown', 'send_outcome_unknown');
  let sent;
  try {
    sent = await connection.sendMessage(jid, { text: job.body });
  } catch {
    return result('unknown', 'send_outcome_unknown');
  }
  if (!sent?.key?.id) return result('unknown', 'send_outcome_unknown');
  return result('sent', undefined, sent.key.id);
}
