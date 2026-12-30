// Browser integration check for the shared slide-in navigation menu.
// Start tests/group_ui_fixture.py first; set CHROMIUM_PATH and NODE_PATH as needed.
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');

(async () => {
  const base = process.env.ALL2_UI_URL || 'http://127.0.0.1:8765';
  const options = {headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage']};
  if (process.env.CHROMIUM_PATH) options.executablePath = process.env.CHROMIUM_PATH;
  const browser = await chromium.launch(options);
  try {
    const page = await browser.newPage({hasTouch:true});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', route => route.request().url().startsWith(base + '/') ? route.continue() : route.abort());
    const expected = [
      ['/dashboard', 'Home'], ['/posts', 'Posts'], ['/playlists', 'Playlists'],
      ['/actors', 'Actors'], ['/stats', 'Database Stats'],
      ['/admin/failed-files', 'Failed Files'], ['/admin/recycle', 'Recycle Bin'], ['/profile', 'Profile Settings'],
    ];
    for (const [path, width] of [['/dashboard', 320], ['/playlists', 390], ['/posts', 820]]) {
      await page.setViewportSize({width, height: 700});
      await page.goto(base + path, {waitUntil: 'domcontentloaded'});
      const menu = page.locator('#sidebar'), button = page.locator('#navEdge');
      assert.equal(await button.getAttribute('aria-expanded'), 'false');
      assert.equal(await button.getAttribute('aria-label'), 'Open navigation menu');
      assert.equal(await menu.getAttribute('aria-hidden'), 'true');
      assert.equal(await menu.evaluate(el => el.inert), true);
      // Observe the actual transition even if the test runner pauses mid-click.
      await menu.evaluate(el => el.addEventListener('transitionrun', event => {
        if(event.target===el && event.propertyName==='transform')el.dataset.slideStarted='yes';
      }));
      await button.click();
      assert.equal(await button.getAttribute('aria-expanded'), 'true');
      assert.equal(await button.getAttribute('aria-label'), 'Close navigation menu');
      assert.equal(await menu.getAttribute('aria-hidden'), 'false');
      assert.equal(await menu.evaluate(el => el.inert), false);
      assert.equal(await page.evaluate(() => document.activeElement.getAttribute('href')), '/dashboard');
      assert.equal(await page.evaluate(() => document.body.style.overflow), 'hidden');
      await page.waitForSelector('#sidebar[data-slide-started=yes]', {timeout:3000});
      await page.waitForTimeout(700);
      const rect = await menu.boundingBox();
      assert.ok(Math.abs(rect.x) < 1 && Math.abs(rect.y) < 1, 'menu starts at top');
      assert.ok(Math.abs(rect.width - Math.min(width*.74,268)) < 1, 'menu leaves backdrop accessible');
      assert.equal(await page.locator('.sb-link').count(), expected.length);
      const logout = page.locator('.sb-logout');
      assert.equal(await logout.getAttribute('href'), '/logout');
      for (const theme of ['dark', 'light']) {
        await page.evaluate(t => document.documentElement.classList.toggle('light', t === 'light'), theme);
        const colors = await logout.evaluate(el => ({background: getComputedStyle(el).backgroundColor, color: getComputedStyle(el).color}));
        assert.deepEqual(colors, {background: 'rgb(236, 0, 22)', color: 'rgb(255, 255, 255)'}, `${theme} sign out colors`);
      }
      await logout.hover();
      await page.waitForTimeout(220);
      assert.equal(await logout.evaluate(el => getComputedStyle(el).backgroundColor), 'rgb(207, 0, 23)', 'sign out hover color');
      await page.mouse.move(1, 1);
      await page.evaluate(() => document.documentElement.classList.remove('light'));
      for (const [href, label] of expected) {
        const item = page.locator(`.sb-link[href="${href}"]`);
        const icon = item.locator('.sb-icon');
        assert.equal(await icon.locator('path').count(), 1);
        assert.deepEqual(await item.evaluate(el=>[getComputedStyle(el,'::after').content,getComputedStyle(el).borderBottomWidth]),['none','0px']);
        assert.equal(await icon.getAttribute('aria-hidden'), 'true');
        assert.equal(await icon.isVisible(), true, `${label} icon is visible`);
        const iconBox = await icon.boundingBox(), labelBox = await item.locator('.sb-label').boundingBox();
        assert.ok(iconBox.x + iconBox.width <= labelBox.x, 'icon precedes its label');
        assert.equal(await item.locator('.sb-label').textContent(), label);
      }
      await page.keyboard.press('Shift+Tab');
      assert.equal(await page.evaluate(() => document.activeElement.id), 'navEdge', 'backward from first link goes to toggle');
      await page.keyboard.press('Tab');
      assert.equal(await page.evaluate(() => document.activeElement.getAttribute('href')), '/dashboard', 'forward from toggle goes to first link');
      await page.keyboard.press('Tab');
      assert.equal(await page.evaluate(() => document.activeElement.getAttribute('href')), '/posts', 'forward through links');
      await page.locator('.sb-logout').focus();
      await page.keyboard.press('Tab');
      assert.equal(await page.evaluate(() => document.activeElement.id), 'navEdge', 'focus wraps forward');
      await page.keyboard.press('Shift+Tab');
      assert.equal(await page.evaluate(() => document.activeElement.className), 'sb-logout', 'focus wraps backward');
      await page.keyboard.press('Escape');
      assert.equal(await button.getAttribute('aria-expanded'), 'false');
      assert.equal(await menu.getAttribute('aria-hidden'), 'true');
      assert.equal(await menu.evaluate(el => el.inert), true);
      assert.equal(await page.evaluate(() => document.activeElement.id), 'navEdge', 'focus returns to toggle');
      assert.equal(await page.evaluate(() => document.body.style.overflow), '');
      await button.click();
      await button.click();
      assert.equal(await button.getAttribute('aria-expanded'), 'false', 'toggle closes menu');
    }
    await page.setViewportSize({width:390,height:780});
    await page.goto(base+'/dashboard');
    assert.equal(await page.locator('#hamBtn').count(),0);
    const cdp=await page.context().newCDPSession(page);
    async function swipe(x,y,dx,dy){
      for(let i=0;i<=8;i++){
        await cdp.send('Input.dispatchTouchEvent',{type:i?'touchMove':'touchStart',touchPoints:[{x:x+dx*i/8,y:y+dy*i/8}]});
      }
      await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
      await page.waitForTimeout(320);
    }
    const opened=()=>page.locator('#navEdge').getAttribute('aria-expanded');
    await page.locator('#cddModeBtn').click();
    await page.locator('#cddModeMenu [data-val=none]').click();
    await page.waitForFunction(()=>pMode==='none' && !activeSearch && document.querySelector('.grp-textinfo'));
    const title=page.locator('.grp-title-button:visible').first();
    await title.scrollIntoViewIfNeeded();
    await page.waitForTimeout(700);
    const box=await title.boundingBox();
    await swipe(box.x+box.width*.55,box.y+box.height/2,120,8);
    assert.equal(await opened(),'true','horizontal swipe on a title opens navigation');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'sidebar');
    assert.equal(await title.getAttribute('aria-expanded'),'false');
    await swipe(240,300,-135,0);
    assert.equal(await opened(),'false');
    await swipe(35,450,6,-120);assert.equal(await opened(),'false');
    await swipe(35,450,22,0);assert.equal(await opened(),'false');
    await swipe(35,450,215,0);assert.equal(await opened(),'true');
    await swipe(250,450,-180,0);assert.equal(await opened(),'false');
    await page.locator('#navEdge').tap();
    await swipe(250,600,-150,36);
    assert.equal(await opened(),'false','diagonal swipe below drawer closes it');
    for(const moves of [[],[[176,550]]]){
      await page.locator('#navEdge').tap();
      await page.evaluate(moves=>{
        const shade=document.querySelector('.nav-shade');
        function send(type,x,y){
          const touch=new Touch({identifier:1,target:shade,clientX:x,clientY:y});
          shade.dispatchEvent(new TouchEvent(type,{bubbles:true,cancelable:false,
            touches:type==='touchend'?[]:[touch],changedTouches:[touch]}));
        }
        send('touchstart',250,540);
        for(const pos of moves)send('touchmove',...pos);
        send('touchend',61,577);
      },moves);
      assert.equal(await opened(),'false','fast or non-cancelable swipe closes drawer');
    }
    await page.locator('#navEdge').tap();
    await page.touchscreen.tap(370,220);assert.equal(await opened(),'false');
    await page.setViewportSize({width: 320, height: 360});
    await page.goto(base + '/dashboard', {waitUntil: 'domcontentloaded'});
    await page.locator('#navEdge').click();
    await page.waitForTimeout(700);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.equal(await page.locator('.sb-nav').evaluate(el => el.scrollHeight > el.clientHeight), true, 'short viewport scrolls navigation');
    const logoutBox = await page.locator('.sb-logout').boundingBox();
    assert.ok(logoutBox.y + logoutBox.height <= 360, 'sign out remains visible');
    await page.locator('.sb-link[href="/posts"]').click();
    await page.waitForURL(base + '/posts');
    const desktop=await browser.newPage({viewport:{width:1280,height:800}});
    await desktop.route('**/*',r=>r.request().url().startsWith(base+'/')?r.continue():r.abort());
    await desktop.goto(base+'/dashboard');
    await desktop.setViewportSize({width:390,height:800});
    await desktop.locator('#navEdge').click();
    await desktop.setViewportSize({width:960,height:800});
    await desktop.waitForSelector('#navEdge[aria-expanded=false]',{state:'attached',timeout:3000});
    assert.notEqual(await desktop.evaluate(()=>document.body.style.overflow),'hidden');
    for(const width of [960,1024,1250,1380,1536,1920]){
      await desktop.setViewportSize({width,height:800});
      assert.ok(await desktop.locator('#navEdge').isHidden());
      assert.deepEqual(await desktop.locator('.desk-nav a').evaluateAll(links=>links.map(a=>[a.pathname,a.textContent.trim()])),expected);
      assert.ok(await desktop.evaluate(()=>{
        const items=[...document.querySelectorAll('.topbar .logo,.desk-nav a,.topbar-right')].map(el=>el.getBoundingClientRect());
        return items.every((r,i)=>r.width && r.right<=innerWidth && (!i || r.left>=items[i-1].right));
      }),'navigation fits '+width);
    }
    await desktop.locator('.desk-nav a[href="/profile"]').click();
    await desktop.locator('.scard a[href="/logout"]').waitFor({timeout:5000});
    assert.equal(await desktop.locator('.desk-nav [aria-current]').getAttribute('href'),'/profile');
    await desktop.close();
    await page.emulateMedia({reducedMotion: 'reduce'});
    await page.goto(base + '/dashboard', {waitUntil: 'domcontentloaded'});
    await page.locator('#navEdge').click();
    assert.equal(await page.locator('#sidebar').evaluate(el => getComputedStyle(el).transitionDuration), '0s');
    assert.equal(await page.locator('.sb-link').first().evaluate(el => getComputedStyle(el).opacity), '1');
    assert.deepEqual(errors, []);
    console.log('Slide-in menu: animation, icon, keyboard, mobile/desktop and reduced motion passed');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
