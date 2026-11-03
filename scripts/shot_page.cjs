#!/usr/bin/env node
/* 截一张网页：node scripts/shot_page.cjs <url> <out.png> ["可选：进入页面后执行的 JS"]
 * 需要先起一个带调试端口的 Edge（见 docs 或 README 的“浏览器自查”一节）。
 * 端口用环境变量 EDGE_PORT，默认 9227。
 */
const fs = require('fs');
const PORT = process.env.EDGE_PORT || '9227';
const BASE = 'http://127.0.0.1:' + PORT;

(async () => {
  const [url, out, js] = process.argv.slice(2);
  if (!url || !out) { console.error('用法: node scripts/shot_page.cjs <url> <out.png> ["js"]'); process.exit(2); }
  const created = await fetch(BASE + '/json/new?about:blank', { method: 'PUT' }).then(r => r.json());
  const ws = new WebSocket(created.webSocketDebuggerUrl);
  let id = 0; const pending = new Map(); const events = [];
  const send = (m, p) => new Promise((res, rej) => {
    const i = ++id; pending.set(i, { res, rej });
    ws.send(JSON.stringify({ id: i, method: m, params: p || {} }));
  });
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.id && pending.has(msg.id)) { const p = pending.get(msg.id); pending.delete(msg.id);
      msg.error ? p.rej(new Error(msg.error.message)) : p.res(msg.result); }
    else if (msg.method) events.push(msg.method);
  };
  await new Promise(r => (ws.onopen = r));
  await send('Network.enable');
  await send('Network.setCacheDisabled', { cacheDisabled: true });
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1400, height: 1000, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url });
  for (let i = 0; i < 80 && !events.includes('Page.loadEventFired'); i++) await new Promise(r => setTimeout(r, 100));
  await new Promise(r => setTimeout(r, 1500));
  if (js) {
    const r = await send('Runtime.evaluate', { expression: js, awaitPromise: true });
    console.log('js:', JSON.stringify(r.result && r.result.value));
    await new Promise(r => setTimeout(r, 800));
  }
  const png = await send('Page.captureScreenshot', { format: 'png' });
  fs.writeFileSync(out, Buffer.from(png.data, 'base64'));
  console.log('saved', out, fs.statSync(out).size);
  await send('Page.close').catch(() => {});
  ws.close();
})().catch(e => { console.error('ERR', e.message); process.exit(1); });
