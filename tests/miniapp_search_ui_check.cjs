// Run against group_ui_fixture.py. Telegram and search responses are local mocks.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');

(async () => {
  const base = process.env.ALL2_UI_URL || 'http://127.0.0.1:8765';
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH || undefined,
    args: ['--no-sandbox', '--disable-dev-shm-usage']
  });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', err => errors.push(err.message));
    await page.addInitScript(() => {
      Object.defineProperty(window, 'sessionStorage', {get(){throw new DOMException('Blocked', 'SecurityError');}});
      window.Telegram = { WebApp: { MainButton: { hide() {} }, expand() {}, ready() {}, initData: 'mock' } };
    });
    let calls = 0, nextProblem;
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== base) return route.abort();
      if (url.pathname !== '/api/search') return route.continue();
      if (url.searchParams.get('q') === 'offline') return route.abort();
      if (nextProblem && url.searchParams.get('offset') !== '0') {
        if (nextProblem === 'error') return route.fulfill({status: 503});
        return route.fulfill({json: {results: [], next_offset: ''}});
      }
      const id = String(++calls);
      return route.fulfill({ json: {
        results: [{ file_id: id, name: 'Film '+id, source_col: 'primary', size: '3 MB' }],
        next_offset: calls * 21
      }});
    });
    await page.goto(base + '/miniapp');
    await page.click('#nBtn');
    await page.waitForFunction(() => curPage === 2 && curOff === 21 && !activeSearch);
    assert.equal(calls, 2);
    await page.click('#pBtn');
    await page.waitForFunction(() => curPage === 1 && curOff === 0 && !activeSearch);
    for (nextProblem of ['empty', 'error']) {
      await page.click('#nBtn');
      await page.waitForFunction(() => curPage === 2 && !activeSearch);
      assert.equal(await page.locator('#pBtn').isVisible(), true);
      assert.equal(await page.locator('#nBtn').isDisabled(), true);
      assert.equal(await page.locator('.mini-retry').count(), nextProblem === 'error' ? 1 : 0);
      await page.click('#pBtn');
      await page.waitForFunction(() => curPage === 1 && curOff === 0 && !activeSearch && miniPage);
    }
    nextProblem = null;
    await page.evaluate(async () => {
      for (let i = 0; i < 20; i++) {
        Q1('#q').value = 'demo'+i;
        await doSearch(0);
      }
    });
    assert.deepEqual(await page.evaluate(() => Object.keys(miniMediaFiles)), [String(calls)]);
    await page.evaluate(async () => {
      Q1('#q').value = 'offline';
      await doSearch(0);
    });
    await page.waitForTimeout(300);
    assert.equal(await page.locator('#qWrap.loading').count(), 0);
    assert.equal(await page.evaluate(() => Object.keys(miniMediaFiles).length), 0);
    // Simulate a slow request without relying on a timer racing the keyboard.
    await page.evaluate(() => {
      const original = window.fetch;
      window.fetch = (url, init) => {
        if (!String(url).includes('q=slow')) return original(url, init);
        window.oldSignal = init.signal;
        return new Promise(resolve => {
          window.finishSlow = () => resolve(new Response(JSON.stringify({
            results: [{file_id: 'old', name: 'Old'}], next_offset: 21
          })));
        });
      };
      Q1('#q').value = 'slow';
      window.pendingSlow = doSearch(0);
    });
    const aborted = await page.evaluate(async () => {
      Q1('#q').value = 'latest';
      Q1('#q').dispatchEvent(new Event('input'));
      finishSlow();
      await pendingSlow;
      return [oldSignal.aborted, !!miniMediaFiles.old, Q1('#pgBox').style.display];
    });
    assert.deepEqual(aborted, [true, false, 'none']);
    await page.waitForFunction(() => !activeSearch && Object.keys(miniMediaFiles).length === 1);
    await page.goto(base + '/dashboard');
    await page.waitForFunction(() => !activeSearch && document.querySelector('#results .file-card'));
    const urls = await page.evaluate(() => [...document.querySelectorAll('script[src], link[rel=stylesheet]')]
      .map(el => el.src || el.href).filter(url => url.includes('/assets/library-')));
    assert.equal(urls.length, 2);
    for (const url of urls) {
      const response = await page.request.get(url);
      assert.equal(response.status(), 200);
      assert.match(response.headers()['cache-control'], /immutable/);
    }
    assert.deepEqual(errors, []);
    console.log('Mini App navigation, search cleanup, offline recovery and asset caching OK');
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
