(() => {

const palette = {
  glass:'#416477', lightGlass:'#83acba', darkGlass:'#284f65',
  limestone:'#e3dbbf', sand:'#c9b797', warmWhite:'#efebd8',
  darkRoof:'#43514c', roof:'#617068', windowFrame:'#45534b',
  lawn:'#88ad60', lawnDark:'#6d9148', pavement:'#d0d5cd',
};
const colors = ['#438152','#70a05b','#a5b958','#d8c65c','#dcaa65','#cf8c5c','#b96859'];
const models = Array.from(document.querySelectorAll('#scene .model'));
const tabs = Array.from(document.querySelectorAll('.building-scene .service'));
const scene = document.querySelector('#scene');
const motion = document.querySelector('#motion');
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const compact = matchMedia("(max-width: 700px)");
let playing = !reducedMotion.matches;
let active = 0;
let carousel;

for (const tag of document.querySelectorAll('#scene .tag')) {
  const title = document.createElement('b');
  title.textContent = 'PENB';
  const bars = document.createElement('div');
  bars.className = 'bars';
  Array.from('ABCDEFG').forEach((letter, index) => {
    const row = document.createElement('i');
    row.style.setProperty('--bar', colors[index]);
    row.style.setProperty('--w', (47 + index * 8.5) + '%');
    if (letter === tag.dataset.letter) {
      row.className = 'on';
      row.textContent = letter;
    }
    bars.append(row);
  });
  tag.append(title, bars);
}

function select(index, reveal) {
  active = index;
  models.forEach((element, position) => element.classList.toggle('current', position === index));
  tabs.forEach((tab, position) => tab.classList.toggle('is-current', position === index));
  if (reveal && scene.scrollWidth > scene.clientWidth) {
    const model = models[index];
    scene.scrollTo({left: model.offsetLeft, behavior: reducedMotion.matches ? 'instant' : 'smooth'});
  }
}

function updateMotion() {
  motion.textContent = playing ? 'Pozastavit pohyb' : 'Přehrát animaci';
  clearInterval(carousel);
  if (playing && !document.getElementById('uvod').hidden && !document.hidden) {
    carousel = setInterval(() => select((active + 1) % models.length, compact.matches), 4200);
  }
}

motion.addEventListener('click', () => {
  playing = !playing;
  if (playing) select((active + 1) % models.length, true);
  updateMotion();
});
reducedMotion.addEventListener('change', event => {
  playing = !event.matches;
  updateMotion();
});
document.addEventListener('site:routechange', updateMotion);
document.addEventListener('visibilitychange', updateMotion);
updateMotion();

const menu = document.querySelector('.menu-toggle');
const navigation = document.getElementById('primary-navigation');
menu.hidden = false;
function setMenu(open) {
  menu.setAttribute('aria-expanded', String(open));
}
menu.addEventListener('click', () => setMenu(menu.getAttribute('aria-expanded') !== 'true'));
navigation.addEventListener('click', event => { if (event.target.closest('a')) setMenu(false); });
document.addEventListener('site:routechange', () => setMenu(false));
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') {
    setMenu(false);
    menu.focus();
  }
});

