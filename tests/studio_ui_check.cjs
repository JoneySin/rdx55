// Run against group_ui_fixture.py with Playwright.
const assert = require('node:assert/strict');
const {chromium} = require('playwright-core');
const base = process.env.ALL2_UI_URL || 'http://127.0.0.1:8765';

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH, args:['--no-sandbox']});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', r => r.request().url().startsWith(base + '/') ? r.continue() : r.abort());
    await page.goto(base + '/dashboard');
    await page.locator('#selFab').waitFor();
    for(const width of [768,960,980,1200,1366]){
      await page.setViewportSize({width,height:800});
      const nav=page.locator('.studio-nav');
      const box=await nav.boundingBox(), actions=await page.locator('.topbar-right').boundingBox();
      assert.ok(box.x+box.width<=actions.x && actions.x+actions.width<=width,'dashboard at '+width);
      assert.equal(await nav.locator('a:visible').count(),8);
      for(const link of await nav.locator('a').all())await link.click({trial:true,timeout:2000});
    }
    for (const [path, id] of [['actors','dir'], ['posts','post']]) {
      let calls = 0;
      await page.route('**/api/' + (id === 'dir' ? 'directory' : 'posts') + '/search?*', async route => {
        calls++;
        const start = new URL(route.request().url()).searchParams.get('offset');
        await route.fulfill({json:{html:'<div>Offset ' + start + '</div>',has_next:start === '0'}});
      });
      await page.goto(base + '/' + path);
      const prefix = '#' + id + '_';
      const trigger = page.locator('[aria-controls="' + id + '_cat_menu"]');
      await trigger.press('ArrowDown');
      await page.locator(prefix + 'cat_menu .selected').press('Escape');
      assert.equal(await trigger.getAttribute('aria-expanded'), 'false');
      const links = page.locator('.studio-nav a');
      const readLinks = nodes => nodes.map(a => [a.textContent.trim(), a.pathname]);
      assert.equal(await links.count(),8);
      assert.deepEqual(await links.evaluateAll(readLinks), await page.locator('.sb-nav a').evaluateAll(readLinks));
      assert.equal(await page.locator('.studio-nav [aria-current=page]').getAttribute('href'),'/'+path);
      for (const width of [320,390,767,768,820,959,960,980,1000,1024,1199,1200,1280,1440]) {
        await page.setViewportSize({width,height:800});
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        assert.equal(await page.locator('.studio-nav [aria-current=page]').isVisible(),width >= 768);
        if(width<768)continue;
        const fits=await links.evaluateAll(nodes=>{
          const rect=selector=>document.querySelector(selector).getBoundingClientRect();
          let left=rect('.topbar .logo').right;
          return nodes.every(a=>{
            const r=a.getBoundingClientRect();
            const ok=r.width>=32 && r.left>=left && r.right<=rect('.topbar-right').left && r.top>=0 && r.bottom<=rect('.topbar').bottom;
            left=r.right;
            return ok;
          });
        });
        assert.ok(fits,'header overlap at '+width);
      }
      assert.equal(calls,0);
      const input = page.locator(prefix + 'q');
      await input.fill('studio');
      await input.press('Enter');
      await input.press('Enter');
      await page.locator(prefix + 'nBtn').click();
      await page.getByText('Offset 20').waitFor();
      assert.equal(calls,2);
      await page.reload();
      await page.getByText('Offset 20').waitFor();
      assert.equal(await input.inputValue(),'studio');
      assert.equal(calls,3);
    }
    assert.deepEqual(errors,[]);
    console.log('Studio layout, keyboard filters, duplicate suppression and pagination restore OK');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
