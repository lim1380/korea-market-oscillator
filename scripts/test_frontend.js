'use strict';

const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const web = process.argv[2] ||
  path.join(__dirname,'../web');

const html = fs.readFileSync(
  path.join(web,'index.html'),'utf8'
);

let scripts=0;

for(
  const match of html.matchAll(
    /<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi
  )
){
  const src=match[1].match(
    /\bsrc\s*=\s*["']([^"']+)["']/i
  );

  const filename=src
    ? path.join(web,src[1])
    : 'index.html inline';

  const code=src
    ? fs.readFileSync(filename,'utf8')
    : match[2];

  new vm.Script(code,{filename});
  scripts++;
}

assert(scripts>=4,'Expected four dashboard scripts');

console.log(
  'Frontend syntax: PASS',scripts,'scripts'
);

const controls={
  rsPeriod:{value:'weighted'},
  rsScope:{value:'all'},
  rsLineNote:{textContent:''}
};

const cols=[
  ['name','종목'],
  ['code','코드'],
  ['market','시장'],
  ['rs','RS']
];

let paths=[];

const ctx={
  beginPath(){},
  moveTo(){},
  lineTo(){},
  stroke(){},
  fillText(){},
  setLineDash(){},
  arc(){},
  fill(){}
};

const sandbox=vm.createContext({
  $:id=>controls[id],
  tab:'ipo',
  ipoCols:cols,
  normalCols:cols,
  vcpCols:cols,
  lineCols:cols,

  canvas:()=>({ctx,w:500,h:180}),
  line:(c,p)=>paths.push(p),
  fmt:x=>String(x),
  date:x=>x
});

vm.runInContext(
  fs.readFileSync(
    path.join(web,'rs-tools-ui.js'),'utf8'
  ),
  sandbox
);

const run=x=>vm.runInContext(x,sandbox);

assert.equal(run('rsFilterKey()'),'rs');

controls.rsScope.value='market';
controls.rsPeriod.value='3m';

assert.equal(
  run('rsFilterKey()'),'rs_market_3m'
);

assert.equal(
  run('rsFilterMatch({rs_market_3m:80,rs_3m:20},70)'),
  true
);

assert.equal(
  run('rsFilterMatch({rs_market_3m:null},70)'),
  false
);

assert.equal(
  run('rsFilterMatch({},0)'),true
);

assert.equal(
  run('screenerCols()[3][0]'),'rs_selected'
);

const rows={
  date:'20250103',
  history:[
    {date:'20250101'},
    {date:'20250102'},
    {date:'20250103'}
  ]
};

const points=[
  ['20250101',0,0,0,0,0,0,0,0,2],
  ['20250103',0,0,0,0,0,0,0,0,3]
];

sandbox.d=rows;
sandbox.points=points;

assert.equal(
  JSON.stringify(
    run('relativeSeries(d,points,3).map(r=>r.value)')
  ),
  '[100,null,150]'
);

run('drawRelativeChart(d,points,3,{name:"TEST"})');

assert.equal(paths[0][1],null);

console.log(
  'RS UI logic: PASS (8 assertions)'
);
// VCP V2 frontend regression checks.
controls.vcp2State={value:''};
controls.onlyCandidate={checked:false};
controls.vcp2Detail={hidden:true};
controls.vcp2Note={textContent:''};
controls.vcp2Breakdown={textContent:''};

let rectangles=0;
let markers=0;

ctx.fillRect=()=>{rectangles++};
ctx.arc=()=>{markers++};

vm.runInContext(
  fs.readFileSync(
    path.join(web,'vcp-tools-ui.js'),'utf8'
  ),
  sandbox
);

const vd=Array.from(
  {length:90},
  (_,i)=>String(i).padStart(3,'0')
);

const vp=vd.map(day=>[
  day,98,99,97,98,100
]);

const vs={
  key:'TEST:A',
  name:'TEST',
  vcp_v2:{
    as_of:'089',
    quality_pass:true,
    quality_flags:{
      tight:true,
      fresh:true,
      dry:true,
      leg_volume:true,
      liquidity:true
    },
    legs:[
      {
        high_date:'010',
        low_date:'020',
        high:120,
        low:90,
        depth:25
      },
      {
        high_date:'060',
        low_date:'070',
        high:105,
        low:95,
        depth:9.52
      }
    ]
  },
  vcp_state:{
    as_of:'089',
    status:'READY',
    pivot:105,
    support:95,
    distance_pct:-6.67,
    event_type:null,
    event_date:null,
    failure_date:null
  },
  vcp_score:{
    total:80,
    parts:{
      structure:25,
      tight:15,
      volume:15,
      proximity:10,
      strength:10,
      liquidity:5
    }
  }
};

sandbox.vs=vs;

sandbox.vd={
  date:'089',
  stocks:[vs],
  history:vd.map(day=>({date:day}))
};

sandbox.vp=vp;

sandbox.pct=x=>String(x)+'%';

sandbox.tab='vcp2';

assert.equal(
  run('vcp2Match(vs)'),true
);

assert.equal(
  run('vcp2Value(vs,"v2_score")'),80
);

assert.equal(
  run('screenerCols()[3][0]'),'rs_selected'
);

controls.vcp2State.value='RETEST';

assert.equal(
  run('vcp2Match(vs)'),false
);

controls.vcp2State.value='';
controls.onlyCandidate.checked=true;

vs.vcp_v2.quality_pass=false;

assert.equal(
  run('vcp2Match(vs)'),false
);

vs.vcp_v2.quality_pass=true;

assert.equal(
  run('vcp2Match({})'),false
);

assert.equal(
  run('vcp2Format("v2_ratio",null)'),'—'
);

run('drawVcp2Detail(vd,[],vs)');

assert.match(
  controls.vcp2Note.textContent,
  /일치하지/
);

rectangles=0;

run('drawVcp2Detail(vd,vp,vs)');

assert.equal(rectangles,2);

vs.vcp_state.event_date='085';
vs.vcp_state.event_type='cross';

markers=0;

run('drawVcp2Detail(vd,vp,vs)');

assert.equal(markers,1);

run('drawVcp2Detail(vd,[],null)');

assert.equal(
  controls.vcp2Detail.hidden,true
);

console.log(
  'VCP UI logic: PASS (11 assertions)'
);