function drawModel(canvas, kind) {
  const ctx = canvas.getContext('2d');
  const box = canvas.getBoundingClientRect();
  const resolution = Math.min(Math.max(devicePixelRatio || 1, 2), 3);
  canvas.width = Math.round(box.width * resolution);
  canvas.height = Math.round(box.height * resolution);
  if (!canvas.width || !canvas.height) return;
  const scale = Math.min(canvas.width / 450, canvas.height / 390);
  ctx.setTransform(scale, 0, 0, scale, (canvas.width - 450 * scale) / 2, (canvas.height - 390 * scale) / 2);
  const p = ([x, y, z]) => [148 + x * .99 - z * .61, 253 + x * .17 - y + z * .31];

  function flat(points, color, stroke, weight=1) {
    ctx.beginPath();
    points.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    ctx.closePath();
    if (color) { ctx.fillStyle = color; ctx.fill(); }
    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = weight; ctx.stroke(); }
  }

  const face = (points, color, stroke, weight) => flat(points.map(p), color, stroke, weight);
  const ground = (x, z, w, d, color) => face([[x,0,z],[x+w,0,z],[x+w,0,z+d],[x,0,z+d]], color);
  const front = (x,y,w,h,z,color) => face([[x,y,z],[x+w,y,z],[x+w,y+h,z],[x,y+h,z]], color);
  const side = (x,y,w,h,z,color) => face([[x,y,z],[x,y,z+w],[x,y+h,z+w],[x,y+h,z]], color);
  const top = (x,y,z,w,d,color) => face([[x,y,z],[x+w,y,z],[x+w,y,z+d],[x,y,z+d]], color);
  const line = (points, color, width=1) => {
    ctx.beginPath();
    points.map(p).forEach(([x,y], i) => i ? ctx.lineTo(x,y) : ctx.moveTo(x,y));
    ctx.strokeStyle=color; ctx.lineWidth=width; ctx.stroke();
  };

  function mass(x,y,z,w,h,d,frontColor,sideColor,topColor) {
    side(x+w,y,d,h,z,sideColor);
    front(x,y,w,h,z+d,frontColor);
    top(x,y+h,z,w,d,topColor);
  }

  function opening(x,y,w,h,z,glass=palette.glass,divided=true) {
    front(x,y,w,h,z,palette.windowFrame);
    front(x+2,y+2,w-4,h-4,z,glass);
    face([[x+2,y+2,z],[x+w-2,y+h-2,z],[x+2,y+h-2,z]], '#aab4aa45');
    if (divided) front(x+w*.54,y+2,1.3,h-4,z,'#d3d5c1a8');
    front(x-1,y-2,w+2,2,z,'#a5a897');
  }

  function sideWindow(x,y,w,h,z) {
    side(x,y,w,h,z,'#515a50');
    side(x,y+2,w-4,h-4,z+2,palette.darkGlass);
    side(x,y+h-5,w-4,2,z+2,'#a9b5b073');
  }

  function tree(x,z,size,hue) {
    const [sx,sy]=p([x,0,z]);
    flat([[sx-9,sy],[sx+17,sy+8],[sx+44,sy+7],[sx+12,sy-3]],'#46604529');
    const t=size;
    const points = [
      [sx-3*t,sy-5*t],[sx-2*t,sy-36*t],[sx+4*t,sy-41*t],[sx+5*t,sy-4*t],
    ];
    flat(points, '#705d48');
    const [a,b,c,d,e,f,g,h] = [
      [-22,-69],[-9,-90],[13,-84],[29,-66],[31,-47],[13,-33],[-12,-35],[-28,-49]
    ].map(([dx,dy])=>[sx+dx*t,sy+dy*t]);
    const q=[sx+4*t,sy-61*t];
    const colors = hue ? ['#829765','#97a879','#738b65','#557450','#628056','#708a5b'] : ['#789264','#8fa474','#658259','#4e7052','#587b57','#6c8b62'];
    flat([a,b,c,q],colors[1]); flat([c,d,q],colors[2]); flat([d,e,f,q],colors[3]);
    flat([f,g,q],colors[4]);flat([g,h,a,q],colors[5]);flat([a,q,c,b],colors[0]);
    flat([a,b,[sx-2*t,sy-73*t],q],colors[1]);
  }

  function steps(x,z,w,count) {
    for(let i=0;i<count;i++) {
      const offset=i*4;
      mass(x,i*2,z-offset,w,2,6,'#a8a99b','#8e9486','#d7d6c7');
    }
  }

  function base() {
    flat([[0,264],[450,264],[450,390],[0,390]],'#a7af99');
    flat([[0,274],[450,274],[450,334],[0,334]],'#a1ad8c');
    flat([[0,330],[450,330],[450,349],[0,349]],'#d2d5c8');
    flat([[0,349],[450,349],[450,390],[0,390]],'#a1aba4');
    flat([[0,348],[450,348],[450,350],[0,350]],'#808e83');
    flat([[0,386],[450,386],[450,388],[0,388]],'#b8c0b7');
    ground(-45,20,326,127,'#a5b08e');
    ground(17,23,215,130,'#a9b595');
    for(let x=14;x<450;x+=29) flat([[x,330],[x+1,330],[x-11,348],[x-12,348]],'#9ba69b70');
  }

  base();
  if (kind === 0) {
    tree(4,23,.82,1); tree(239,8,1.13,0); tree(263,20,.62,1);
    ground(6,23,202,114,'#67846238');
    face([[100,0,89],[131,0,89],[131,0,177],[114,0,210],[78,0,210],[100,0,172]],'#d3d1bf');
    ground(175,27,65,56,'#44654a27');
    mass(12,0,8,175,8,89,'#a1a195','#777f70','#c3c0ae');
    mass(12,8,8,175,88,89,palette.limestone,palette.sand,'#ddd8c2');
    const ridge=148, eave=96, left=5,right=194,back=0,frontZ=104;
    face([[left,eave,frontZ],[right,eave,frontZ],[right,ridge,52],[left,ridge,52]],palette.darkRoof);
    face([[right,eave,back],[right,ridge,52],[right,eave,frontZ]],'#bbab91');
    face([[left,eave,back],[right,eave,back],[right,ridge,52],[left,ridge,52]],palette.roof);
    line([[left,ridge,52],[right,ridge,52]],'#879187',2.4);
    line([[left,eave,frontZ],[right,eave,frontZ],[right,ridge,52]],'#374941',3.3);
    for(let x=28;x<184;x+=13) line([[x,eave+1,103],[x,ridge-1,53]],'#7d8a802e');
    const roofY=z=>ridge-(z-52);
    for(let column=0;column<5;column++) {
      const x=41+column*16;
      for(let row=0;row<2;row++) {
        const z=65+row*13;
        face([[x,roofY(z)+1,z],[x+14,roofY(z)+1,z],[x+14,roofY(z+11)+1,z+11],[x,roofY(z+11)+1,z+11]],row?'#2e5056':'#35555d','#93a5a2',.7);
      }
    }
    opening(26,35,46,37,97);
    opening(140,32,31,45,97);
    opening(92,8,27,56,97,'#765c45',false);
    front(113,28,2,7,97,'#ded1ab');
    sideWindow(187,37,27,32,44);
    steps(89,107,34,3);
    tree(-4,117,.96,0); tree(225,91,.76,1);
  } else if (kind === 1) {
    tree(-1,15,.9,1); tree(250,28,1.07,0);
    ground(24,16,215,121,'#73886854');
    face([[116,0,106],[140,0,106],[140,0,194],[104,0,227],[77,0,227],[116,0,188]],'#d6d5c4');
    mass(9,0,6,196,9,104,'#aaa99a','#838c7d','#cbd1bc');
    mass(9,9,6,196,154,104,'#dbd5c0','#a4a799','#b7b9aa');
    mass(6,163,3,202,7,110,'#aaa99a','#868d7e','#cdd0bf');
    top(15,170,11,184,94,'#9b9f91');
    mass(108,170,27,43,13,35,'#c7c7b9','#afb2a7','#dde0d2');
    front(13,11,77,151,110,'#a7836c');
    for(let level=0;level<3;level++) {
      const y=25+level*46;
      opening(23,y,21,28,110); opening(54,y,22,28,110);
      opening(105,y,22,29,110); opening(148,y,39,29,110);
      sideWindow(205,y,24,27,22); sideWindow(205,y,26,27,64);
      if(level>0) {
        mass(140,y-6,104,55,4,20,'#dfd9c7','#9ea495','#c0c6b8');
        front(143,y,49,10,124,'#68746874');
        line([[143,y+10,124],[192,y+10,124],[192,y+10,107]],'#e5e5d6',1.5);
        for(let x=145;x<193;x+=11) line([[x,y,124],[x,y+10,124]],'#e5e5d6',.9);
      }
    }
    opening(105,7,24,37,110,'#536664',false);
    steps(100,122,34,3);
    tree(-4,132,1.12,0); tree(224,111,.68,1);
  } else {
    tree(12,6,.86,0); tree(260,17,1.16,1);
    ground(22,16,220,123,'#73886847');
    face([[44,0,102],[212,0,102],[212,0,154],[161,0,223],[22,0,223],[44,0,184]],'#cbd0c3');
    for(let x=45;x<180;x+=17) line([[x,0,120],[x,0,169]],'#aab2a6');
    for(let z=122;z<169;z+=13) line([[44,0,z],[179,0,z]],'#aab2a6');
    mass(5,0,13,211,8,93,'#a1a99e','#7c8e83','#c6cec3');
    mass(5,8,13,211,124,93,'#617c78','#4c6866','#a5b3a5');
    for(let z=23;z<94;z+=16) side(216,12,12,116,z,'#55736f');
    for(let x=13;x<212;x+=21) front(x,12,15,115,106,x%2?'#78918b':'#6d8b83');
    for(let x=12;x<211;x+=21) {
      front(x,11,2,117,106,'#bdcac1');
      face([[x+3,18,106],[x+16,33,106],[x+16,71,106],[x+3,60,106]],'#a9baa849');
    }
    for(let y=42;y<=116;y+=34) {
      front(5,y,211,4,106,'#c3c9bc');
      side(216,y,93,4,13,'#9aaea4');
    }
    mass(1,132,9,219,8,101,'#e1e3d1','#a8b8ac','#d4ddd0');
    top(10,140,17,200,85,'#a9b8aa');
    mass(122,140,31,59,12,30,'#a4afa3','#8e9e93','#c5cfc4');
    opening(94,8,42,29,106,'#344e4d');
    mass(81,38,103,71,3,22,'#d4d7c6','#b0c1b2','#e1e6d9');
    tree(-3,126,1.02,1); tree(247,114,.91,0);
  }
  ctx.fillStyle = '#e9efe57a';
  for(let x=23;x<450;x+=82) ctx.fillRect(x,371,27,1.4);
}

models.forEach((model, index) => {
  const canvas = model.querySelector('canvas');
  new ResizeObserver(() => drawModel(canvas, index)).observe(canvas);
});
})();
