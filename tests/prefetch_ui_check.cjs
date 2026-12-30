const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
(async()=>{
 const opt={headless:true,args:['--no-sandbox','--disable-dev-shm-usage']};if(process.env.CHROMIUM_PATH)opt.executablePath=process.env.CHROMIUM_PATH;
 const browser=await chromium.launch(opt),page=await browser.newPage(),base=process.env.ALL2_UI_URL||'http://127.0.0.1:8765';
 let count=0,errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',r=>{
   if(!r.request().url().startsWith(base+'/'))return r.abort();
   const u=new URL(r.request().url());
   if(u.pathname==='/api/search'&&u.searchParams.get('gf')==='single'&&u.searchParams.get('offset')!=='0'){
     count++;if(count===1)return r.fulfill({status:503,contentType:'application/json',body:'{"error":"temporary"}'});
   }
   return r.continue();
 });
 await page.request.post(base+'/fixture/seed_mixed_recent');
 await page.goto(base+'/dashboard');await page.locator('#results .grp-card').first().waitFor();
 await page.locator('#cddGfBtn').click();
 await page.locator('#cddGfMenu [data-val=single]').click();
 await page.waitForFunction(()=>!activeSearch && nextPagePrefetch?.url.includes('gf=single'));
 const nextUrl=await page.evaluate(()=>new URL(nextPagePrefetch.url,location.origin).href);
 assert.equal(new URL(nextUrl).searchParams.get('offset'),String(await page.locator('#results > .file-card').count()));
 assert.equal(count,0);
 await Promise.all([page.waitForResponse(r=>r.url()===nextUrl),page.locator('#nBtn').focus()]);
 await page.locator('#nBtn').click();await page.locator('#pgInfo').filter({hasText:'Page 2'}).waitFor();
 assert.equal(count,2);assert.ok(await page.locator('#results > .file-card').count()>0);assert.deepEqual(errors,[]);
 // A slow response must not replace the current query during the debounce window.
 const queries=[];
 await page.route('**/api/search?**',async route=>{
   const q=new URL(route.request().url()).searchParams.get('q');
   queries.push(q);
   if(q==='slow')await new Promise(resolve=>setTimeout(resolve,450));
   await route.fulfill({json:{results:[],next_offset:'',total:0,is_admin:true}});
 });
 const field=page.locator('#q');
 await field.fill('slow');
 await page.waitForFunction(()=>activeSearch?.url.includes('q=slow'));
 await page.evaluate(()=>window.oldSignal=activeSearch.signal);
 await field.fill('fast');
 assert.equal(await page.evaluate(()=>window.oldSignal.aborted),true);
 await field.press('Enter');
 await page.waitForFunction(()=>!activeSearch);
 await page.waitForTimeout(500);
 assert.deepEqual(queries,['slow','fast']);
 assert.deepEqual(errors,[]);
 await browser.close();console.log('Failed prefetch retries on navigation OK');
})().catch(e=>{console.error(e);process.exit(1)});
