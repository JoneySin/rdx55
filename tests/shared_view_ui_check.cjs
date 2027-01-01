const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
(async()=>{
 const opt={headless:true,args:['--no-sandbox','--disable-dev-shm-usage']};if(process.env.CHROMIUM_PATH)opt.executablePath=process.env.CHROMIUM_PATH;
 const browser=await chromium.launch(opt),context=await browser.newContext(),page=await context.newPage(),base=process.env.ALL2_UI_URL||'http://127.0.0.1:8765',errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 let postSearches=0;page.on('request',r=>{if(r.url().includes('/api/posts/search?'))postSearches++;});
 await page.route('**/*',r=>r.request().url().startsWith(base+'/')?r.continue():r.abort());
 await page.addInitScript(()=>{window.Telegram={WebApp:{expand(){},ready(){},initData:'fixture'}};});
 await page.goto(base+'/dashboard');await page.locator('.grp-card').first().waitFor();
 assert.equal((await page.locator('#cddColLabel').innerText()).trim(),'All');
 await page.locator('#cddColBtn').click();assert.equal((await page.locator('#cddColMenu [data-val=all]').innerText()).trim(),'All');
 await checkGrid('#results',1,4);
 await page.locator('#cddModeBtn').click();
 let modeCalls=0;
 page.on('request',r=>{if(/\/api\/(directory\/|actor\/)?search[?]/.test(r.url()))modeCalls++;});
 await page.locator('#cddModeMenu [data-val=tg]').click();
 await page.waitForTimeout(200);
 assert.equal(modeCalls,0);
 assert.equal(await page.evaluate(()=>localStorage.getItem('ff_view_mode')),'poster');
 async function checkGrid(selector,mobile,desktop){
   for(const width of [320,390,640,768,1024,1440]){
     await page.setViewportSize({width,height:800});
     const bar=await page.locator('.discovery .search-wrap').boundingBox();
     assert.equal(bar.height,48,selector+' search height at '+width);
     const state=await page.locator(selector).evaluate(grid=>({
       columns:getComputedStyle(grid).gridTemplateColumns.split(' ').length,
       overflow:document.documentElement.scrollWidth>innerWidth,
       gutter:grid.getBoundingClientRect().left,
     }));
     assert.equal(state.columns,width<768?mobile:desktop,selector+' at '+width);
     assert.equal(state.overflow,false,selector+' overflow at '+width);
     assert.ok(Math.abs(bar.x-state.gutter)<1,selector+' alignment at '+width);
     assert.ok(state.gutter<=16,selector+' gutter at '+width);
   }
 }
 await checkGrid('#results',1,4);
 await page.goto(base+'/posts');await page.locator('#post_grid_container .act-card').waitFor();
 assert.equal((await page.locator('#post_cat_lbl').innerText()).trim(),'All');
 assert.equal((await page.locator('#post_view_lbl').innerText()).trim(),'🖼️ Poster');
 assert.equal(await page.locator('#post_grid_container.grid-text-mode').count(),0);
 await checkGrid('#post_grid_container',1,4);
 await page.locator('#post_cat_lbl').click();
 await Promise.all([page.waitForResponse(r=>r.url().includes('/api/posts/search?')),page.locator('#post_cat_menu .cdd-item').filter({hasText:'Movies'}).click()]);
 await page.locator('#post_cat_lbl').click();
 await Promise.all([page.waitForResponse(r=>r.url().includes('/api/posts/search?')),page.locator('#post_cat_menu .cdd-item').filter({hasText:'All'}).click()]);
 assert.equal((await page.locator('#post_cat_lbl').innerText()).trim(),'All');
 const beforeMode=postSearches;
 await page.locator('#post_view_lbl').click();await page.locator('#post_view_menu .cdd-item').filter({hasText:'Text'}).click();
 assert.equal(await page.evaluate(()=>localStorage.getItem('ff_view_mode')),'text');
 await checkGrid('#post_grid_container',1,4);
 for(const mode of ['poster','text']){
   await page.evaluate(value=>{
     localStorage.setItem('ff_view_mode',value);
     window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));
   },mode);
   assert.equal(await page.locator('#post_grid_container.grid-text-mode').count(),mode==='text'?1:0);
 }
 assert.equal(postSearches,beforeMode,'post view toggle must not refetch results');
 await page.goto(base+'/actors');await page.locator('.act-text-card').waitFor();
 assert.equal((await page.locator('#dir_mode_lbl').innerText()).trim(),'📄 Text');
 const beforeDirectory=modeCalls;
 const original=await page.locator('.act-text-card').first().elementHandle();
 for(const mode of ['poster','text','poster','text']){
   await page.locator('#dir_mode_lbl').click();
   await page.locator('#dir_mode_menu [data-val='+mode+']').click();
   await page.locator(mode==='text'?'.act-text-card':'.act-card').first().waitFor();
   await checkGrid('#dir_grid_container',2,5);
 }
 assert.ok(await original.evaluate(el=>el.isConnected),'reuse current actor cards');
 assert.equal(modeCalls,beforeDirectory);
 await page.goto(base+'/actor/65ab12345678901234567890');
 assert.ok((await page.locator('#cddModeLabelActor').innerText()).includes('Text'));
 assert.equal((await page.locator('#cddColLabelActor').innerText()).trim(),'All');
 let actorCalls=0;
 await page.route('**/api/actor/search?*',async route=>{
   actorCalls++;
   if(actorCalls===1)return route.fulfill({status:503,json:{error:'Temporary failure'}});
   await new Promise(resolve=>setTimeout(resolve,150));
   const results=Array.from({length:5},(_,i)=>({file_id:'actor-'+i,name:'Video '+i,raw_collection:'primary',tg_thumb:'/brand-icon-32.png'}));
   return route.fulfill({json:{results,next_offset:actorCalls===2?'21':'',is_admin:true}});
 });
 const videos=page.locator('.actor-tab[data-tab=videos]');
 await videos.click();
 await page.locator('#actor_video_results').filter({hasText:'Please retry'}).waitFor();
 await page.locator('.actor-tab[data-tab=overview]').click();
 await videos.click();
 await page.waitForFunction(()=>actVideosLoaded&&!actRequest);
 await page.evaluate(()=>{actorPageNext();actorPageNext();});
 await page.waitForFunction(()=>!actRequest);
 assert.equal(await page.evaluate(()=>actCurPage),2);
 for(const mode of ['tg','none']){
   await page.locator('#cddModeBtnActor').click();
   await page.locator('#cddModeMenuActor [data-val='+mode+']').click();
   const grid=page.locator('#actor_video_results.mode-'+mode);
   await grid.locator('.file-card').first().waitFor();
   for(const width of [320,390,640,767,768,980,1024,1440]){
     await page.setViewportSize({width,height:800});
     const count=await grid.evaluate(el=>{
       const tops=Array.from(el.querySelectorAll(':scope > .file-card'),card=>card.offsetTop);
       return tops.filter(top=>top===tops[0]).length;
     });
     assert.equal(count,width<768?1:4,'profile videos '+mode+' at '+width);
   }
 }
 assert.equal(await page.evaluate(()=>actCurPage),2);
 assert.equal(actorCalls,3);
 await page.goto(base+'/miniapp');await page.locator('#results .fc').first().waitFor();
 assert.equal(await page.locator('#results .fc .ti').count()>0,true);
 assert.equal((await page.locator('#clCol').innerText()).trim(),'All');
 const beforeMini=modeCalls;
 await page.locator('#cbMode').click();await page.locator('#cmMode [data-val=tg]').click();
 await page.locator('#results .fc .pb').first().waitFor();
 assert.equal(await page.evaluate(()=>localStorage.getItem('ff_view_mode')),'poster');
 assert.equal(modeCalls,beforeMini);
 await page.goto(base+'/dashboard');await page.locator('#results .poster-box').first().waitFor();
 assert.ok((await page.locator('#cddModeLabel').innerText()).includes('Poster'));
 const other=await page.context().newPage();await other.goto(base+'/posts');
 await other.locator('#post_view_lbl').click();await other.locator('#post_view_menu .cdd-item').filter({hasText:'Text'}).click();
 await page.locator('#cddModeLabel').filter({hasText:'Text'}).waitFor();
 await page.locator('#results.mode-none').waitFor();await other.close();
 assert.deepEqual(errors,[]);await browser.close();console.log('Shared text/poster modes and All labels across dashboard, posts, profiles and miniapp OK');
})().catch(e=>{console.error(e);process.exit(1)});
