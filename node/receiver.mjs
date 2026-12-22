// Receives TradingView alerts, checks them and prints the order. It does not trade.
//
// Run:  WEBHOOK_SECRET=... node receiver.mjs [port] [host]
// TRADINGVIEW_ONLY=1 also refuses every address that is not TradingView's. Leave it off behind a proxy.
import { createHash, timingSafeEqual } from 'node:crypto';
import { appendFileSync, existsSync, readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { pathToFileURL } from 'node:url';

const SENDERS = ['52.89.214.238', '34.212.75.30', '54.218.53.128', '52.32.178.7']; // TradingView's help page, 23 December 2026
const MAX_BODY = 4096; // bytes, an alert needs about 200
const TYPES = ['buy', 'sell', 'buyclose', 'sellclose'];
const NUMBERS = ['price', 'sl', 'tp', 'sl_points', 'tp_points'];

// Your code goes here. TradingView already has its answer, so this may take its time.
export function handle(order) {
  console.log('order', JSON.stringify(order));
}

const refuse = (status, reason) => { throw Object.assign(new Error(reason), { status }); };
const digest = (text) => createHash('sha256').update(text).digest(); // same length, as timingSafeEqual needs

// Returns the order in this message or throws an error with a status. The secret is checked before anything else is used.
export function readAlert(body, secret) {
  let msg;
  try { msg = JSON.parse(body); } catch { refuse(400, 'this is not valid JSON'); }
  if (typeof msg?.secret !== 'string' || !timingSafeEqual(digest(msg.secret), digest(secret))) refuse(401, 'wrong secret');
  const order = {};
  for (const name of ['key', 'type', 'symbol', 'id' in msg ? 'id' : 'time']) {
    if (typeof msg[name] !== 'string' || !msg[name] || msg[name].length > 64) refuse(400, name + ' is missing or is not a short text');
    order[name] = msg[name];
  }
  if (!TYPES.includes(order.type)) refuse(400, 'type must be one of ' + TYPES.join(', '));
  for (const name of NUMBERS.filter((n) => n in msg)) {
    const quoted = typeof msg[name] === 'string' && /^\d+(\.\d+)?$/.test(msg[name]); // placeholders often stand in quotes
    const value = quoted ? Number(msg[name]) : msg[name];
    if (typeof value !== 'number' || !(value > 0 && value < 1e12)) refuse(400, name + ' is not a positive number');
    order[name] = value;
  }
  return order;
}

export function serve({ port, host = '127.0.0.1', secret, onlyTradingView = false, memory = 'seen_alerts.txt', work = handle }) {
  // The accepted alerts, one per line in a file, so that a restart does not forget them.
  const seen = new Set(existsSync(memory) ? readFileSync(memory, 'utf8').split('\n') : []);
  const isNew = (order) => {
    const mark = JSON.stringify([order.key, order.type, order.symbol, order.id ?? order.time]);
    if (seen.has(mark)) return false;
    appendFileSync(memory, mark + '\n', { flush: true }); // saved first: what cannot be saved is not traded
    seen.add(mark);
    return true;
  };
  let jobs = Promise.resolve(); // one order after the other

  return createServer({ requestTimeout: 5000 }, async (req, res) => {
    const answer = (status, text) => {
      console.error(new Date().toISOString(), req.socket.remoteAddress, status, text);
      res.writeHead(status, { 'Content-Type': 'text/plain', Connection: 'close' }).end(text);
    };
    try {
      if (req.method !== 'POST') refuse(405, 'only POST is allowed');
      if (onlyTradingView && !SENDERS.includes(req.socket.remoteAddress.replace('::ffff:', ''))) refuse(403, "this is not one of TradingView's addresses");
      if (!(Number(req.headers['content-length'] ?? NaN) <= MAX_BODY)) refuse(413, 'the message is too long or gives no length');
      const parts = [];
      for await (const part of req) parts.push(part);
      const order = readAlert(Buffer.concat(parts).toString(), secret);
      if (!isNew(order)) return answer(200, 'seen before, ignored');
      answer(200, 'accepted'); // this leaves at once, the work starts after it
      jobs = jobs.then(() => work(order)).catch((e) => console.error('failed', JSON.stringify(order), e)); // the next order still runs
    } catch (e) {
      answer(e.status ?? 500, e.status ? e.message : 'the receiver has a problem');
      if (!e.status) console.error(e);
    }
  }).listen(port, host);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { WEBHOOK_SECRET: secret = '', TRADINGVIEW_ONLY } = process.env;
  if (secret.length < 16) {
    console.error('Set WEBHOOK_SECRET to a random text of 16 characters or more.');
    process.exit(1);
  }
  serve({ port: Number(process.argv[2] ?? 8080), host: process.argv[3], secret, onlyTradingView: TRADINGVIEW_ONLY === '1' });
}
