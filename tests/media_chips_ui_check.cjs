// Run against group_ui_fixture.py. Compare the painted chips, not just the markup.
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
(async()=>{
  const base=process.env.ALL2_UI_URL || 'http://127.0.0.1:8765';
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
  try {
    const page=await browser.newPage({reducedMotion:'reduce'});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.route('**/*',r=>r.request().url().startsWith(base+'/')?r.continue():r.abort());
    await page.goto(base+'/dashboard');
    await page.waitForSelector('#results > .grp-card');
    await page.evaluate(()=>{
      const grid=document.getElementById('results');
      const [series,film]=['m12','m11'].map(k=>GROUP_DATA[k]);
      const variants=['E02','E03'].map((label,i)=>({...series.variants[i],episode_label:label,episode_custom_label:label,episode_detected_label:label}));
      paintMediaRows(grid,[{...series,num:3780,count:4,variants},
        {...film,chips:[{label:'720p',count:2},{label:'1080p',count:1}]},FILE_DATA.f1,
        {...film,key:'wide',num:12345678,chips:['360p','480p','720p','1080p','1440p','4K'].map(label=>({label,count:12}))}]);
    });
    for(const width of [390,960,1069,1440]){
      await page.setViewportSize({width,height:760});
      for(const light of [false,true]){
        await page.evaluate(v=>document.documentElement.classList.toggle('light',v),light);
        let expected;
        for(const mode of ['none','tg']){
          await page.click('#cddModeBtn');
          await page.click('#cddModeMenu [data-val='+mode+']');
          await page.waitForSelector('#results.mode-'+mode);
          const cards=await page.evaluate(()=>[...document.querySelector('#results').children].map(card=>{
            const body=card.querySelector('.grp-master')||card;
            const rect=body.getBoundingClientRect();
            const top=body.querySelector('.poster-top'),bottom=body.querySelector('.grp-bottom');
            if(top && bottom && top.getBoundingClientRect().bottom>bottom.getBoundingClientRect().top+1)
              throw Error('Overlapping poster metadata');
            return [...body.querySelectorAll('.chip-row > .media-chip')].map(el=>{
              const r=el.getBoundingClientRect(),s=getComputedStyle(el);
              if(!r.width||!r.height||r.left<rect.left-1||r.right>rect.right+1||r.bottom>rect.bottom+1)
                throw Error('Hidden or clipped chip '+el.textContent);
              return [el.innerText,s.color,s.backgroundColor];
            });
          }));
          assert.deepEqual(cards[0].map(c=>c[0]),['GROUP #3780','2 EPISODES','4 FILES','ALL','E02','E03']);
          assert.equal(new Set(cards[0].map(c=>c[2])).size,6);
          assert.equal(cards[1].filter(c=>/720p|1080p/.test(c[0])).length,2);
          assert.notEqual(cards[1].at(-1)[2],cards[1].at(-2)[2]);
          assert.equal(cards[2].length,4);
          assert.equal(new Set(cards[3].slice(-6).map(c=>c[2])).size,6);
          if(expected)assert.deepEqual(cards,expected,'text/poster mismatch');
          expected=cards;
        }
      }
    }
    // Exercise the real editor and persisted rows after a fresh dashboard load.
    await page.reload();
    await page.waitForSelector('#results > .grp-card');
    await page.evaluate(()=>openGroupModal({mode:'create',name:'Behind the scenes test',groupType:'series',
      files:['f1','f2','f3','a1'].map(id=>FILE_DATA[id])}));
    for(const [i,label] of ['E01','E01','BTS','BTS'].entries())
      await page.locator('.gm-episode-input').nth(i).fill(label);
    assert.equal(await page.locator('#gmFileCount').textContent(),'2 Episodes · 4 Files');
    await page.click('#gmSave');
    await page.locator('#grpModal').waitFor({state:'detached'});
    await page.waitForFunction(()=>!activeSearch);
    await page.reload();
    const series=page.locator('#results > .grp-card').filter({hasText:'Behind the scenes test'});
    for(const [width,mode] of [[390,'none'],[1440,'tg']]){
      await page.setViewportSize({width,height:760});
      await page.click('#cddModeBtn');
      await page.click('#cddModeMenu [data-val='+mode+']');
      await page.waitForSelector('#results.mode-'+mode);
      const master=series.locator(':scope > .grp-master');
      assert.deepEqual(await master.locator('.episode-chip').allTextContents(),['E01','BTS']);
      assert.deepEqual(await master.locator('.grp-badge').allTextContents(),['2 EPISODES','4 FILES']);
      await master.locator('.grp-title-button').click();
      const rows=series.locator(':scope > .grp-variants > .episode-row');
      // Same resolution, two distinct files per episode.
      assert.equal(await rows.count(),2);
      for(const [i,ids] of [['f1','f2'],['a1','f3']].entries()){
        const row=rows.nth(i);
        assert.equal(await row.locator('.grp-master .grp-file-count').textContent(),'2 FILES');
        await row.locator('.grp-title-button').click();
        assert.deepEqual(await row.locator('.file-card').evaluateAll(els=>els.map(e=>e.dataset.fid).sort()),ids);
        await row.locator(':scope > .grp-openhead .grp-open-title').click();
      }
      await series.locator(':scope > .grp-openhead .grp-open-title').click();
    }
    assert.deepEqual(errors,[]);
    console.log('Matching series, quality and file chips on mobile and desktop in both themes OK');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
