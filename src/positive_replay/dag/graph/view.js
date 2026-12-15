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
for (const b of programs) $("program").add(new Option(b.id,b.id));
$("count").textContent = `${programs.length} программ`;
$("totals").textContent = `${sum('rows')} позиций → ${sum('representatives')} классов`;
for (const g of groups) {
  const n = g.point.length;
  element($("groups"),"div",`${n === 1 ? 'Один аргумент' : 'Два аргумента'} · ${g.rows.length} → ${g.representatives.length}`);
  const members = g.representatives.map(() => []);
  for (const row of g.rows) {
    members[row.class].push(row);
    positions.set(`${row.wire}/${row.function}/${row.witness}`, {
      row, members:members[row.class], point:g.point, rep:g.representatives[row.class],
      label:label(n,row.class), color:`hsl(${(row.class*137+n*53)%360} 82% 76%)`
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
  $("program").value = id;
  const index = $("program").selectedIndex;
  program = programs[index];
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
  if (f !== undefined) focusSelected();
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
  const head = element(el,'div',nameOf(frame.function),'heading');
  const shared = card.instances.length > 1;
  element(head,'span',`${shared?'↩ ×'+card.instances.length+' ':''}R${frame.rule} ✓`,shared?'shared':'');
  const inputs = element(el,'div','Входы','inputs');
  for (let w=0; w<frame.r.arity; w++) wireButton(inputs,frame,w);
  frame.r.steps.forEach((s,j) => {
    const row = element(el,'div',undefined,'step');
    if (!s.args) {
      wireButton(row,frame,s.out,`w${s.out} = ${data.expressions[frame.rule][j]}`);
      return;
    }
    const id = edgeId(frame,j), open = !folded.has(id);
    const child = frames[frame.calls[j]];
    const args = s.args.map(x => wireName(frame,x)).join(', ');
    const btn = element(row,'button',`Call ${nameOf(child.function)}(${args})`,'expand');
    element(btn,'span',open?'−':'+');
    btn.setAttribute('aria-expanded',open);
    btn.onclick = () => { if(open) folded.add(id); else folded.delete(id); draw(); };
    card.ports.set(j,btn);
    const out = element(row,'div',undefined,'outputs');
    s.outs.forEach(x => wireButton(out,frame,x));
  });
}
function draw() {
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
  const columns = [], gap = 26, pitch = 296;
  for (const card of cards.values()) {
    (columns[card.depth] ??= []).push(card);
    card.el = element($("cards"),'article');
    card.el.style.width = '240px';
    makeCard(card);
  }
  width = columns.length*pitch - 56;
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
      const path = document.createElementNS('http://www.w3.org/2000/svg','path');
      path.dataset.edge = id;
      path.setAttribute('d',`M${x} ${y} C${x+32} ${y} ${child.x-32} ${end} ${child.x} ${end}`);
      $('links').append(path);
    }
  }
  if (!cards.has(keyOf(selected.frame))) selected = {frame:frames[0],w:frames[0].r.arity};
  $('context').textContent = `${program.id} · ${frames.length} экземпляров → ${program.refs.length} правил`;
  $('hint').textContent = dag ? 'Объединены доказательства, не значения. Подсветка — по всем экземплярам правила. Для одного вызова выберите «Вызовы».' : 'Каждый Call раскрыт отдельно. Нажмите на провод для подсветки зависимостей, на Call — чтобы свернуть ветвь.';
  inspect(); fit(true);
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
    for (const btn of c.el.querySelectorAll('.wire')) {
      const w = Number(btn.dataset.wire), active = k===key && w===selected.w;
      btn.classList.toggle('selected',active);
      btn.classList.toggle('dep',!active && wires.has(`${k}:${w}`));
    }
  }
  for (const path of $('links').children) path.classList.toggle('trace',edges.has(path.dataset.edge));
}
function inspect() {
  highlight();
  const {frame,w} = selected, def = frame.defs.get(w), pos = position(frame,w);
  const pane = $('detail'), f = nameOf(frame.function);
  pane.replaceChildren();
  element(pane,'h2',`${f} · w${w} ${dag?'':'· #'+frame.id}`);
  let rhs = `вход ${wireName(frame,w)}`;
  if (def) {
    const {s,j,lane} = def;
    rhs = s.args ? `${nameOf(frames[frame.calls[j]].function)}(${s.args.map(x=>wireName(frame,x)).join(', ')})[${lane}]` : data.expressions[frame.rule][j];
  } else if (frame.parent && !dag) {
    const {frame:p,s} = frame.parent;
    rhs += ` ← #${p.id} · w${s.args[w]}`;
  }
  element(pane,'code',`w${w} = ${rhs}`);
  element(pane,'p',`R${frame.rule} · ${def ? (def.s.args?'Call':'AssertZero')+' · шаг '+def.j+' · ✓ проверено' : 'формальный параметр'}`);
  if (pos) {
    element(pane,'small',`Класс ${pos.label} · ${pos.members.length} поз.`).style.color=pos.color;
    element(pane,'p',`На локальных аргументах (${pos.point.join(', ')}) значение представителя: ${pos.rep.value}`);
    const members = element(pane,'details');
    element(members,'summary','Позиции этого класса');
    for (const row of pos.members) {
      const id = bySha.get(row.wire);
      const btn = element(members,'button',`${id} · f${row.function} · w${row.witness}`);
      btn.onclick = () => load(id,row.function,row.witness);
    }
  }
  const cert = element(pane,'details');
  element(cert,'summary','Сертификат · proof-dag');
  element(cert,'pre',JSON.stringify({version:data.proof.version,program:program.id,sha:program.sha,function:frame.function,
    rule:frame.rule,arity:frame.r.arity,witness:w,step:def?.j,operation:def?.s,position:pos?.row,
    point:pos?.point,representative:pos?.rep},null,2));
  element(pane,'p','Фрагмент проверенного proof-dag. Классы относятся к формальным входам вспомогательной функции, а не к значениям конкретного вызова.');
}
function transform() {
  world.style.transform = `translate(${tx}px,${ty}px) scale(${scale})`;
  $('fit').textContent = `${(100*scale).toFixed(scale < 0.01 ? 1 : 0)}%`;
}
function fit(readable=false) {
  const w=canvas.clientWidth,h=canvas.clientHeight;
  scale=Math.max(readable?0.68:0.001, Math.min(1.2,(w-44)/width,(h-92)/height));
  tx=(w-width*scale)/2;
  if (readable) tx=Math.max(20,tx);
  ty=(h-46-height*scale)/2;
  transform();
}
function focusSelected() {
  const c=cards.get(keyOf(selected.frame));
  scale=Math.max(0.8,scale);
  tx=canvas.clientWidth/2-(c.x+c.el.offsetWidth/2)*scale;
  ty=(canvas.clientHeight-46)/2-(c.y+c.el.offsetHeight/2)*scale;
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
$('program').onchange=e=>load(e.target.value);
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
window.addEventListener('resize',draw);
load(data.initial);
