const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
(async()=>{
 const opts={headless:true,args:['--no-sandbox','--disable-dev-shm-usage']};
 if(process.env.CHROMIUM_PATH)opts.executablePath=process.env.CHROMIUM_PATH;
 const browser=await chromium.launch(opts),page=await browser.newPage();
 const base=process.env.ALL2_UI_URL||'http://127.0.0.1:8765',errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',r=>{
   const url=r.request().url();
   if(url.startsWith(base+'/api/db_stats')) return r.fulfill({json:{used:'0 MB',percent:0}});
   return url.startsWith(base+'/') ? r.continue() : r.abort();
 });
 try {
   for(const width of [320,768,960,1536]){
     await page.setViewportSize({width,height:900});
     await page.goto(base+'/stats');
     const card=page.locator('#saved-group-stats');
     await card.scrollIntoViewIfNeeded();
     await page.waitForFunction(()=>performance.now()>1600 && document.querySelector('#saved-group-total')?.textContent.trim()==='2' &&
       document.querySelector('#saved-quality-count')?.textContent.trim()==='1' &&
       document.querySelector('#saved-series-count')?.textContent.trim()==='1');
     assert.match(await card.innerText(),/Saved Groups · Total/i);
     assert.match(await card.innerText(),/Quality Groups/);
     assert.match(await card.innerText(),/Series Groups/);
     const grids=await page.locator('.collection-grid').evaluateAll(grids=>grids.map(grid=>
       [...grid.children].map(card=>[card.offsetLeft,card.offsetWidth,getComputedStyle(card).getPropertyValue('--tone')])));
     assert.equal(grids.length,3);
     assert.equal(grids[2].length,4);
     if(width>=960){
       const pageBox=await page.locator('.stats-page').evaluate(el=>el.getBoundingClientRect().width);
       assert.equal(pageBox,width);
       assert.equal(grids[2][0][0],16);
       assert.deepEqual(grids[2].map(r=>r.slice(0,2)),grids[0].map(r=>r.slice(0,2)));
     }
     assert.equal(grids[1].length,4);
     assert.deepEqual(grids[1],grids[0]);
     assert.equal(await card.locator('.meter span').evaluate(el=>el.style.width),'50%');
     assert.equal(await page.locator('.community-grid .meter').count(),4);
     const box=await card.boundingBox();
     assert.ok(box.x>=0 && box.x+box.width<=width,`card overflow at ${width}`);
     for(const id of ['saved-group-total','saved-quality-count','saved-series-count']){
       const item=await page.locator('#'+id).boundingBox();
       assert.ok(item.x>=box.x && item.x+item.width<=box.x+box.width,`${id} overflow at ${width}`);
     }
     assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
     await page.locator('.theme-btn').click();
     assert.equal((await page.locator('#saved-series-count').innerText()).trim(),'1');
   }
   assert.deepEqual(errors,[]);
   console.log('Database stats: saved quality and series counts, responsive card and themes OK');
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
