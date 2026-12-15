"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("data").textContent);
const {programs, rules} = data.proof;
const groups = data.classes.groups;
const positions = new Map();
const sum = key => groups.reduce((n,g) => n + g[key].length, 0);
const bySha = new Map(programs.map(b => [b.sha, b.id]));
const label = (n,c) => `C${n}.${c}`;
const nameOf = f => f ? `f${f}` : "main";
function element(parent, tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  parent.append(el);
  return el;
}
const ns = 'http://www.w3.org/2000/svg';
const glyphs = {
  down:'M6 9l6 6 6-6', close:'M6 6l12 12M18 6L6 18', minus:'M5 12h14', plus:'M5 12h14M12 5v14',
  fit:'M4 9V4h5m6 0h5v5m0 6v5h-5M9 20H4v-5', focus:'M12 2v4m0 12v4M2 12h4m12 0h4M12 5a7 7 0 1 0 .01 0M12 10a2 2 0 1 0 .01 0',
  search:'M10.5 3a7.5 7.5 0 1 0 .01 0M16 16l5 5', panel:'M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2M15 4v16',
  moon:'M20.5 14.5A9 9 0 0 1 9.5 3.5a9 9 0 1 0 11 11Z', sun:'M12 7a5 5 0 1 0 .01 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
  tree:'M10 3h4v4h-4zM12 7v5M5 17v-5h14v5M3 17h4v4H3zM17 17h4v4h-4z',
  dag:'M3 10h4v4H3zM17 3h4v4h-4zM17 17h4v4h-4zM7 12h2q3 0 3-3V8q0-3 3-3h2M7 12h2q3 0 3 3v1q0 3 3 3h2',
  inspect:'M3 9V4h5m8 0h5v5m0 6v5h-5M8 20H3v-5M12 8a4 4 0 1 0 .01 0',
  check:'M5 12l4 4L19 6', layers:'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  file:'M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 17h4',
};
function svg(parent,tag,attrs) {
  const el = document.createElementNS(ns,tag);
  for(const [name,value] of Object.entries(attrs)) el.setAttribute(name,value);
  parent.append(el);
  return el;
}
function icon(parent,id) {
  const i=element(parent,'i');
  svg(svg(i,'svg',{viewBox:'0 0 24 24','aria-hidden':true}),'path',{d:glyphs[id]});
  return i;
}
for(const i of document.querySelectorAll('[data-icon]')) i.replaceWith(icon(i.parentNode,i.dataset.icon));
$("count").textContent = `${programs.length} программ`;
element($('totals'),'b',sum('rows'));
$('totals').append(' позиций ');
element($('totals'),'span','→');
element($('totals'),'b',sum('representatives'));
$('totals').append(' классов');
for (const g of groups) {
  const n = g.point.length;
  const group=element($('groups'),'div',n===1?'Один аргумент':'Два аргумента','group');
  element(group,'span',`${g.rows.length} → ${g.representatives.length}`);
  const track=element(group,'div',undefined,'track');
  element(track,'div').style.width=`${100*g.representatives.length/g.rows.length}%`;
  const members = g.representatives.map(() => []);
  for (const row of g.rows) {
    members[row.class].push(row);
    positions.set(`${row.wire}/${row.function}/${row.witness}`, {
      row, members:members[row.class], point:g.point, rep:g.representatives[row.class],
      label:label(n,row.class), color:`hsl(${(row.class*137+n*53)%360} 61% var(--class-light))`
    });
  }
}
let dag = data.dag, program, frames, cards, selected;
let scale = 1, tx = 0, ty = 0, width, height;
const folded = new Set();
const canvas = $("canvas"), world = $("world");
const keyOf = frame => dag ? frame.rule : frame.id;
const wireName = (frame,w) => w < frame.r.arity ? ['x','y'][w] : `w${w}`;
const position = (frame,w) => positions.get(`${program.sha}/${frame.function}/${w}`);
const edgeId = (frame,j) => `${keyOf(frame)}/${j}`;
function load(id, f, w) {
  const index = programs.findIndex(b=>b.id===id);
  program = programs[index];
  $('current').textContent=id;
  frames = data.frames[index].map((item,i) => {
    const rule = program.refs[item.function];
    return {...item,id:i,rule,r:rules[rule],defs:new Map(),depth:0};
  });
  for (const frame of frames) {
    frame.r.steps.forEach((s,j) => {
      (s.outs || [s.out]).forEach((out,lane) => frame.defs.set(out,{s,j,lane}));
      if (s.args) {
        const child = frames[frame.calls[j]];
        child.parent = {frame,s,j};
        child.depth = frame.depth + 1;
      }
    });
  }
  const target = f === undefined ? frames.find(a => [...a.defs.keys()].some(x => position(a,x))) : frames.find(a => a.function === f);
  const frame = target || frames[0];
  selected = {frame,w:w ?? [...frame.defs.keys()].find(x => position(frame,x)) ?? frame.r.arity};
  folded.clear();
  draw();
  if (f !== undefined || isMobile()) focusSelected();
}
function wireButton(parent,frame,w,text) {
  const btn = element(parent,'button',text || wireName(frame,w),'wire');
  const pos = position(frame,w);
  if (pos) {
    element(btn,'span',pos.label);
    btn.style.setProperty('--class',pos.color);
  }
  btn.dataset.wire = w;
  btn.title = `${nameOf(frame.function)} · w${w}`;
  btn.onclick = () => { selected = {frame,w}; inspect(); };
}
function makeCard(card) {
  const {frame,el} = card;
  const head = element(el,'div',undefined,'heading');
  element(head,'strong',nameOf(frame.function));
  const shared = card.instances.length > 1;
  if(shared) element(head,'span',`×${card.instances.length}`,'shared').title='Число видимых экземпляров';
  element(head,'span',`R${frame.rule}`,'rule');
  icon(head,'check').title='Правило проверено';
  const inputs = element(el,'div','Входы','inputs');
  for (let w=0; w<frame.r.arity; w++) wireButton(inputs,frame,w);
  frame.r.steps.forEach((s,j) => {
    const row = element(el,'div',undefined,s.args?'step':'formula');
    if (!s.args) {
      wireButton(row,frame,s.out,`w${s.out} = ${data.expressions[frame.rule][j]}`);
      return;
    }
    const id = edgeId(frame,j), open = !folded.has(id);
    const child = frames[frame.calls[j]];
    const args = s.args.map(x => wireName(frame,x)).join(', ');
    const btn = element(row,'button',undefined,'expand');
    element(btn,'span','Call','op');
    btn.append(`${nameOf(child.function)}(${args})`);
    icon(btn,'down');
    btn.setAttribute('aria-expanded',open);
    btn.onclick = () => {
      if(open) folded.add(id); else folded.delete(id);
      // Keep this port under the pointer, even if the layout loses a column.
      const old=btn.getBoundingClientRect();
      draw(true);
      const next=cards.get(keyOf(frame)).ports.get(j).getBoundingClientRect();
      tx+=old.x-next.x; ty+=old.y-next.y; transform();
    };
    card.ports.set(j,btn);
    const out = element(row,'div',undefined,'outputs');
    s.outs.forEach(x => wireButton(out,frame,x));
  });
}
const isMobile = () => matchMedia('(max-width:800px)').matches;
function draw(keep=false) {
  $("dag").setAttribute('aria-pressed',dag);
  $("source").setAttribute('aria-pressed',!dag);
  $("links").replaceChildren();
  $("cards").replaceChildren();
  cards = new Map();
  // Preorder: every parent precedes its children. Fold individual call sites.
  const visible = new Set([0]);
  for (const frame of frames) {
    if (!visible.has(frame.id)) continue;
    for (const [j,child] of Object.entries(frame.calls)) {
      if (!folded.has(edgeId(frame,j))) visible.add(child);
    }
    const id = keyOf(frame);
    if (!cards.has(id)) cards.set(id,{frame,instances:[],ports:new Map(),depth:0});
    const card = cards.get(id);
    card.instances.push(frame);
    card.depth = Math.max(card.depth,frame.depth);
  }
  const columns = [], gap = 32, pitch = 298;
  for (const card of cards.values()) {
    (columns[card.depth] ??= []).push(card);
    card.el = element($("cards"),'article');
    card.el.style.width = '232px';
    makeCard(card);
  }
  width = columns.length*pitch - 66;
  const heights = columns.map(col => col.reduce((h,c) => h+c.el.offsetHeight+gap, -gap));
  height = Math.max(...heights);
  columns.forEach((col,i) => {
    let y = (height-heights[i])/2;
    for (const c of col) {
      c.x = i*pitch; c.y = y;
      c.el.style.left = `${c.x}px`; c.el.style.top = `${y}px`;
      y += c.el.offsetHeight+gap;
    }
  });
  for (const c of cards.values()) {
    for (const [j,btn] of c.ports) {
      const id = edgeId(c.frame,j);
      if (folded.has(id)) continue;
      const child = cards.get(keyOf(frames[c.frame.calls[j]]));
      const x = c.x + c.el.offsetWidth, y = c.y + btn.offsetTop + btn.offsetHeight/2;
      const end = child.y + child.el.offsetHeight/2;
      const d=`M${x} ${y} C${x+32} ${y} ${child.x-32} ${end} ${child.x} ${end}`;
      svg($('links'),'path',{d,'data-edge':id});
      svg($('links'),'circle',{cx:x,cy:y,r:4,'data-edge':id});
      svg($('links'),'circle',{cx:child.x,cy:end,r:4,'data-edge':id});
    }
  }
  if (!cards.has(keyOf(selected.frame))) selected = {frame:frames[0],w:frames[0].r.arity};
  $('context').textContent = `Экземпляры: ${frames.length}  →  Правила: ${program.refs.length}`;
  inspect();
  if (!keep) fit(true);
}
// Trace in the expanded graph first. A return lane depends only on its own
// definition, and a formal input maps back to its actual argument in this call.
function highlight() {
  const visited = new Set(), wires = new Set(), edges = new Set();
  function trace(frame,w) {
    const id = `${frame.id}:${w}`;
    if (visited.has(id)) return;
    visited.add(id); wires.add(`${keyOf(frame)}:${w}`);
    if (w < frame.r.arity) {
      if (frame.parent) {
        const {frame:p,s,j} = frame.parent;
        edges.add(edgeId(p,j)); trace(p,s.args[w]);
      }
      return;
    }
    const {s,j,lane} = frame.defs.get(w);
    if (s.args) {
      const child = frames[frame.calls[j]];
      edges.add(edgeId(frame,j)); trace(child,child.r.arity+lane);
    } else {
      for (const [,x] of s.linear) trace(frame,x);
      for (const x of s.square) trace(frame,x);
    }
  }
  const key = keyOf(selected.frame);
  for (const a of frames) if (keyOf(a) === key) trace(a,selected.w);
  for (const [k,c] of cards) {
    c.el.classList.toggle('active', k===key);
    for (const btn of c.el.querySelectorAll('.wire')) {
      const w = Number(btn.dataset.wire), active = k===key && w===selected.w;
      btn.classList.toggle('selected',active);
      btn.classList.toggle('dep',!active && wires.has(`${k}:${w}`));
    }
  }
  for (const edge of $('links').children) edge.classList.toggle('trace',edges.has(edge.dataset.edge));
}
function inspect() {
  highlight();
  const {frame,w} = selected, def = frame.defs.get(w), pos = position(frame,w);
  const pane = $('detail'), f = nameOf(frame.function);
  pane.replaceChildren();
  $('inspector').scrollTop=0;
  const title=element(pane,'div',undefined,'title');
  const heading=element(title,'h2',f);
  element(heading,'span',' / ');
  heading.append(`w${w}`);
  const status=element(title,'span',undefined,'status');
  icon(status,'check'); status.append('Проверено');
  status.title='Локальное правило проверено в proof-dag';
  let rhs = `вход ${wireName(frame,w)}`;
  if (def) {
    const {s,j,lane} = def;
    rhs = s.args ? `${nameOf(frames[frame.calls[j]].function)}(${s.args.map(x=>wireName(frame,x)).join(', ')})[${lane}]` : data.expressions[frame.rule][j];
  } else if (frame.parent && !dag) {
    const {frame:p,s} = frame.parent;
    rhs += ` ← #${p.id} · w${s.args[w]}`;
  }
  const formula=element(pane,'code');
  element(formula,'b',`w${w}`); formula.append(` = ${rhs}`);
  const fields=element(pane,'dl');
  function field(key,value) {
    element(fields,'dt',key);
    return element(fields,'dd',value);
  }
  field('Операция',def ? def.s.args?'Call':'AssertZero' : 'Вход');
  field('Правило',`R${frame.rule}`);
  if(!dag) field('Экземпляр',`#${frame.id}`);
  if(def) field('Шаг',def.j);
  function section(id,title,n) {
    const section=element(pane,'details');
    const summary=element(section,'summary');
    icon(summary,id); summary.append(title);
    if(n) element(summary,'span',n);
    icon(summary,'down');
    return section;
  }
  if (pos) {
    element(field('Класс'),'span',pos.label,'class-label').style.color=pos.color;
    field('Значение в точке',`(${pos.point.join(', ')}) → ${pos.rep.value}`);
    const members = section('layers','Позиции класса',pos.members.length);
    element(members,'p','Класс и точка относятся к локальным аргументам функции.');
    for (const row of pos.members) {
      const id = bySha.get(row.wire);
      const btn = element(members,'button',`${id} · f${row.function} · w${row.witness}`);
      btn.onclick = () => load(id,row.function,row.witness);
    }
  }
  const cert=section('file','Сертификат proof-dag');
  element(cert,'pre',JSON.stringify({version:data.proof.version,program:program.id,sha:program.sha,function:frame.function,
    rule:frame.rule,arity:frame.r.arity,witness:w,step:def?.j,operation:def?.s,position:pos?.row,
    point:pos?.point,representative:pos?.rep},null,2));
  element(pane,'p',dag ? 'Общие правила не означают равенство значений. Для разбора одного вызова выберите «Вызовы».' : 'Подсветка показывает зависимости в этом вызове. Нажмите Call, чтобы свернуть ветвь.');
  minimap();
}
// Use the very same layout bounds for navigation and the viewport rectangle.
const map=$('map');
function mapSpace() {
  const k=Math.min((map.width-42)/width,(map.height-42)/height);
  return {k,x:(map.width-width*k)/2,y:(map.height-height*k)/2};
}
function minimap() {
  if(!map.clientWidth) return;
  const {k,x,y}=mapSpace(), ctx=map.getContext('2d');
  const style=getComputedStyle(map), color=key=>style.getPropertyValue('--'+key);
  ctx.clearRect(0,0,map.width,map.height);
  for(const [id,c] of cards) {
    ctx.fillStyle=color(id===keyOf(selected.frame)?'accent':'edge');
    ctx.fillRect(x+c.x*k,y+c.y*k,Math.max(2,c.el.offsetWidth*k),Math.max(1,c.el.offsetHeight*k));
  }
  const left=Math.max(3,x-tx*k/scale),top=Math.max(3,y-ty*k/scale);
  const right=Math.min(map.width-3,x+(canvas.clientWidth-tx)*k/scale);
  const bottom=Math.min(map.height-3,y+(canvas.clientHeight-ty)*k/scale);
  if(right>left && bottom>top && (width*scale>canvas.clientWidth || height*scale>canvas.clientHeight)) {
    ctx.strokeStyle=color('trace'); ctx.lineWidth=2;
    ctx.strokeRect(left,top,right-left,bottom-top);
  }
}
map.onpointerdown=e=>{
  e.stopPropagation();
  const {k,x,y}=mapSpace();
  tx=canvas.clientWidth/2-(e.offsetX*map.width/map.clientWidth-x)*scale/k;
  ty=canvas.clientHeight/2-(e.offsetY*map.height/map.clientHeight-y)*scale/k;
  transform();
};
function transform() {
  minimap();
  world.style.transform = `translate(${tx}px,${ty}px) scale(${scale})`;
  $('fit').textContent = `${(100*scale).toFixed(scale < 0.01 ? 1 : 0)}%`;
}
function fit(readable=false) {
  const w=canvas.clientWidth,h=canvas.clientHeight;
  const margin=isMobile()?104:218;
  scale=Math.max(readable?(isMobile()?0.9:0.72):0.001, Math.min(1.25,(w-64)/width,(h-margin)/height));
  tx=(w-width*scale)/2;
  if (readable) tx=Math.max(20,tx);
  ty=(h-(isMobile()?26:12)-height*scale)/2;
  transform();
}
function focusSelected() {
  const c=cards.get(keyOf(selected.frame));
  scale=Math.max(isMobile()?1:0.95,scale);
  tx=canvas.clientWidth/2-(c.x+c.el.offsetWidth/2)*scale;
  const btn=c.el.querySelector('.selected');
  const space=canvas.clientHeight-(isMobile()?56:16);
  const mid=space<c.el.offsetHeight*scale ? btn.offsetTop+btn.offsetHeight/2 : c.el.offsetHeight/2;
  ty=space/2-(c.y+mid)*scale;
  transform();
}
function zoom(factor,x=canvas.clientWidth/2,y=canvas.clientHeight/2) {
  const next=Math.min(3,Math.max(0.001,scale*factor));
  tx=x-(x-tx)*next/scale; ty=y-(y-ty)*next/scale; scale=next;
  transform();
}
canvas.addEventListener('wheel',e=>{
  e.preventDefault(); const rect=canvas.getBoundingClientRect();
  zoom(Math.exp(-Math.sign(e.deltaY)*0.16),e.clientX-rect.left,e.clientY-rect.top);
},{passive:false});
let drag;
canvas.onpointerdown=e=>{
  if(e.target.closest('button') || e.button!==0 || !e.isPrimary) return;
  drag=[e.clientX-tx,e.clientY-ty]; canvas.setPointerCapture(e.pointerId); canvas.classList.add('drag');
};
canvas.onpointermove=e=>{
  if(!drag || !e.isPrimary) return;
  tx=e.clientX-drag[0]; ty=e.clientY-drag[1]; transform();
};
canvas.onlostpointercapture=()=>{drag=null;canvas.classList.remove('drag')};
$('plus').onclick=()=>zoom(1.3);
$('minus').onclick=()=>zoom(1/1.3);
$('fit').onclick=()=>fit();
function setView(shared) {
  dag=shared;
  folded.clear();
  draw();
  // The selected call may move far outside a readable viewport on expansion.
  const box=canvas.getBoundingClientRect();
  const active=$('cards').querySelector('.selected').getBoundingClientRect();
  if (active.left<box.left || active.right>box.right || active.top<box.top || active.bottom>box.bottom-50) {
    focusSelected();
  }
}
$('source').onclick=()=>setView(false);
$('dag').onclick=()=>setView(true);
$('center').onclick=focusSelected;
$('full').onclick=()=>fit();
$('theme').onclick=()=>{
  const dark=document.documentElement.dataset.theme!=='dark';
  document.documentElement.dataset.theme=dark?'dark':'light';
  $('theme').replaceChildren(); icon($('theme'),dark?'sun':'moon'); minimap();
};
function togglePanel() {
  const hidden=$('inspector').hidden=!$('inspector').hidden;
  document.querySelector('main').classList.toggle('wide',hidden);
  $('panel').setAttribute('aria-expanded',!hidden);
  fit(true);
  if(isMobile()) focusSelected();
}
$('panel').onclick=$('hide').onclick=togglePanel;
const picker=$('picker'), search=$('search');
function results() {
  const list=$('matches');
  list.replaceChildren();
  const query=search.value.toLowerCase().trim();
  for(const {id} of programs) {
    if(!id.toLowerCase().includes(query)) continue;
    const item=element(list,'button',id);
    if(id===program.id) { item.setAttribute('aria-current',true); icon(item,'check'); }
    item.onclick=()=>{ picker.close(); load(id); };
  }
  if(!list.childElementCount) element(list,'p','Программа не найдена');
  list.scrollTop=0;
}
$('choose').onclick=$('find').onclick=()=>{
  search.value=''; results(); picker.showModal(); search.focus();
};
$('cancel').onclick=()=>picker.close();
search.oninput=results;
search.onkeydown=e=>{
  const first=$('matches').querySelector('button');
  if(e.key==='Enter') {e.preventDefault(); first?.click();}
  if(e.key==='ArrowDown') {e.preventDefault(); first?.focus();}
};
$('matches').onkeydown=e=>{
  if(e.key==='ArrowDown') {e.preventDefault(); e.target.nextElementSibling?.focus();}
  if(e.key==='ArrowUp') {e.preventDefault(); (e.target.previousElementSibling||search).focus();}
};
document.addEventListener('keydown',e=>{
  if((e.ctrlKey||e.metaKey) && e.key.toLowerCase()==='k') {
    e.preventDefault(); if(!picker.open) $('choose').click();
  }
});
window.addEventListener('resize',()=>{draw(); if(isMobile()) focusSelected();});
load(data.initial);