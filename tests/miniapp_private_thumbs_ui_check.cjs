// Run with jsdom available on NODE_PATH; no fixture or Telegram account needed.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const {JSDOM}=require('jsdom');
(async()=>{
 const dom=new JSDOM('<div id="results"></div>',{url:'https://app.example/miniapp',runScripts:'outside-only'});
 const w=dom.window,d=w.document,requests=[],revoked=[];
 w.URL.createObjectURL=()=>`blob:cover-${requests.length}`;
 w.URL.revokeObjectURL=url=>revoked.push(url);
 w.fetch=async(url,options)=>{requests.push({url,options});return {ok:true,blob:async()=>new w.Blob(['cover'])};};
 const mini=fs.readFileSync(path.join(__dirname,'../web/miniapp.html'),'utf8');
 const helpers=mini.slice(mini.indexOf('function thumbErr('),mini.indexOf('async function doSearch('));
 w.eval("const miniThumbCache=new Map();const H={'X-Telegram-Init-Data':'admin-init'};function Q(s,p=document){return p.querySelectorAll(s)};function Q1(s,p=document){return p.querySelector(s)};"+helpers+";window.miniTest={loadMiniThumb,loadMiniThumbnails,resetMiniThumbnails,miniThumbLoaded,miniThumbFailed,retryThumb};");
 const cards=fs.readFileSync(path.join(__dirname,'../web/media_cards.py'),'utf8');
 w.eval(cards.slice(cards.indexOf("r'''")+4,cards.lastIndexOf("'''")));
 const root=d.querySelector('#results');
 root.innerHTML=w.renderMediaFile({file_id:'a',name:'A',raw_collection:'primary',tg_thumb:'/api/thumb?file_id=a',size:'1'},'tg',{mini:true,playlist:true});
 const img=root.querySelector('img.fp');assert.equal(img.hasAttribute('src'),false);
 await w.miniTest.loadMiniThumb(img,img.dataset.thumbUrl);
 assert.equal(requests.length,1);assert.equal(requests[0].url,'https://app.example/api/thumb?file_id=a');
 assert.equal(requests[0].options.headers['X-Telegram-Init-Data'],'admin-init');
 assert.equal(img.src,'blob:cover-1');w.miniTest.miniThumbLoaded(img);assert.deepEqual(revoked,['blob:cover-1']);
 await w.miniTest.loadMiniThumb(img,'https://evil.example/api/thumb?file_id=a');
 assert.equal(requests.length,1);assert.ok(root.querySelector('.te'));
 w.miniTest.retryThumb('a');await new Promise(resolve=>setTimeout(resolve,0));
 assert.equal(requests.length,2);assert.ok(requests[1].url.includes('retry=true'));
 assert.equal(root.querySelector('.te'),null);
 await w.miniTest.loadMiniThumb(img,img.dataset.thumbUrl);
 assert.equal(requests.length,2,'a successful retry should be reusable on a mode switch');
 w.miniTest.miniThumbFailed(img);
 await w.miniTest.loadMiniThumb(img,img.dataset.thumbUrl);
 assert.equal(requests.length,3,'undecodable covers must be evicted');
 w.miniTest.resetMiniThumbnails();assert.ok(revoked.includes('blob:cover-2'));
 let observer;w.IntersectionObserver=class {constructor(cb){this.cb=cb;observer=this;}observe(el){this.target=el;}unobserve(){}disconnect(){this.disconnected=true;}};
 img.dataset.thumbUrl='/api/thumb?file_id=b';
 w.miniTest.loadMiniThumbnails(root);assert.equal(requests.length,3);observer.cb([{isIntersecting:true,target:img}]);
 await new Promise(resolve=>setTimeout(resolve,0));assert.equal(requests.length,4);
 w.miniTest.resetMiniThumbnails();assert.equal(observer.disconnected,true);
 dom.window.close();console.log('Mini app private thumbnail integration passed');
})().catch(e=>{console.error(e);process.exitCode=1;});

// Dashboard poster retries must restore the original card after a successful load.
{
 const card='<div class="file-card" data-fid="a"><div class="poster-box"><img src="/api/thumb?file_id=a&col=cloud&v=rev1"></div></div>';
 const dom=new JSDOM(card+card,{url:'https://app.example/',runScripts:'outside-only'});
 const w=dom.window,[other,img]=w.document.querySelectorAll('img');
 const assets=fs.readFileSync(path.join(__dirname,'../web/web_assets.py'),'utf8');
 w.setTimeout=fn=>fn();
 w.eval(assets.slice(assets.indexOf('function handleThumbError'),assets.indexOf('function openSavedResult')));
 w.handleThumbError(img);
 assert.equal(other.style.opacity,'');
 assert.equal(new w.URL(img.src).searchParams.get('v'),'rev1');
 assert.equal(new w.URL(img.src).searchParams.get('retry'),'true');
 assert.equal(new w.URL(img.src).searchParams.get('col'),'cloud');
 assert.equal(img.style.opacity,'0');
 img.dispatchEvent(new w.Event('load'));
 assert.equal(img.style.opacity,'1');
 assert.equal(img._thumbRetries,0);
 for(let i=0;i<9;i++)w.handleThumbError(img);
 assert.equal(img.parentElement.querySelectorAll('.thumb-error').length,1);
 assert.equal(other.parentElement.querySelector('.thumb-error'),null);
 w.close();
}
