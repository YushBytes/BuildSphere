const http = require('node:http');
const {chromium} = require('playwright');

// This process and the application share one disposable, credential-free gVisor
// boundary. Neither its screenshots nor application responses are trusted code.
(async () => {
  const browser = await chromium.launch({headless: true, args: ['--disable-dev-shm-usage', '--disable-gpu']});
  const testing = require('./testing.cjs')(browser);
  http.createServer(async (req, res) => {
    try {
      let body = '';
      for await (const chunk of req) {body += chunk; if (body.length > 1600000) throw new Error('Request limit');}
      if (req.method !== 'POST') throw new Error('Invalid method');
      const result = await testing.command(JSON.parse(body));
      res.setHeader('Content-Type','application/json');
      res.end(JSON.stringify(result));
    } catch {res.writeHead(422).end('{}');}
  }).listen(8082,'127.0.0.1');
  const context = await browser.newContext({acceptDownloads: false, serviceWorkers: 'block'});
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    return url.origin === 'http://127.0.0.1:8080' ? route.continue() : route.abort();
  });
  await context.routeWebSocket('**/*', socket => socket.close());
  const page = await context.newPage();
  page.on('dialog', dialog => dialog.dismiss());
  context.on('page', extra => { if (extra !== page) void extra.close(); });
  page.setDefaultTimeout(3000);
  let busy = false;
  http.createServer(async (req, res) => {
    res.setHeader('Content-Type', 'application/json');
    if (req.method !== 'POST' || req.url !== '/' || busy) { res.writeHead(409).end('{}'); return; }
    busy = true;
    try {
      let body = '';
      for await (const chunk of req) { body += chunk; if (body.length > 8192) throw new Error('Input limit'); }
      const input = JSON.parse(body);
      if (!['view', 'navigate', 'click', 'type', 'key', 'reload'].includes(input.action)) throw new Error('Invalid action');
      if (input.width !== undefined) {
        if (![390, 768, 1280].includes(input.width)) throw new Error('Invalid viewport');
        await page.setViewportSize({width: input.width, height: 720});
      }
      if (input.action === 'navigate' || page.url() === 'about:blank') {
        if (typeof input.path !== 'string' || !/^\/[A-Za-z0-9_./~?=&%-]{0,255}$/.test(input.path) || input.path.startsWith('//')) throw new Error('Invalid path');
        const url = new URL(input.path, 'http://127.0.0.1:8080');
        if (url.origin !== 'http://127.0.0.1:8080') throw new Error('Invalid origin');
        await page.goto(url.href, {waitUntil: 'domcontentloaded'});
      }
      if (input.action === 'click') {
        const size = page.viewportSize();
        if (!Number.isFinite(input.x) || !Number.isFinite(input.y) || input.x < 0 || input.y < 0 || input.x >= size.width || input.y >= size.height) throw new Error('Invalid coordinates');
        await page.mouse.click(input.x, input.y);
      }
      if (input.action === 'type') {
        if (typeof input.text !== 'string' || input.text.length > 1000) throw new Error('Invalid text');
        await page.keyboard.insertText(input.text);
      }
      if (input.action === 'key') {
        if (!['Tab', 'Shift+Tab', 'Enter', 'Escape', 'Backspace', 'ArrowDown', 'ArrowUp', 'Space'].includes(input.key)) throw new Error('Invalid key');
        await page.keyboard.press(input.key);
      }
      if (input.action === 'reload') await page.reload({waitUntil: 'domcontentloaded'});
      await page.waitForTimeout(100);
      const png = await page.screenshot({type: 'png', timeout: 3000});
      if (png.length > 1048576) throw new Error('Frame limit');
      const text = (await page.locator('body').innerText()).slice(0, 4096);
      res.end(JSON.stringify({image: png.toString('base64'), text, path: new URL(page.url()).pathname, width: page.viewportSize().width, height: 720}));
    } catch (error) {
      console.error('Isolated browser action:', String(error).slice(0, 400));
      res.writeHead(422).end(JSON.stringify({error: 'Browser action failed or exceeded its budget'}));
    }
    finally { busy = false; }
  }).listen(8081, '127.0.0.1');
})().catch(error => { console.error('Isolated browser startup:', String(error).slice(0, 400)); process.exit(1); });
