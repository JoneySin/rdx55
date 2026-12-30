// Uses group_ui_fixture.py with real browser layout and local data.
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
    await page.goto(base+'/dashboard');
    await page.waitForSelector('#results.mode-none > .file-card');
    assert.equal(await page.locator('#libraryCount').innerText(),
      (await page.locator('#results > *').count())+' items on this page');
    await page.evaluate(()=>{
      const grid=document.getElementById('results');
      const rows=grid._modeRows;
      const file=rows.find(f=>!f.group), group=rows.find(g=>g.group && g.group_type!=='series');
      paintMediaRows(grid,[...rows,{...file,file_id:'wide',name:'Film'.repeat(30),res:'2160p'.repeat(7)},
        {...group,key:'test',title:'Title'.repeat(38),chips:['720p','1080p','1440p','2160p','4K'].map(label=>({label,count:3}))}]);
    });
    for(const width of [960,1069,1280,1920]){
      await page.setViewportSize({width,height:850});
      for(const light of [true,false]){
        await page.evaluate(v=>document.documentElement.classList.toggle('light',v),light);
        const issues=await page.evaluate(()=>{
          const errors=[];
          const box=el=>el.getBoundingClientRect();
          const headers=Array.from(document.querySelectorAll('.library-columns span'),box);
          for(const card of document.querySelectorAll('#results > *')){
            const cells=['.fc-body,.grp-title-button','.row-details','.row-versions','.source-pill']
              .map(selector=>box(card.querySelector(selector)));
            cells.forEach((cell,i)=>{
              if(Math.abs(cell.x-headers[i].x)>2 || cell.right>headers[i].right+1)errors.push([card.className,i]);
            });
            if(card.scrollWidth>card.clientWidth+1)errors.push('overflow');
          }
          if(document.documentElement.scrollWidth>innerWidth)errors.push('page overflow');
          return errors;
        });
        assert.deepEqual(issues,[],width+' theme '+light);
      }
    }
    const group=page.locator('#results > .grp-card').first();
    await group.locator('.grp-textinfo').first().click();
    assert.ok(await group.locator('.grp-textadmin').first().isVisible());
    await group.locator('.grp-title-button').first().click();
    await group.locator('.grp-open-title').first().click();
    await page.click('#cddModeBtn');
    await page.click('#cddModeMenu [data-val=tg]');
    assert.ok(await page.locator('.library-columns').isHidden());
    await page.waitForSelector('#results.mode-tg .poster-box');
    await page.setViewportSize({width:390,height:800});
    assert.ok(await page.locator('.library-heading').isHidden());
    assert.deepEqual(errors,[]);
    console.log('Desktop text columns, long titles, themes, editing, group toggle and poster mode OK');
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
