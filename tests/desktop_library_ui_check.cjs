// Uses group_ui_fixture.py with the real dashboard search and pagination endpoints.
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');

(async()=>{
  const base = process.env.ALL2_UI_URL || 'http://127.0.0.1:8765';
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
  try {
    const page = await browser.newPage({reducedMotion:'reduce'});
    const errors = [];
    page.on('pageerror',e=>errors.push(e.message));
    await page.route('**/*', r=>r.request().url().startsWith(base+'/')?r.continue():r.abort());
    await page.addInitScript(()=>localStorage.setItem('ff_view_mode','text'));
    assert.ok((await page.request.post(base+'/fixture/seed_grid')).ok());
    await page.goto(base+'/dashboard');
    await page.waitForSelector('#results.mode-none > .file-card');
    assert.equal(await page.locator('.library-heading,#libraryCount,.library-columns').count(),0);

    const ids=()=>page.locator('#results > *').evaluateAll(cards=>cards.map(c=>c.dataset.fid||c.dataset.gk));
    async function checkGrid(width, count=24){
      await page.setViewportSize({width,height:850});
      const columns = width>=960 ? 4 : 1;
      const layout=await page.evaluate(()=>{
        const cards=[...document.querySelector('#results').children];
        const rows=new Map();
        for(const card of cards){
          const y=card.offsetTop; // Ignore transient hover and zoom transforms.
          rows.set(y,(rows.get(y)||0)+1);
        }
        return {lengths:[...rows.values()],overflow:cards.some(c=>c.scrollWidth>c.clientWidth+1)
          || document.documentElement.scrollWidth>innerWidth};
      });
      assert.equal(layout.overflow,false,'overflow at '+width);
      assert.deepEqual(layout.lengths,Array.from({length:Math.ceil(count/columns)},
        (_,i)=>Math.min(columns,count-i*columns)),'grid at '+width);
    }
    async function jump(button, number, count){
      await page.click('#'+button+'Btn');
      await page.waitForFunction(n=>!activeSearch && document.getElementById('pgInfo').textContent==='Page '+n, number);
      const keys=await ids();
      assert.equal(keys.length,count);
      return keys;
    }
    const first=await ids();
    for(const mode of ['none','tg']){
      await page.click('#cddModeBtn');
      await page.click('#cddModeMenu [data-val='+mode+']');
      await page.waitForSelector('#results.mode-'+mode);
      for(const width of [320,390,768,959,960,1069,1440,1920]) await checkGrid(width);
      assert.deepEqual(await ids(),first);
    }
    const second=await jump('n',2,24);
    await checkGrid(390);
    assert.deepEqual(await ids(),second);
    const last=await jump('n',3,1);
    assert.equal(await page.isDisabled('#nBtn'),true);
    assert.equal(new Set([...first,...second,...last]).size,49);
    assert.deepEqual(await jump('p',2,24),second);
    await checkGrid(1069);
    assert.deepEqual(await jump('p',1,24),first);
    await page.click('#cddModeBtn');
    await page.click('#cddModeMenu [data-val=none]');
    const group=page.locator('#results > .grp-card').first();
    await group.locator('.grp-textinfo').first().click();
    assert.ok(await group.locator('.grp-textadmin').first().isVisible());
    await group.locator('.grp-title-button').first().click();
    await group.locator('.grp-open-title').first().click();
    await page.evaluate(()=>{
      const grid=document.getElementById('results');
      const rows=grid._modeRows;
      const file=rows.find(f=>!f.group),group=rows.find(g=>g.group&&g.group_type!=='series');
      paintMediaRows(grid,[{...file,name:'Film'.repeat(30),res:'2160p'.repeat(7)},
        {...group,title:'Title'.repeat(38),chips:['720p','1080p','1440p','2160p','4K'].map(label=>({label,count:3}))}]);
    });
    for(const light of [true,false]){
      await page.evaluate(v=>document.documentElement.classList.toggle('light',v),light);
      for(const width of [320,960,1069,1920])await checkGrid(width,2);
    }
    await page.fill('#q','Voyage');
    await page.press('#q','Enter');
    await page.waitForFunction(()=>!activeSearch && document.querySelectorAll('#results > .file-card').length===24);
    const found=await ids();
    await checkGrid(390);
    const remaining=await jump('n',2,20);
    assert.equal(new Set([...found,...remaining]).size,44);
    assert.equal(await page.isDisabled('#nBtn'),true);
    assert.deepEqual(errors,[]);
    console.log('Shared responsive grid, text/poster, 24+24+1, search 24+20, back/next, themes and long titles OK');
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
