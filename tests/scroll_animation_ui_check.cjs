// Run with group_ui_fixture.py. Exercise real viewport intersections in Chromium.
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
const base = process.env.ALL2_UI_URL || 'http://127.0.0.1:8765';

async function check(browser, width, height, mode) {
  const page = await browser.newPage({viewport:{width,height}, isMobile:width<600, hasTouch:width<600});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', r => r.request().url().startsWith(base+'/') ? r.continue() : r.abort());
  await page.addInitScript(mode => localStorage.setItem('ff_view_mode',mode),mode);
  await page.goto(base+'/dashboard');
  await page.waitForSelector('#results > .grp-card');
  const log = await page.evaluate(async () => {
    const grid = document.getElementById('results');
    const group = grid._modeRows.find(row=>row.group);
    const rows = Array.from({length:120},(_,i)=>({...group,key:'test'+i}));
    paintMediaRows(grid,rows);
    const target = grid.children[60];
    const starts = [];
    target.addEventListener('animationstart', event => {
      if (event.target!==target || event.animationName!=='libraryEnter') return;
      const anim = target.getAnimations().find(a=>a.animationName==='libraryEnter');
      starts.push({
        edge:target.classList.contains('entry-top')?'top':'bottom',
        duration:anim.effect.getTiming().duration,
        frames:anim.effect.getKeyframes().map(f=>f.transform)
      });
    });
    const move = async y => {
      scrollTo({top:y,behavior:'instant'});
      for(let i=0;i<4;i++) await new Promise(requestAnimationFrame);
    };
    await move(0);
    const top = target.getBoundingClientRect().top;
    const bottom = top + target.offsetHeight;
    // Clear the 1% observer threshold even on tall posters at fractional offsets.
    const edge = Math.ceil(target.offsetHeight * .01) + 2;
    await move(top-innerHeight-32);
    const early = starts.length;
    // Keep just a few pixels in view. Scaling must not trigger exit/re-entry.
    await move(top-innerHeight+edge);
    await new Promise(resolve=>setTimeout(resolve,650));
    const settled = !target.classList.contains('card-visible') && getComputedStyle(target).opacity==='1';
    await move(top-innerHeight+20);
    await move(bottom+32);
    await move(bottom-edge);
    await new Promise(resolve=>setTimeout(resolve,650));
    return {early,starts,settled};
  });
  assert.equal(log.early,0);
  assert.equal(log.settled,true);
  assert.deepEqual(log.starts.map(x=>x.edge),['bottom','top']);
  for(const entry of log.starts){
    assert.equal(entry.duration,480);
    assert.deepEqual(entry.frames,['scale(0.9)','scale(1.022)','scale(0.993)','none']);
  }
  // Reverse direction while earlier rows are still bouncing.
  const visible = await page.evaluate(async()=>{
    const grid = document.getElementById('results');
    const max = document.documentElement.scrollHeight - innerHeight;
    for(let i=0;i<=40;i++){
      scrollTo({top:max*(1-Math.abs(i-20)/20),behavior:'instant'});
      await new Promise(requestAnimationFrame);
    }
    await new Promise(resolve=>setTimeout(resolve,800));
    const cards = Array.from(grid.children).filter(card=>{
      const box=card.getBoundingClientRect();
      return box.top>=0 && box.bottom<=innerHeight;
    });
    return cards.length>0 && cards.every(card=>getComputedStyle(card).opacity==='1'
      && !card.classList.contains('card-visible'));
  });
  assert.ok(visible, 'Cards should settle after a fast scroll reversal');
  await page.emulateMedia({reducedMotion:'reduce'});
  assert.equal(await page.evaluate(()=>{
    const grid=document.getElementById('results');
    animateLibrary(grid);
    return !grid._entryObserver && !grid.querySelector('.card-enter');
  }),true);
  assert.deepEqual(errors,[]);
  console.log(width,mode,'120 cards, viewport trigger, two-way bounce, rapid reversal, cleanup and reduced motion OK');
  await page.close();
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
  try {
    await check(browser,360,640,'text');
    await check(browser,1440,900,'poster');
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
