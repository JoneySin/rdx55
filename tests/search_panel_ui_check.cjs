const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
(async()=>{
 const options={headless:true,args:['--no-sandbox','--disable-dev-shm-usage']};
 if(process.env.CHROMIUM_PATH)options.executablePath=process.env.CHROMIUM_PATH;
 const browser=await chromium.launch(options),page=await browser.newPage();
 const base=process.env.ALL2_UI_URL||'http://127.0.0.1:8765',errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',r=>r.request().url().startsWith(base+'/')?r.continue():r.abort());
 await page.goto(base+'/dashboard');await page.locator('#results .grp-card').first().waitFor();
 const panel=page.locator('.home-search-panel');
 const appearance=()=>panel.evaluate(el=>{const s=getComputedStyle(el);return [s.backgroundColor,s.borderColor,s.borderWidth,s.borderRadius,s.boxShadow];});
 const dark=await appearance();assert.equal(dark[2],'1px');assert.equal(dark[3],'12px');
 for(const width of [320,390,767,768,959,960,1024,1080,1440,1920]){
   await page.setViewportSize({width,height:800});
   assert.equal(await page.locator('.desk-nav').isVisible(),width>=960);
   const bounds=await panel.boundingBox();assert.ok(bounds.x>=0&&bounds.x+bounds.width<=width);
   for(const selector of ['#qWrap','#cddGfWrap','#cddColWrap','#cddModeWrap']){
     const el=panel.locator(selector);assert.equal(await el.count(),1);
     const rect=await el.boundingBox();assert.ok(rect.x>=bounds.x&&rect.x+rect.width<=bounds.x+bounds.width,selector+' horizontal overflow');
     assert.ok(rect.y>=bounds.y&&rect.y+rect.height<=bounds.y+bounds.height,selector+' vertical overflow');
   }
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'page overflow '+width);
   for(const theme of ['dark','light']){
     await page.evaluate(t=>document.documentElement.classList.toggle('light',t==='light'),theme);
     await page.locator('#q').focus();
     await page.waitForTimeout(200);
     const focus=await page.locator('#qWrap').evaluate(el=>({outer:getComputedStyle(el).boxShadow, outline:getComputedStyle(el.querySelector('input')).outlineStyle, inner:getComputedStyle(el.querySelector('input')).boxShadow}));
     assert.notEqual(focus.outer,'none',theme+' outer focus ring at '+width);
     assert.equal(focus.inner,'none',theme+' redundant inner ring at '+width);
     assert.equal(focus.outline,'none',theme+' extra input outline at '+width);
     await page.locator('#cddColBtn').focus();
   }
   await page.evaluate(()=>document.documentElement.classList.remove('light'));
   const q=await page.locator('#qWrap').boundingBox(),gf=await page.locator('#cddGfWrap').boundingBox();
   const col=await page.locator('#cddColWrap').boundingBox(),mode=await page.locator('#cddModeWrap').boundingBox();
   if(width>=960){
     for(const r of [gf,col,mode])assert.ok(Math.abs(q.y-r.y)<1,'inline desktop filter at '+width);
     assert.ok(q.width>gf.width && q.x+q.width<=gf.x && gf.x+gf.width<=col.x && col.x+col.width<=mode.x,'desktop order and spacing');
   }else if(width>=768){
     for(const r of [gf,col,mode])assert.ok(r.y>=q.y+q.height-1,'filter below search at '+width);
     assert.ok(Math.abs(gf.y-col.y)<1&&Math.abs(col.y-mode.y)<1,'filters share a row at '+width);
     assert.ok(gf.x+gf.width<=col.x+1&&col.x+col.width<=mode.x+1,'filter order at '+width);
     assert.ok(Math.abs(gf.width-col.width)<1&&Math.abs(col.width-mode.width)<1,'equal filter widths at '+width);
     assert.ok(Math.abs(q.width-(mode.x+mode.width-q.x))<1,'full-width search at '+width);
   }else{
     assert.ok(Math.abs((q.y+q.height/2)-(gf.y+gf.height/2))<1,'mobile group filter stays alongside search at '+width);
     assert.ok(col.y>=q.y+q.height-1&&Math.abs(col.y-mode.y)<1,'mobile secondary filters stay below at '+width);
   }
   for(const type of ['Gf','Col','Mode']){
     await page.locator('#cdd'+type+'Btn').click();
     const menu=page.locator('#cdd'+type+'Menu');assert.equal(await menu.isVisible(),true);
     const rect=await menu.boundingBox();assert.ok(rect.x>=0&&rect.x+rect.width<=width,'menu overflow '+type+' '+width);
     await page.locator('#cdd'+type+'Btn').click();
   }
 }
 await page.setViewportSize({width:1100,height:800});
 assert.equal(await page.locator('.desk-nav [aria-current=page]').getAttribute('href'),'/dashboard');
 assert.deepEqual(await page.locator('.desk-nav a').evaluateAll(els=>els.map(el=>el.pathname)),
   ['/dashboard','/posts','/playlists','/actors','/stats','/admin/failed-files','/admin/recycle','/profile']);

 await page.locator('#cddColBtn').focus();await page.keyboard.press('Enter');
 assert.equal(await page.locator('#cddColBtn').getAttribute('aria-expanded'),'true');
 await page.keyboard.press('Tab');assert.equal(await page.locator('#cddColMenu [data-val=all]').evaluate(e=>document.activeElement===e),true);
 await Promise.all([page.waitForResponse(r=>r.url().includes('/api/search?')&&r.url().includes('col=all')),page.keyboard.press('Enter')]);
 assert.equal(await page.locator('#cddColBtn').getAttribute('aria-expanded'),'false');
 assert.equal(await page.locator('#cddColBtn').evaluate(e=>document.activeElement===e),true);
 await page.keyboard.press('Enter');await page.keyboard.press('Escape');
 assert.equal(await page.locator('#cddColMenu').isHidden(),true);
 assert.equal(await page.locator('#cddColBtn').evaluate(e=>document.activeElement===e),true);
 await page.locator('#cddColBtn').click();
 await Promise.all([page.waitForResponse(r=>r.url().includes('/api/search?')&&r.url().includes('col=cloud')),page.locator('#cddColMenu [data-val=cloud]').click()]);
 assert.equal(await page.locator('#cddColLabel').innerText(),'🔵 Cloud');
 await page.locator('#cddColBtn').click();
 await Promise.all([page.waitForResponse(r=>r.url().includes('/api/search?')&&r.url().includes('col=all')),page.locator('#cddColMenu [data-val=all]').click()]);
 await page.locator('#cddModeBtn').click();
 let modeCalls=0;
 page.on('request',r=>{if(r.url().includes('/api/search?'))modeCalls++;});
 await page.locator('#cddModeMenu [data-val=none]').click();
 await page.waitForTimeout(200);
 assert.equal(modeCalls,0);
 assert.equal(await page.locator('#cddModeLabel').innerText(),'📄 Text');
 await page.locator('#cddGfBtn').click();
 await Promise.all([page.waitForResponse(r=>r.url().includes('/api/search?')&&r.url().includes('gf=single')),page.locator('#cddGfMenu [data-val=single]').click()]);
 await page.locator('#results > .file-card').first().waitFor();
 await page.locator('#q').fill('Aurora');
 await page.waitForResponse(r=>r.url().includes('/api/search?')&&r.url().includes('q=Aurora'));
 await page.locator('#results .file-card').first().waitFor();
 await page.locator('.theme-btn:not(.sel-fab)').click();
 const light=await appearance();assert.notEqual(light[0],dark[0]);assert.notEqual(light[1],dark[1]);
 await page.goto(base+'/posts');
 const post=await page.locator('.search-box').evaluate(el=>{const s=getComputedStyle(el);return [s.backgroundColor,s.borderColor,s.borderWidth,s.borderRadius,s.boxShadow];});
 assert.equal(post[0],'rgba(0, 0, 0, 0)');
 await page.goto(base+'/actors');
 const actor=await page.locator('.search-box').evaluate(el=>{const s=getComputedStyle(el);return [s.backgroundColor,s.borderColor,s.borderWidth,s.borderRadius,s.boxShadow];});
 assert.deepEqual(actor,post);

 const styles=async locator=>locator.evaluate(el=>{
   const s=getComputedStyle(el);return ['backgroundColor','color','borderColor','borderWidth','borderRadius','padding','fontSize','fontWeight','fontFamily','boxShadow'].map(k=>s[k]);
 });
 for(const theme of ['dark','light']){
   await page.goto(base+'/dashboard');await page.evaluate(t=>document.documentElement.classList.toggle('light',t==='light'),theme);
   await page.mouse.move(0,0);await page.waitForTimeout(650);
   const homeWrap=await styles(page.locator('#cddColWrap'));
   const homeMenu=await styles(page.locator('#cddColMenu'));
   const homeItem=await styles(page.locator('#cddColMenu [data-val=cloud]'));
   assert.equal(homeWrap[4],'8px');
   for(const [path,menu] of [['/posts','#post_cat_menu'],['/actors','#dir_cat_menu']]){
     await page.goto(base+path);await page.evaluate(t=>document.documentElement.classList.toggle('light',t==='light'),theme);
     await page.mouse.move(0,0);await page.waitForTimeout(650);
     assert.equal((await styles(page.locator(menu).locator('..')))[4],'20px');
     assert.equal((await styles(page.locator('.catalog-search .search-wrap')))[4],'24px');
     assert.equal(await page.locator('.catalog-head h1').innerText(),path==='/actors'?'Actors':'Posts');
     assert.equal(await page.locator('.catalog-actions a').count(),path==='/actors'?1:2);
     assert.deepEqual(await styles(page.locator(menu)),homeMenu,theme+' '+path+' menu');
     assert.deepEqual(await styles(page.locator(menu+' .cdd-item').nth(1)),homeItem,theme+' '+path+' option');
   }
 }
 const baseline=new Map();
 for(const path of ['/dashboard','/actors','/posts','/playlists']){
   await page.goto(base+path);
   for(const width of [320,390,768,959,960,1536,1920]){
     await page.setViewportSize({width,height:800});
     const bar=page.locator('.search-box').first();
     const rect=await bar.boundingBox();
     const field=await bar.locator('.search-wrap').boundingBox();
     if(path==='/dashboard')baseline.set(width,rect);
     const home=baseline.get(width);
     const label=path+' '+width;
     if(width>=960){
       assert.equal(rect.x,16,label+" left gutter");
       assert.equal(width-rect.x-rect.width,16,label+" right gutter");
       assert.equal(await page.locator(".topbar").evaluate(el=>getComputedStyle(el).paddingLeft),"16px",label+" header");
     }
     if(width>=960){
       for(const key of path==='/posts'||path==='/actors'?['x','width']:['x','width','height'])assert.ok(Math.abs(rect[key]-home[key])<1,label+' '+key+' '+rect[key]+' vs '+home[key]);
       if(path!=='/dashboard'){
         const grid=await page.locator('.dir-grid,#plGrid').boundingBox();
         if(grid)assert.ok(Math.abs(grid.width-home.width)<1,label+' grid');
       }
     }
     for(const control of await bar.locator('.cdd-wrap,.s-row-2>button').all()){
       const r=await control.boundingBox();
       assert.ok(r.x>=rect.x && r.x+r.width<=rect.x+rect.width+1,label+' overflow');
       if(width>=960)assert.ok(Math.abs(field.y+field.height/2-r.y-r.height/2)<1,label+' inline');
     }
   }
 }
 assert.deepEqual(errors,[]);await browser.close();console.log('Home search panel: shared style, themes, filters and responsive menus OK');
})().catch(e=>{console.error(e);process.exit(1)});
