import { deepEqual, equal } from 'node:assert/strict';
import { test } from 'node:test';
import { deliverJob, phoneJid } from './delivery.js';

const sender = '923000000001@s.whatsapp.net';
const phone = '+923000000002';

function harness(lookup, send = async () => ({ key: { id: 'test-message' } })) {
  const calls = [];
  const job = { id: 'job-1', attempts: 1, body: 'Order update', phone };
  const connection = {
    onWhatsApp: lookup,
    async sendMessage(...args) {
      calls.push(['send', ...args]);
      return send(...args);
    },
  };
  const request = async (path, body) => {
    calls.push([path, body]);
    return { send: true };
  };
  const run = () => deliverJob({ job, connection, sender, connected: () => true, request });
  return { calls, job, run };
}

test('only a positive registration result for the exact number sends one message', async () => {
  const { calls, run } = harness(async number => [{ jid: phoneJid(number), exists: true }]);
  await run();
  deepEqual(calls.map(call => call[0]), ['jobs/job-1/begin', 'send', 'jobs/job-1/result']);
  equal(calls[1][1], phoneJid(phone));
  equal(calls[2][1].provider_id, 'test-message');
});

test('an unconfirmed or mismatched number stays unsent', async () => {
  for (const answer of [[], [{ jid: sender, exists: true }], [{ jid: phoneJid(phone), exists: false }]]) {
    const { calls, run } = harness(async () => answer);
    await run();
    equal(calls.length, 1);
    equal(calls[0][1].status, 'skipped');
  }
});

test('lookup failures can be retried before any send is attempted', async () => {
  const { calls, run } = harness(async () => { throw Error('test lookup failure'); });
  await run();
  equal(calls.length, 1);
  equal(calls[0][1].status, 'retry');
});

test('a send with an ambiguous outcome is never retried by the bridge', async () => {
  const { calls, run } = harness(async () => [{ jid: phoneJid(phone), exists: true }],
    async () => { throw Error('test send timeout'); });
  await run();
  equal(calls.filter(call => call[0] === 'send').length, 1);
  equal(calls.at(-1)[1].status, 'unknown');
});

test('replies use the known inbound address', async () => {
  const { calls, job, run } = harness(async () => { throw Error('lookup unnecessary'); });
  job.jid = '100000002@lid';
  await run();
  equal(calls[1][1], job.jid);
  equal(calls.at(-1)[1].status, 'sent');
});
