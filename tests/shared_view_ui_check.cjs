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
 await page.locator('#cddModeBtn').click();
 let modeCalls=0;
 page.on('request',r=>{if(/\/api\/(directory\/|actor\/)?search[?]/.test(r.url()))modeCalls++;});
 await page.locator('#cddModeMenu [data-val=tg]').click();
 await page.waitForTimeout(200);
 assert.equal(modeCalls,0);
 assert.equal(await page.evaluate(()=>localStorage.getItem('ff_view_mode')),'poster');
 await page.goto(base+'/posts');await page.locator('#post_grid_container .act-card').waitFor();
 assert.equal((await page.locator('#post_cat_lbl').innerText()).trim(),'All');
 assert.equal((await page.locator('#post_view_lbl').innerText()).trim(),'🖼️ Poster');
 assert.equal(await page.locator('#post_grid_container.grid-text-mode').count(),0);
 await page.locator('#post_cat_lbl').click();
 await Promise.all([page.waitForResponse(r=>r.url().includes('/api/posts/search?')),page.locator('#post_cat_menu .cdd-item').filter({hasText:'Movies'}).click()]);
 await page.locator('#post_cat_lbl').click();
 await Promise.all([page.waitForResponse(r=>r.url().includes('/api/posts/search?')),page.locator('#post_cat_menu .cdd-item').filter({hasText:'All'}).click()]);
 assert.equal((await page.locator('#post_cat_lbl').innerText()).trim(),'All');
 const beforeMode=postSearches;
 await page.locator('#post_view_lbl').click();await page.locator('#post_view_menu .cdd-item').filter({hasText:'Text'}).click();
 assert.equal(await page.evaluate(()=>localStorage.getItem('ff_view_mode')),'text');
 async function checkGrid(selector,mobile,desktop){
   for(const [width,expected] of [[360,mobile],[959,mobile],[960,desktop],[1280,desktop]]){
     await page.setViewportSize({width,height:800});
     const columns=await page.locator(selector).evaluate(el=>getComputedStyle(el).gridTemplateColumns.split(' ').length);
     assert.equal(columns,expected,selector+' at '+width);
   }
 }
 await checkGrid('#post_grid_container',1,4);
 async function checkMode(selector,mode,mobile,desktop){
   const grid=page.locator(selector);
   assert.equal(await grid.locator('.poster-wrap').first().isVisible(),mode==='poster');
   assert.ok(await grid.locator('.card-body').first().isVisible());
   assert.ok(await grid.evaluate(el=>el.classList.contains('scroll-entries')));
   await checkGrid(selector,mobile,desktop);
 }
 for(const mode of ['poster','text']){
   await page.locator('#post_grid_container .act-card').first().waitFor();
   await page.evaluate(value=>{
     localStorage.setItem('ff_view_mode',value);
     window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));
   },mode);
   await checkMode('#post_grid_container',mode,1,4);
   assert.equal(await page.locator('#post_grid_container.grid-text-mode').count(),mode==='text'?1:0);
 }
 assert.equal(postSearches,beforeMode,'post view toggle must not refetch results');
 await page.goto(base+'/actors');await page.locator('.act-card').waitFor();
 assert.equal((await page.locator('#dir_mode_lbl').innerText()).trim(),'📄 Text');
 await checkGrid('#dir_grid_container',2,5);
 assert.equal(await page.locator('#dir_grid_container img[src]').count(),0);
 async function checkActorScroll(){
   const grid=page.locator('#dir_grid_container');
   await grid.evaluate(el=>{
     el.dataset.entered='';
     el.addEventListener('animationstart',e=>{
       if(e.animationName==='libraryEnter' && e.target.matches('.entry-top,.entry-bottom'))el.dataset.entered='yes';
     });
     el.insertAdjacentHTML('afterend','<div id="scrollSpacer" style="height:200vh"></div>');
     document.getElementById('scrollSpacer').scrollIntoView({block:'end',behavior:'instant'});
   });
   await page.waitForFunction(()=>document.querySelector('#dir_grid_container').getBoundingClientRect().bottom<0,null,{timeout:3000});
   await page.waitForTimeout(150);
   await page.evaluate(()=>document.querySelector('#dir_grid_container').scrollIntoView({block:'center',behavior:'instant'}));
   await page.waitForSelector('#dir_grid_container[data-entered=yes]',{timeout:3000});
   await page.evaluate(()=>document.getElementById('scrollSpacer').remove());
 }
 await checkActorScroll();
 const beforeDirectory=modeCalls;
 const original=await page.locator('.act-card').first().elementHandle();
 for(const mode of ['poster','text','poster','text']){
   await page.locator('#dir_mode_lbl').click();
   await page.locator('#dir_mode_menu [data-val='+mode+']').click();
   await checkMode('#dir_grid_container',mode,2,5);
   assert.ok(await original.evaluate(el=>el.isConnected));
   if(mode==='poster')await checkActorScroll();
 }
 assert.ok(await original.evaluate(el=>el.isConnected),'reuse current actor cards');
 assert.equal(modeCalls,beforeDirectory);
 await page.goto(base+'/actor/65ab12345678901234567890');
 assert.ok((await page.locator('#cddModeLabelActor').innerText()).includes('Text'));
 assert.equal((await page.locator('#cddColLabelActor').innerText()).trim(),'All');
 let actorCalls=0;
 await page.route('**/api/actor/search?*',async route=>{
   actorCalls++;
   if(actorCalls<=2)return route.fulfill({status:503,json:{error:'Temporary failure'}});
   await new Promise(resolve=>setTimeout(resolve,150));
   return route.fulfill({json:{results:[],next_offset:actorCalls===3?'21':'',is_admin:true}});
 });
 const videos=page.locator('.actor-tab[data-tab=videos]');
 await videos.click();
 await page.locator('#actor_video_results').filter({hasText:'Please retry'}).waitFor();
 await page.locator('#actor_video_results button').click();
 await page.waitForFunction(()=>!actRequest);
 assert.equal(actorCalls,2);
 await page.locator('.actor-tab[data-tab=overview]').click();
 await videos.click();
 await page.waitForFunction(()=>actVideosLoaded&&!actRequest);
 await page.evaluate(()=>{actorPageNext();actorPageNext();});
 await page.waitForFunction(()=>!actRequest);
 assert.equal(await page.evaluate(()=>actCurPage),2);
 for(const mode of ['tg','none']){
   await page.locator('#cddModeBtnActor').click();
   await page.locator('#cddModeMenuActor [data-val='+mode+']').click();
 }
 assert.equal(await page.evaluate(()=>actCurPage),2);
 assert.equal(actorCalls,4);
 for(const [width, count] of [[375,1],[1200,4]]){
   await page.setViewportSize({width,height:850});
   const columns=await page.locator('#actor_video_results').evaluate(el=>getComputedStyle(el).gridTemplateColumns.split(' ').length);
   assert.equal(columns,count);
 }
 for(const [kind,value,param] of [['Gf','single','gf'],['Col','cloud','col']]){
   const trigger=page.locator('#cdd'+kind+'BtnActor');
   await trigger.press('Enter');
   const selected=page.locator('#cdd'+kind+'MenuActor [data-val='+value+']');
   const [request]=await Promise.all([
     page.waitForRequest(r=>r.url().includes('/api/actor/search?')&&new URL(r.url()).searchParams.get(param)===value),
     selected.press('Enter')
   ]);
   await page.waitForFunction(()=>!actRequest);
   assert.equal(new URL(request.url()).searchParams.get('offset'),'0');
   assert.equal(await trigger.getAttribute('aria-expanded'),'false');
   assert.ok(await trigger.evaluate(el=>el===document.activeElement));
   assert.ok(await selected.evaluate(el=>el.classList.contains('selected')));
 }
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
