const {randomUUID} = require('node:crypto');
const AxeBuilder = require('@axe-core/playwright').default;
const {devices} = require('playwright');

module.exports = browser => {
  const sessions = new Map();
  const pending = new Map();
  const MAX_SESSIONS = 4;

  async function command(input) {
    const commandStarted = performance.now();
    if (!/^[0-9a-f-]{36}$/.test(input.session || '')) throw new Error('Invalid testing session');
    if (input.action === 'requests') {
      return {requests: [...pending.values()].filter(item => item.session === input.session)
        .map(({id, url, method, body, content_type, cookie, user_agent}) => ({id, url, method, body, content_type, cookie, user_agent})).slice(0, 32)};
    }
    if (input.action === 'fulfill') {
      const item = pending.get(input.request_id);
      if (!item || item.session !== input.session) throw new Error('Unknown request');
      pending.delete(item.id);
      item.resolve(input.response);
      return {accepted: true};
    }
    let session = sessions.get(input.session);
    if (input.action === 'close') {
      for (const item of pending.values()) {
        if (item.session === input.session) { pending.delete(item.id); item.resolve(null); }
      }
      if (session) { sessions.delete(input.session); await session.context.close(); }
      return {closed: true};
    }
    if (input.action === 'open') {
      if (session || sessions.size >= MAX_SESSIONS) throw new Error('Testing session limit');
      const origin = new URL(input.url).origin;
      if (origin !== 'http://127.0.0.1:8080' && (!input.live || !origin.startsWith('https://'))) throw new Error('Invalid origin');
      const mobile = input.viewport === 'mobile';
      const context = await browser.newContext({...(mobile ? devices['Pixel 7'] : {}),viewport: {width: mobile ? 390 : 1280, height: mobile ? 844 : 800},
        isMobile: mobile, hasTouch: mobile, acceptDownloads: false, serviceWorkers: 'block'});
      session = {context, console: [], network: [], droppedConsole:0, droppedNetwork:0, busy: false, origin, mobile, blocked: new WeakMap()};
      sessions.set(input.session, session);
      await context.route('**/*', async route => {
        const request = route.request();
        const url = new URL(request.url());
        const deny = reason => {session.blocked.set(request,reason);return route.abort();};
        if (url.origin !== origin || (input.live && request.method() !== 'GET') ||
            (!input.live && !input.mutations && !['GET','HEAD'].includes(request.method()))) return deny('outside_authorized_scope');
        if (pending.size >= 64) return deny('request_budget');
        const id = randomUUID();
        const response = await new Promise(resolve => {
          const data = request.postDataBuffer();
          if (data && data.length > 8192) {resolve(null); return;}
          pending.set(id, {id, session: input.session, url: request.url(), method: request.method(),
            body: data ? data.toString('base64') : '',
            content_type: (request.headers()['content-type'] || '').slice(0,128),
            user_agent: (request.headers()['user-agent'] || '').slice(0,300),
            cookie: (request.headers()['cookie'] || '').slice(0,2048),resolve});
          setTimeout(() => { const item = pending.get(id); if (item) {pending.delete(id); item.resolve(null);} }, 10000);
        });
        if (!response) return deny('relay_refused_or_unavailable');
        return route.fulfill({status: response.status, headers: response.headers,
          body: Buffer.from(response.body, 'base64')});
      });
      await context.routeWebSocket('**/*', socket => socket.close());
      const page = await context.newPage();
      context.on('page', extra => {if (extra !== page) void extra.close();});
      page.on('dialog', dialog => dialog.dismiss());
      const retain = (kind, item, limit) => {
        if(session[kind].length<limit)session[kind].push(item);
        else session[kind==='console'?'droppedConsole':'droppedNetwork']++;
      };
      page.on('console', message => retain('console',{type:message.type(),text:message.text().slice(0,500)},40));
      page.on('pageerror', error => retain('console',{type:'pageerror',text:String(error).slice(0,500)},40));
      page.on('response', response => retain('network',{url:response.url().slice(0,512),method:response.request().method(),status:response.status()},64));
      page.on('requestfailed', request => retain('network',{url:request.url().slice(0,512),method:request.method(),error:request.failure()?.errorText,blocked_reason:session.blocked.get(request)},64));
      page.setDefaultTimeout(3000);
      session.page = page;
      try { await page.goto(input.url, {waitUntil:'domcontentloaded',timeout:20000}); }
      catch (failure) { session.openError = String(failure).slice(0,500); }
    }
    if (!session || session.busy || !session.page) throw new Error('Testing session is unavailable');
    session.busy = true;
    const started = commandStarted;
    let error = input.action === 'open' ? session.openError || null : null;
    let assertion = null;
    try {
      const page = session.page;
      if (input.action === 'step') {
        const step = input.step;
        const locator = page.getByRole(step.role, {name:step.name,exact:true});
        try {
          if (step.action === 'click') {
            if (session.mobile) await locator.tap(); else await locator.click();
          }
          else if (step.action === 'fill') await locator.fill(step.value);
          else if (step.action === 'press') {
            if (!['Enter','Tab','Escape','Space'].includes(step.value)) throw new Error('Unsupported key');
            if(step.name) await locator.focus();
            await page.keyboard.press(step.value);
          } else if (step.action !== 'assert') throw new Error('Unsupported action');
          if (step.assertion === 'text_visible') {
            await page.getByText(step.expected,{exact:false}).first().waitFor({state:'visible'});
            assertion = true;
          } else if (step.assertion === 'path_equals') {
            await page.waitForURL(url => url.pathname === step.expected,{timeout:3000});
            assertion = true;
          } else if (step.assertion === 'control_visible') {
            await page.getByRole(step.role,{name:step.expected,exact:true}).waitFor({state:'visible'});
            assertion = true;
          }
          else throw new Error('Unsupported assertion');
        } catch (failure) { error = String(failure).slice(0,500); assertion = false; }
      } else if (input.action !== 'open' && input.action !== 'observe') throw new Error('Invalid action');
      const image = await page.screenshot({type:'png',scale:'css',timeout:4000});
      if (image.length > 1048576) throw new Error('Screenshot limit');
      const aria = await page.locator('body').ariaSnapshot({timeout:3000});
      const dom = aria.slice(0,6000);
      let accessibility;
      try {
        // Scan this authorized page without axe's extra aggregation tab. All
        // application-created extra tabs remain blocked by the context policy.
        const scan = await new AxeBuilder({page}).setLegacyMode().analyze();
        accessibility = {status:'collected',total_violations:scan.violations.length,violations:scan.violations.slice(0,20).map(item => ({id:item.id,impact:item.impact,description:item.description,total_nodes:item.nodes.length,nodes:item.nodes.slice(0,5).map(node=>({target:node.target,summary:node.failureSummary}))})),incomplete:scan.incomplete.length};
      } catch (failure) { accessibility = {status:'unavailable',reason:String(failure).slice(0,500)}; }
      const limits = {aria_truncated:aria.length>6000,console_dropped:session.droppedConsole,network_dropped:session.droppedNetwork};
      session.droppedConsole=0;session.droppedNetwork=0;
      return {contract:'private-testing-browser/v1',session:input.session,image:image.toString('base64'),limits,
        width:page.viewportSize().width,height:page.viewportSize().height,dom,accessibility,
        console:session.console.splice(0),network:session.network.splice(0),assertion,error,duration_ms:Math.round(performance.now()-started),
        path:new URL(page.url()).pathname};
    } finally { session.busy = false; }
  }
  return {command};
};
