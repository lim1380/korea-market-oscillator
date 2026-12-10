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
// STEP 8-C/D: Sector UI regression tests.
(function regression() {
  const sectorSource = html.match(
    /\bfunction renderSectorMembers\([\s\S]*?(?=\bfunction canvas\()/g
  );

  assert.equal(
    sectorSource?.length, 1,
    'Expected exactly one renderSector block'
  );

  function element(tag, text, className) {
    const node = {
      tag,
      className: className ?? '',
      value: '',
      children: [],
      attrs: {},
      dataset: {},
      style: {},
      id: '',
      checked: false,
      disabled: false,
      _text: text ?? '',

      get textContent() {
        return this._text +
          this.children.map(
            n=>n.textContent
          ).join('');
      },

      set textContent(v) {
        this._text = v ?? '';
        this.children = [];
      },

      append(...nodes) {
        this.children.push(...nodes);
      },

      prepend(...nodes) {
        this.children.unshift(...nodes);
      },

      replaceChildren(...nodes) {
        this._text = '';
        this.children = nodes;
      },

      setAttribute(key,value) {
        this.attrs[key]=value;
      },

      querySelectorAll(selector) {

        const matches = n => {

          if(selector.startsWith('#'))
            return n.id===selector.slice(1);

          if(selector.startsWith('[')){

            const key=selector.slice(1,-1);

            const dataKey=key
              .replace(/^data-/,'')
              .replace(
                /-([a-z])/g,
                (_,c)=>c.toUpperCase()
              );

            return Object.hasOwn(n.attrs,key) ||
              (
                key.startsWith('data-') &&
                Object.hasOwn(n.dataset,dataKey)
              );
          }

          return n.tag===selector;
        };

        const out=[];

        function walk(n){

          for(const child of n.children){

            if(matches(child))
              out.push(child);

            walk(child);
          }
        }

        walk(this);

        return out;
      },

      querySelector(selector) {
        return this.querySelectorAll(
          selector
        )[0]??null;
      },

      scrollIntoView(){},
      click(){},
      remove(){}
    };

    node.classList={

      toggle(c,on){

        const classes=new Set(
          node.className.split(/\s+/)
            .filter(Boolean)
        );

        if(on)
          classes.add(c);
        else
          classes.delete(c);

        node.className=[...classes].join(' ');
      }
    };

    return node;
  }

  const root = element('div');
  const periods = ['1m','3m','6m','12m'];

  const make = (
    sector, rs, d5, d21, share, ratio, flow
  ) => ({
    sector,
    active_count: 10,
    mean_rs: 60,
    rs90: 2,

    periods: Object.fromEntries(
      periods.map((p,i) => [p, {
        rs: rs[i],
        return_pct: i+1,
        count: 10,
        coverage_pct: 100,
        mean_stock_rs: rs[i]
      }])
    ),

    rotation: {
      '5': {
        date: '20261201',
        delta: Object.fromEntries(
          periods.map((p,i) => [p,d5[i]])
        )
      },
      '21': {
        date: '20261109',
        delta: Object.fromEntries(
          periods.map((p,i) => [p,d21[i]])
        )
      }
    },

    turnover: {
      today: {
        value_eok: 100,
        share_pct: share
      },
      recent5: {
        value_eok: 120,
        share_pct: 5
      },
      prior20: {
        value_eok: 60,
        share_pct: 3
      },
      ratio_5_20: ratio,
      share_delta_pp: flow
    }
  });

  const a = make(
    'A',[90,20,40,30],
    [1,9,1,1],[8,1,1,1],10,2,-1
  );

  const b = make(
    'B',[20,90,30,80],
    [8,1,2,2],[1,9,2,2],20,1,5
  );

  const c = make(
    'C',[50,40,95,20],
    [3,4,3,3],[4,4,3,3],5,3,2
  );

  const missing = {
    sector: 'Missing',
    active_count: 0,
    periods: {},
    rotation: {},
    turnover: {}
  };

  const original = [a,b,c,missing];

  let clicked=null;
  let csvText="";

  const context = vm.createContext({

    $: id => {
      assert.equal(id,'sector');
      return root;
    },

    el: element,

    data: {
      sectors:original,
      date:'20261209',

      stocks:[
        {
          key:'KOSPI:000001',
          code:'000001',
          name:'Alpha',
          market:'KOSPI',
          sector:'A',
          kind:'보통주',
          active:true,
          rs_1m:95,
          value:10
        },
        {
          key:'KOSPI:000002',
          code:'000002',
          name:'Beta',
          market:'KOSPI',
          sector:'A',
          kind:'보통주',
          active:true,
          rs_1m:80,
          value:100
        },
        {
          key:'KOSPI:000003',
          code:'000003',
          name:'Gamma',
          market:'KOSPI',
          sector:'A',
          kind:'보통주',
          active:false,
          rs_1m:null,
          value:0
        },
        {
          key:'KOSPI:000004',
          code:'000004',
          name:'Other',
          market:'KOSPI',
          sector:'B',
          kind:'보통주',
          active:true,
          rs_1m:99,
          value:1000
        }
      ]
    },

    selectStock: s => {
      clicked=s.key;
    },

    document:{
      body:element('body')
    },

    URL:{
      createObjectURL(b){
        csvText=b.parts.join('');
        return 'blob:test';
      },

      revokeObjectURL(){}
    },

    Blob: class {
      constructor(parts){
        this.parts=parts;
      }
    },

    setTimeout: fn=>fn(),

    fmt: (x,d=0) =>
      x==null ? '—' : Number(x).toFixed(d),

    pct: x =>
      x==null ? '—' : `${x}%`,

    date: x =>
      x ?? '—'
  });

  new vm.Script(
    sectorSource[0],
    {filename:'renderSector regression'}
  ).runInContext(context);

  const render = () =>
    vm.runInContext('renderSector()',context);

  const get = attr =>
    root.querySelector(`[data-sector-${attr}]`);

  const select = (attr,value) => {
    const menu = get(attr);
    assert(menu.children.some(
      o => o.value===value
    ));
    menu.value = value;
    menu.onchange();
    assert.equal(get(attr).value,value);
  };

  const table = () =>
    root.children.find(
      n => n.className==='tablewrap'
    ).children[0];

  const order = () =>
    table().children.slice(1).map(
      row => row.children[0].textContent
    );

  const expectOrder = (...names) =>
    assert.deepEqual(
      order(),names.concat('Missing')
    );

  render();

  assert.deepEqual(
    get('period').children.map(o=>o.value),
    periods
  );

  assert.deepEqual(
    get('sort').children.map(o=>o.value),
    ['rs','d5','d21','share','ratio','flow']
  );

  expectOrder('A','C','B');

  select('period','3m');
  expectOrder('B','C','A');

  select('period','6m');
  expectOrder('C','A','B');

  select('period','12m');
  expectOrder('B','A','C');

  select('period','1m');

  select('sort','d5');
  expectOrder('B','C','A');

  select('period','3m');
  assert.equal(get('sort').value,'d5');
  expectOrder('A','C','B');

  select('sort','d21');
  assert.equal(get('period').value,'3m');
  expectOrder('B','C','A');

  select('period','1m');
  expectOrder('A','C','B');

  select('sort','share');
  expectOrder('B','A','C');

  select('sort','ratio');
  expectOrder('C','A','B');

  select('sort','flow');
  expectOrder('B','C','A');

  const headers = table().children[0]
    .children.map(n=>n.textContent);

  const aRow = table().children.find(
    n => n.children[0].textContent==='A'
  );

  const cell = key =>
    aRow.children[headers.indexOf(key)];

  assert.equal(
    cell('RS Δ1W').textContent,'+1'
  );

  assert.equal(
    cell('RS Δ1M').textContent,'+8'
  );

  assert.equal(
    cell('당일 비중').textContent,'10%'
  );

  assert.equal(
    cell('거래대금 배수').textContent,'2.00배'
  );

  assert.equal(
    cell('비중 변화(%p)').textContent,'-1.00%p'
  );

  assert.equal(
    cell('비중 변화(%p)').className,'down'
  );

  assert.deepEqual(
    original.map(x=>x.sector),
    ['A','B','C','Missing']
  );

  // Equal primary metrics:
  // selected period RS is the tiebreaker.
  a.turnover.ratio_5_20 =
    b.turnover.ratio_5_20 = 4;

  select('sort','ratio');
  expectOrder('A','B','C');

  select('period','3m');
  expectOrder('B','A','C');

  // STEP 9-C-PLUS: Sector member regression.

  const memberButton=root
    .querySelectorAll('[data-sector-members]')
    .find(n=>n.dataset.sectorMembers==='A');

  memberButton.onclick();

  const panel=root.querySelector(
    '#sectorMembers'
  );

  const members=()=>panel
    .querySelectorAll('[data-sector-member-key]')
    .map(n=>n.dataset.sectorMemberKey);

  // Default RS sorting and correct membership.

  assert.deepEqual(
    members(),
    [
      'KOSPI:000001',
      'KOSPI:000002',
      'KOSPI:000003'
    ]
  );

  // Existing stock chart connection.

  panel.querySelectorAll(
    '[data-sector-member-chart]'
  )[0].onclick();

  assert.equal(
    clicked,
    'KOSPI:000001'
  );

  // Turnover sorting.

  const valueBtn=panel
    .querySelectorAll('button')
    .find(n=>n.textContent==='거래대금');

  valueBtn.onclick();

  assert.deepEqual(
    members(),
    [
      'KOSPI:000002',
      'KOSPI:000001',
      'KOSPI:000003'
    ]
  );

  // Member search.

  const search=panel
    .querySelectorAll('input')
    .find(n=>n.type==='search');

  search.value='000001';
  search.oninput();

  assert.deepEqual(
    members(),
    ['KOSPI:000001']
  );

  search.value='';
  search.oninput();

  // Active-only filter.

  const check=panel
    .querySelectorAll('input')
    .find(n=>n.type==='checkbox');

  check.checked=true;
  check.onchange();

  assert.deepEqual(
    members(),
    [
      'KOSPI:000002',
      'KOSPI:000001'
    ]
  );

  // Export filtered rows only.

  panel.querySelectorAll('button')
    .find(
      n=>n.textContent==='CSV 다운로드'
    ).onclick();

  assert(
    csvText.includes('"Beta"') &&
    csvText.includes('"Alpha"') &&
    !csvText.includes('"Gamma"')
  );

  // Preserve selected sector on group sorting.

  select('sort','rs');

  assert(
    root.querySelector('#sectorMembers')
      .textContent.includes('A · 구성종목')
  );

  console.log(
    'Sector member regression: PASS'
  );

  context.data = {sectors:[]};
  render();

  assert.equal(
    root.textContent,'산업분류 데이터 없음'
  );

  console.log(
    'Sector UI regression: PASS ' +
    '(periods, six sort modes, state, ' +
    'metrics, nulls, ties, empty data)'
  );
})();
// STEP 8-E-3: Sector breadth UI regression.
(function breadthRegression() {
  assert.match(html, /id="sectorBreadth"/);

  assert.match(
    html,
    /<script src="sector-breadth-ui\.js"><\/script>/
  );

  assert.match(
    html,
    /renderSector\(\);renderSectorBreadth\(d\);/
  );

  function element(tag,text,cl) {
    return {
      tag,
      textContent:text??'',
      className:cl??'',
      value:'',
      attrs:{},
      children:[],

      append(...nodes) {
        this.children.push(...nodes);
      },

      replaceChildren(...nodes) {
        this.children=nodes;
        this.textContent='';
      },

      setAttribute(k,v) {
        this.attrs[k]=v;
      },

      querySelector(s) {
        return this.children.find(n=>
          Object.hasOwn(
            n.attrs,s.slice(1,-1)
          )
        )??null;
      }
    };
  }

  const root=element('div');

  const keys=[
    'rs80',
    'rs90',
    'price_high_52w',
    'rs_line_high_52w',
    'above_ma50',
    'above_ma200'
  ];

  const make=(
    sector,p,d5,d21,vcp,active
  )=>{
    const metric=x=>({
      pct:x,
      hits:x==null?0:x/10,
      valid:x==null?0:10,
      coverage_pct:x==null?0:100
    });

    const all=x=>Object.fromEntries(
      keys.map(k=>[k,metric(x)])
    );

    const history=(delta,date)=>({
      date,

      prior:{
        metrics:all(
          p==null||delta==null
            ?null:p-delta
        )
      },

      delta_pp:Object.fromEntries(
        keys.map(k=>[k,delta])
      )
    });

    return {
      sector,

      breadth:{
        metrics:all(p),
        vcp_ready_count:vcp,
        active_count:active
      },

      breadth_changes:{
        '5':history(d5,'20261127'),
        '21':history(d21,'20261105')
      }
    };
  };

  const a=make('A',60,10,30,1,10);
  const b=make('B',40,20,-10,3,12);
  const c=make('C',0,-5,-20,0,8);

  c.breadth_changes['5']
    .prior.metrics.rs80.pct=5;

  const missing=make(
    'Missing',null,null,null,0,0
  );

  b.breadth.metrics.rs90.pct=80;

  const source=[a,b,c,missing];

  const context=vm.createContext({
    $:id=>id==='sectorBreadth'?root:null,
    el:element,
    fmt:(x,d=0)=>Number(x).toFixed(d),
    date:x=>x??'—',

    d:{
      date:'20261204',
      sectors:source
    }
  });

  vm.runInContext(
    fs.readFileSync(
      path.join(web,'sector-breadth-ui.js'),
      'utf8'
    ),
    context
  );

  const render=()=>vm.runInContext(
    'renderSectorBreadth(d)',
    context
  );

  const get=k=>root.querySelector(
    `[data-breadth-${k}]`
  );

  const select=(k,v)=>{
    const menu=get(k);

    assert(
      menu.children.some(o=>o.value===v)
    );

    menu.value=v;
    menu.onchange();

    assert.equal(get(k).value,v);
  };

  const table=()=>root.children.find(
    n=>n.className==='tablewrap'
  ).children[0];

  const order=()=>table().children.slice(1)
    .map(r=>r.children[0].textContent);

  const expect=(...names)=>
    assert.deepEqual(order(),names);

  render();

  assert.deepEqual(
    get('metric').children.map(o=>o.value),
    keys
  );

  expect('B','A','C','Missing');

  select('sort','current');
  expect('A','B','C','Missing');

  select('sort','d21');
  expect('A','B','C','Missing');

  select('sort','vcp');
  expect('B','A','C','Missing');

  select('sort','active');
  expect('B','A','C','Missing');

  select('sort','current');

  select('metric','rs90');
  expect('B','A','C','Missing');

  assert.equal(
    get('sort').value,'current'
  );

  for(const k of keys) {
    select('metric',k);
  }

  select('metric','rs80');
  select('sort','d5');

  const row=name=>table().children.find(
    r=>r.children[0].textContent===name
  );

  assert.equal(
    row('A').children[1].textContent,
    '60.00%'
  );

  assert.equal(
    row('A').children[3].textContent,
    '+10.00%p'
  );

  assert.equal(
    row('B').children[5].className,
    'down'
  );

  assert.equal(
    row('C').children[1].textContent,
    '0.00%'
  );

  assert.equal(
    row('Missing').children[1].textContent,
    '—'
  );

  assert.equal(
    row('Missing').children[3].textContent,
    '—'
  );

  assert.equal(
    row('C').children[9].textContent,
    '0'
  );

  assert.deepEqual(
    source.map(g=>g.sector),
    ['A','B','C','Missing']
  );

  b.breadth_changes['5'].delta_pp.rs80=10;

  render();
  expect('A','B','C','Missing');

  context.d={sectors:[]};
  render();

  assert.equal(
    root.textContent,
    '업종 확산도 데이터 없음'
  );

  context.d={
    sectors:[{sector:'legacy'}]
  };

  render();

  assert.equal(
    root.textContent,
    '업종 확산도 데이터 없음'
  );

  console.log(
    'Sector breadth UI regression: PASS'
  );
})();

// STEP 8-F-5-C — Theme UI regression tests.
(function testThemeToolsUI(){
  const context=vm.createContext({});

  vm.runInContext(
    fs.readFileSync(
      path.join(web,'theme-tools-ui.js'),
      'utf8'
    ),
    context
  );

  const ui=context.ThemeToolsUI;

  assert.ok(ui);
  assert.match(html,/id="themeAnalytics"/);
  assert.match(
    html,
    /<script src="theme-tools-ui\.js"><\/script>/
  );
  assert.match(html,/ThemeToolsUI\.render\(d\)/);

  const a={
    theme_id:'A',
    theme_name:'A',
    member_count:2,
    active_count:2,
    periods:{
      '1m':{
        rs:90,
        return_pct:12,
        coverage_pct:100
      }
    },
    rotation:{
      '5':{delta:{'1m':-5}},
      '21':{delta:{'1m':10}}
    },
    turnover:{
      today:{value_eok:123,share_pct:2},
      recent5:{share_pct:3},
      ratio_5_20:1.5,
      share_delta_pp:0.5
    },
    breadth:{
      metrics:{
        rs80:{pct:0},
        vcp_ready:{pct:50}
      }
    },
    breadth_changes:{
      '5':{delta_pp:{rs80:-10}},
      '21':{delta_pp:{rs80:20}}
    }
  };

  const b={
    theme_id:'B',
    theme_name:'B',
    periods:{'1m':{rs:30}}
  };

  const missing={
    theme_id:'M',
    theme_name:'Missing'
  };

  const input=[b,missing,a];
  const keys=rows=>
    Array.from(rows,r=>r.theme_id);

  const get=(view,p,lag,k)=>
    ui.columns(view,p,lag)
      .find(c=>c[0]===k)[2];

  const rs=get('strength','1m','5','rs');

  assert.deepEqual(
    keys(ui.sortRows(input,rs,true)),
    ['A','B','M']
  );

  assert.deepEqual(
    keys(ui.sortRows(input,rs,false)),
    ['B','A','M']
  );

  assert.deepEqual(keys(input),['B','M','A']);

  assert.equal(
    get('strength','3m','5','rs')(a),
    undefined
  );

  assert.equal(
    get('strength','1m','5','return')(a),12
  );

  assert.equal(
    get('strength','1m','5','delta5')(a),-5
  );

  assert.equal(
    get('strength','1m','5','delta21')(a),10
  );

  assert.equal(
    get('strength','1m','5','ratio')(a),1.5
  );

  assert.equal(
    get('strength','1m','5','shareDelta')(a),0.5
  );

  assert.equal(
    ui.columns('breadth','1m','5').length,17
  );

  assert.equal(
    get('breadth','1m','5','b_rs80')(a),0
  );

  assert.equal(
    get('breadth','1m','5','b_vcp_ready')(a),50
  );

  assert.equal(
    get('breadth','1m','5','d_rs80')(a),-10
  );

  assert.equal(
    get('breadth','1m','21','d_rs80')(a),20
  );

  assert.equal(ui.num(null,1,'%'),'—');
  assert.equal(ui.num(0,1,'%'),'0.0%');
  assert.equal(ui.num(-10,1,'%p',true),'-10.0%p');
  assert.equal(ui.num(10,1,'%p',true),'+10.0%p');

  console.log(
    'Theme tools UI regression: PASS'
  );
})();

// STEP 8-F-5-D — Theme members regression tests.
(function testThemeMembers(){

  const context=vm.createContext({});

  vm.runInContext(
    fs.readFileSync(
      path.join(web,'theme-tools-ui.js'),
      'utf8'
    ),
    context
  );

  const ui=context.ThemeToolsUI;

  const group=keys=>({
    theme_id:'T',
    member_keys:keys
  });

  const d={
    stocks:[
      {key:'A',rs_1m:99},
      {key:'B',rs_1m:60},
      {key:'C',rs_1m:0},
      {key:'D',rs_1m:null}
    ],

    themes:{
      scopes:{
        active:[group(['A','B'])],
        core:[group(['A'])],
        supply:[group(['B'])],
        rd:[group(['C'])],
        all:[group(['A','B','C','D'])]
      }
    }
  };

  const rows=ui.memberRows(
    d,
    group(['D','B','C','A','A','missing'])
  );

  assert.equal(rows.length,4);

  assert.deepEqual(
    Array.from(rows,r=>r.role),
    ['WATCH','SUPPLY','R&D','CORE']
  );

  const keys=r=>Array.from(r,x=>x.stock.key);
  const get=r=>r.stock.rs_1m;

  assert.deepEqual(
    keys(ui.sortMembers(rows,get,true)),
    ['A','B','C','D']
  );

  assert.deepEqual(
    keys(ui.sortMembers(rows,get,false)),
    ['C','B','A','D']
  );

  assert.deepEqual(
    keys(rows),
    ['D','B','C','A']
  );

  assert.equal(
    ui.memberRows(d,group([])).length,
    0
  );

  assert.equal(
    ui.memberRows(
      d,
      d.themes.scopes.active[0]
    ).length,
    2
  );

  assert.equal(
    rows.find(r=>r.stock.key==='A').stock,
    d.stocks[0]
  );

  assert.match(
    html,
    /async function selectStock\(s\)/
  );

  console.log(
    'Theme members regression: PASS'
  );

})();

// STEP 8-G — Leadership screener regression.
(function testLeaderToolsUI(){

  const context=vm.createContext({});

  vm.runInContext(
    fs.readFileSync(
      path.join(web,'leader-tools-ui.js'),
      'utf8'
    ),
    context
  );

  const ui=context.LeaderToolsUI;

  assert.ok(ui);

  assert.match(
    html,
    /id="leaderScreener"/
  );

  assert.match(
    html,
    /<script src="leader-tools-ui\.js"><\/script>/
  );

  assert.match(
    html,
    /LeaderToolsUI\.render\(d\)/
  );

  const group=()=>{

    const q={
      rs:90,
      eligible:true,
      coverage_pct:100
    };

    const metric=pct=>({
      pct,
      coverage_pct:100
    });

    return {
      sector:'A',
      active_count:5,

      periods:{
        '1m':{...q}
      },

      rotation:{
        '5':{
          delta:{'1m':20},
          prior:{
            periods:{'1m':{...q}}
          }
        },
        '21':{
          delta:{'1m':10},
          prior:{
            periods:{'1m':{...q}}
          }
        }
      },

      breadth:{
        metrics:{
          rs80:metric(60),
          above_ma50:metric(70)
        },
        vcp_ready_count:0
      },

      breadth_changes:{
        '5':{
          delta_pp:{rs80:12},
          prior:{
            metrics:{rs80:metric(48)}
          }
        },
        '21':{
          delta_pp:{rs80:8},
          prior:{
            metrics:{rs80:metric(52)}
          }
        }
      },

      turnover:{
        ratio_5_20:1.4,
        share_delta_pp:0.4,
        recent5:{
          share_pct:2,
          coverage_pct:100
        },
        prior20:{
          coverage_pct:100
        }
      }
    };
  };

  const g=group();
  const before=JSON.stringify(g);

  const a=ui.evaluate(g,'1m');

  assert.equal(a.score,76);
  assert.equal(a.state,'주도');
  assert.equal(a.flow,true);
  assert.equal(a.vcp,0);

  assert.equal(
    JSON.stringify(g),
    before
  );

  const emerging=group();

  emerging.periods['1m'].rs=60;

  assert.equal(
    ui.evaluate(emerging,'1m').state,
    '부상'
  );

  const fading=group();

  fading.rotation['5'].delta['1m']=-10;

  fading.breadth_changes['5']
    .delta_pp.rs80=-5;

  assert.equal(
    ui.evaluate(fading,'1m').state,
    '둔화'
  );

  assert.equal(
    ui.evaluate(g,'1m',10).score,
    null
  );

  assert.equal(
    ui.evaluate(g,'3m').score,
    null
  );

  const missing=group();

  missing.turnover.ratio_5_20=null;

  assert.equal(
    ui.evaluate(missing,'1m').score,
    null
  );

  const zero=group();

  zero.turnover.ratio_5_20=0;

  assert.equal(
    ui.evaluate(zero,'1m').score,
    62
  );

  assert.equal(
    ui.evaluate(zero,'1m').flow,
    false
  );

  const low=group();

  low.turnover.prior20.coverage_pct=50;

  assert.equal(
    ui.evaluate(low,'1m').reason,
    '유효율 부족'
  );

  assert.equal(
    ui.evaluate(low,'1m').score,
    null
  );

  const ranked=[
    {id:'B',score:null},
    {id:'A',score:76},
    {id:'C',score:0}
  ];

  const ids=rows=>
    Array.from(rows,r=>r.id);

  assert.deepEqual(
    ids(ui.sortRows(ranked,'score',true)),
    ['A','C','B']
  );

  assert.deepEqual(
    ids(ui.sortRows(ranked,'score',false)),
    ['C','A','B']
  );

  assert.deepEqual(
    ids(ranked),
    ['B','A','C']
  );

  const d={
    sectors:[g],
    themes:{
      status:'ready',
      scopes:{
        active:[g]
      }
    }
  };

  assert.equal(
    ui.screen(d,'sector','active','1m').length,
    1
  );

  assert.equal(
    ui.screen(d,'theme','active','1m').length,
    1
  );

  assert.equal(
    ui.screen(d,'theme','core','1m').length,
    0
  );

  d.themes.status='unavailable';

  assert.equal(
    ui.screen(d,'theme','active','1m').length,
    0
  );

  console.log(
    'Leadership screener regression: PASS'
  );

})();

// STEP 8-H — Rotation matrix regression.
(function testRotationToolsUI(){

  const context=vm.createContext({});

  vm.runInContext(
    fs.readFileSync(
      path.join(web,'rotation-tools-ui.js'),
      'utf8'
    ),
    context
  );

  const ui=context.RotationToolsUI;

  assert.match(
    html,
    /id="rotationMatrix"/
  );

  assert.match(
    html,
    /<script src="rotation-tools-ui\.js"><\/script>/
  );

  assert.match(
    html,
    /RotationToolsUI\.render\(d\)/
  );

  const q=rs=>({
    rs,
    eligible:true,
    coverage_pct:100
  });

  const snap=rs=>({
    active_count:5,
    periods:{
      '1m':q(rs)
    }
  });

  const g={
    sector:'TEST',

    ...snap(80),

    rotation:{
      '5':{
        date:'20261201',
        prior:snap(65)
      },
      '21':{
        date:'20261109',
        prior:snap(40)
      }
    },

    turnover:{
      recent5:{
        coverage_pct:100,
        share_pct:0
      },
      prior20:{
        coverage_pct:100
      },
      ratio_5_20:1.5,
      share_delta_pp:.2
    }
  };

  const d={
    date:'20261208',
    sectors:[g],
    themes:{
      status:'ready',
      scopes:{
        active:[g]
      }
    }
  };

  const before=JSON.stringify(d);

  const get=(lag='5',min=3,cov=70)=>
    ui.collect(
      d,
      'sector',
      'active',
      '1m',
      lag,
      min,
      cov
    )[0];

  assert.equal(get().delta,15);

  assert.equal(get('21').delta,40);

  assert.equal(get().rs5,65);

  assert.equal(get().rs21,40);

  assert.equal(get().share,0);

  assert.equal(get().state,'주도');

  assert.equal(
    ui.quadrant(49,1),
    '부상'
  );

  assert.equal(
    ui.quadrant(50,-1),
    '둔화'
  );

  assert.equal(
    ui.quadrant(49,-1),
    '약세'
  );

  assert.equal(
    ui.quadrant(99,0),
    '보합'
  );

  assert.equal(
    ui.quadrant(null,0),
    '산출 제외'
  );

  assert.equal(
    get('5',10).delta,
    null
  );

  assert.equal(
    JSON.stringify(d),
    before
  );

  g.rotation['5']
    .prior.periods['1m']
    .coverage_pct=50;

  assert.equal(
    get().delta,
    null
  );

  assert.equal(
    get('21').delta,
    40
  );

  assert.equal(
    get('21').rs5,
    null
  );

  g.turnover.recent5.coverage_pct=50;

  assert.equal(
    get('21').share,
    null
  );

  assert.equal(
    get('21').ratio,
    null
  );

  assert.equal(
    ui.collect(
      d,'theme','active','1m','21'
    ).length,
    1
  );

  assert.equal(
    ui.collect(
      d,'theme','core','1m','21'
    ).length,
    0
  );

  d.themes.status='unavailable';

  assert.equal(
    ui.collect(
      d,'theme','active','1m','21'
    ).length,
    0
  );

  console.log(
    'Rotation matrix regression: PASS'
  );

})();
// STEP 9-E: Daily rotation trajectory regression.
(function rotationHistoryRegression(){

  const ui=require(
    path.resolve(
      web,
      'group-rotation-history-ui.js'
    )
  );

  assert.equal(
    ui.quadrant(50,1),'주도'
  );

  assert.equal(
    ui.quadrant(49,1),'부상'
  );

  assert.equal(
    ui.quadrant(50,-1),'둔화'
  );

  assert.equal(
    ui.quadrant(49,-1),'약세'
  );

  assert.equal(
    ui.quadrant(50,0),'보합'
  );

  assert.equal(
    ui.quadrant(null,1),'산출 제외'
  );

  const rows=[
    [40,2],
    [45,5],
    null,
    [60,-2],
    [61,1],
    [62,0],
    [63,2]
  ];

  const sources=[
    'R','R','M','R','O','O','C'
  ];

  const p=ui.points(
    rows,
    sources,
    0,1,0,6,
    'all'
  );

  assert.equal(
    p.length,7
  );

  assert.equal(
    p[2].rs,null
  );

  assert.equal(
    p[5].delta,0
  );

  // Missing dates and source changes
  // must break the trajectory.

  assert.deepEqual(
    ui.segments(p).map(
      x=>x.map(v=>v.i)
    ),
    [
      [0,1],
      [3],
      [4,5],
      [6]
    ]
  );

  // Observed-only filter.

  const observed=ui.points(
    rows,
    sources,
    0,1,0,6,
    'O'
  );

  assert.deepEqual(
    ui.segments(observed).map(
      x=>x.map(v=>v.i)
    ),
    [[4,5]]
  );

  // Historical end-date selection.

  const old=ui.points(
    rows,
    sources,
    0,1,1,3,
    'all'
  );

  assert.deepEqual(
    ui.segments(old).map(
      x=>x.map(v=>v.i)
    ),
    [[1],[3]]
  );

  // Invalid values must not be plotted.

  const invalid=ui.points(
    [
      [0,1],
      [100,2],
      [50,99],
      [50,null],
      [50,0]
    ],
    ['R','R','R','R','R'],
    0,1,0,4,
    'all'
  );

  assert.deepEqual(
    ui.segments(invalid).map(
      x=>x.map(v=>v.i)
    ),
    [[4]]
  );

  console.log(
    'Daily rotation history regression: PASS'
  );

})();
