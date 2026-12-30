const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {JSDOM} = require('jsdom');
const path = require('node:path');
const engine = execFileSync('python', ['-c', `
import ast
for path, name in [('web/media_cards.py','MEDIA_CARD_JS'), ('web/dashboard_routes.py','GROUP_ENGINE_JS')]:
    module = ast.parse(open(path).read())
    print(next(ast.literal_eval(n.value) for n in module.body if isinstance(n, ast.Assign)
               and getattr(n.targets[0], "id", "") == name))
`], {cwd:path.join(__dirname,'..'), encoding:'utf8'});
const dom = new JSDOM('<main></main>', {runScripts:'dangerously'});
const w = dom.window, grid = w.document.querySelector('main');
w.eval(engine.slice(0,engine.indexOf('async function grpPost')));
w.renderMediaFile = f => '<div class="file-card">'+f.file_id+'</div>';
w.isAdminView = true;
w.setGroupMenu = () => {};
const labels = ['360p','480p',...Array(5).fill('720p'),...Array(5).fill('1080p')];
const group = {key:'g615',gid:'615',manual:true,group_type:'quality',title:'All The Best',
    count:12,variants:labels.map((ql,i)=>({ql,file_id:String(i),tg_thumb:'/thumb/'+i}))};
for(const mode of ['none','tg']){
    w.pMode=mode;
    w.openGroups={};
    grid.innerHTML=w.groupHtml(group);
    grid.querySelector('.grp-title-button').click();
    const rows=grid.querySelectorAll('.quality-row');
    assert.equal(rows.length,2);
    assert.deepEqual([...rows].map(el=>el.querySelector('.grp-title-button').textContent),
        ['720p All The Best','1080p All The Best']);
    assert.deepEqual([...grid.querySelectorAll('.file-card')].map(el=>el.textContent),['0','1']);
    assert.equal(grid.querySelectorAll('.quality-row .btn-edit,.quality-row .group-id-chip').length,0);
    const row=rows[0];
    assert.equal(row.querySelector('.grp-title-button').textContent,'720p All The Best');
    assert.ok(row.matches('.subgroup-row'));
    assert.equal(row.querySelector('.grp-chip').textContent,'720p ×5');
    assert.equal(row.querySelector('.grp-file-count').textContent,'5 FILES');
    row.querySelector(mode==='tg'?'.group-poster-trigger':'.grp-title-button').click();
    assert.deepEqual([...row.querySelectorAll('.file-card')].map(el=>el.textContent),['2','3','4','5','6']);
    row.querySelector('.grp-open-title').click();
    assert.ok(!row.classList.contains('open'));
    assert.ok(grid.firstChild.classList.contains('open'));
}
for(const mode of ['none','tg'])for(const admin of [true,false]){
    w.pMode=mode;
    w.isAdminView=admin;
    const variants=['E02','E01','E01','BTS','BTS'].map((ep,i)=>({
        episode_detected_label:ep,episode_label:ep,file_id:String(i),ql:i===4?'1080p':'720p'
    }));
    grid.innerHTML=w.groupHtml({...group,group_type:'series',variants,count:5,episode_count:3});
    assert.deepEqual([...grid.querySelectorAll('.file-card')].map(el=>el.textContent),['0']);
    const episodes=grid.querySelectorAll('.episode-row');
    assert.equal(episodes.length,2);
    assert.match(episodes[0].querySelector('.grp-title-button').textContent,/E01/);
    assert.equal(episodes[0].querySelector('.grp-chip').textContent,'720p ×2');
    assert.match(episodes[1].querySelector('.grp-title-button').textContent,/BTS/);
}
w.isAdminView=true;
const custom = {...group,variants:['<HD>', '<HD>', '', ''].map((ql,i)=>({ql,file_id:String(i)}))};
grid.innerHTML=w.groupHtml(custom);
assert.deepEqual([...grid.querySelectorAll('.quality-row .grp-title-button')].map(el=>el.textContent),['<HD> All The Best','Unknown All The Best']);
grid.innerHTML=w.groupHtml({...group,variants:group.variants.slice(0,2)});
assert.equal(grid.querySelectorAll('.subgroup-row.quality-row').length,0);
w.isAdminView=false;
grid.innerHTML=w.groupHtml({...group,variants:group.variants.slice(0,2)});
assert.equal(grid.querySelectorAll('.file-card').length,2);
w.isAdminView=true;
grid.innerHTML=w.groupHtml({...group,group_type:'series',variants:group.variants.map(v=>({...v,episode_detected_label:'E01',episode_label:'E01'}))});
const ep=grid.querySelector('.subgroup-row.episode-row .grp-title-button');
assert.equal(ep.textContent,'All The Best E01');
ep.click();
assert.equal(grid.querySelectorAll('.quality-row').length,0);
assert.equal(grid.querySelectorAll('.file-card').length,12);
// A page change releases old cards, but cross-page selections stay usable.
w.SEL.saved={file_id:'saved'};
grid._modeRows=[group];
w.resetMediaPage(grid);
assert.equal(grid._modeRows,null);
assert.equal(Object.keys(w.GROUP_DATA).length,0);
assert.equal(Object.keys(w.FILE_DATA).length,0);
assert.equal(w.SEL.saved.file_id,'saved');
w.close();
console.log('Quality subgroups passed');
