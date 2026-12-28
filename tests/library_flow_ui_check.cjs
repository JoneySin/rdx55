// Local group_ui_fixture.py with mocked stream preparation.
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
(async()=>{
  const base = process.env.ALL2_UI_URL || 'http://127.0.0.1:8765';
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
  try {
    const p = await browser.newPage({viewport:{width:360,height:800}});
    const errors=[];
    p.on('pageerror',err=>errors.push(err.message));
    let offline=false;
    await p.addInitScript(()=>window.Telegram={WebApp:{initData:'mock',expand(){},ready(){},MainButton:{hide(){}}}});
    await p.route('**/*',r=>{
      const url=new URL(r.request().url());
      if(url.origin!==base)return r.abort();
      if(offline&&url.pathname==='/api/search')return r.fulfill({status:503,json:{error:'Temporary error'}});
      return r.continue();
    });
    await p.goto(base+'/dashboard');
    await p.waitForSelector('#results .grp-card');
    await p.click('#cddColBtn');
    await p.click('#cddColMenu [data-val=cloud]');
    assert.equal(await p.locator('#resetLibraryFilters').count(),0);
    await p.click('#cddColBtn');
    await p.click('#cddColMenu [data-val=all]');
    await p.waitForSelector('#results .grp-card');
    assert.equal(await p.locator('#cddColLabel').innerText(),'All');
    offline=true;
    await p.fill('#q','Home');await p.press('#q','Enter');
    await p.getByRole('button',{name:'Try again'}).waitFor();
    offline=false;await p.getByRole('button',{name:'Try again'}).click();
    await p.waitForFunction(()=>!activeSearch);
    assert.equal(await p.locator('#results [role=alert]').count(),0);
    await p.evaluate(()=>{
      document.getElementById('inlinePlayer').hidden=false;
      inlinePlayerFileId='A';
      const video=document.getElementById('inlinePlayerVideo');
      Object.defineProperty(video,'src',{set(value){this._selected=value}});
      video.play=()=>Promise.resolve();
      inlinePlayerRenderSwitches({group:{type:'series',name:'Example'},current_episode:'ep1',
        episodes:['A','B','C'].map((id,i)=>({key:'ep'+(i+1),label:'Episode '+(i+1),items:[
          {file_id:id,name:id,label:'720p',quality_key:'720p'},
          {file_id:id+'HD',name:id+'HD',label:'1080p',quality_key:'1080p'}]}))});
      window.pendingStreams={};
      inlinePlayerPrepareStream=id=>new Promise((resolve,reject)=>pendingStreams[id]={resolve,reject});
    });
    await p.click('.inline-player-next');
    await p.evaluate(async()=>{
      if(!pendingStreams.B)throw Error('Expected matching 720p episode');
      const newer=inlinePlayerPickEpisode('ep3');
      pendingStreams.C.resolve({src:'/download/3',download:'/download/3'});
      await newer;
      pendingStreams.B.resolve({src:'/download/2',download:'/download/2'});
      await Promise.resolve();
    });
    assert.deepEqual(await p.evaluate(()=>[inlinePlayerFileId,inlinePlayerEpisode]),['C','ep3']);
    assert.equal(await p.locator('.inline-player-next').count(),0);
    await p.evaluate(async()=>{
      const load=inlinePlayerPickEpisode('ep2');pendingStreams.B.reject(Error('offline'));await load;
    });
    assert.deepEqual(await p.evaluate(()=>[inlinePlayerFileId,inlinePlayerEpisode]),['C','ep3']);
    assert.equal(await p.locator('.episodes-row [aria-current=true] .inline-player-chip-lbl')
      .evaluate(el=>el.scrollWidth<=el.clientWidth+1),true);
    await p.goto(base+'/miniapp');
    await p.fill('#q','Home');await p.click('#miniClear');
    assert.equal(await p.inputValue('#q'),'');
    await p.press('#cbMode','Enter');
    assert.equal(await p.getAttribute('#cbMode','aria-expanded'),'true');
    await p.press('#cbMode','Escape');
    assert.equal(await p.getAttribute('#cbMode','aria-expanded'),'false');
    assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    await p.waitForTimeout(650);
    assert.equal(await p.locator('#qWrap.loading').count(),0);
    assert.deepEqual(errors,[]);
    console.log('Filters, retries, episode quality and race handling, Mini App controls OK');
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
