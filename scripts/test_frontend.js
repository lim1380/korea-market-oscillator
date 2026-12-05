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

assert(scripts>=3,'Expected three dashboard scripts');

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
