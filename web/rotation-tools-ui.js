/* STEP 8-H: relative strength rotation, read-only view. */
(function(global){
  'use strict';

  const finite=x=>
    typeof x==='number'&&Number.isFinite(x);

  const scopes=[
    ['active','ACTIVE (CORE + SUPPLY)'],
    ['core','CORE'],
    ['supply','SUPPLY'],
    ['rd','R&D'],
    ['all','ALL (WATCH 포함)']
  ];

  const periods=['1m','3m','6m','12m'];

  const colors={
    '주도':'#35bd91',
    '부상':'#e3b64c',
    '둔화':'#ef7676',
    '약세':'#70a8fc',
    '보합':'#a0a0ae'
  };

  const num=(x,d=0,s='',signed=false)=>
    finite(x)
      ?(signed&&x>0?'+':'')+x.toFixed(d)+s
      :'—';

  const date=s=>
    typeof s==='string'&&/^\d{8}$/.test(s)
      ?`${s.slice(0,4)}.${s.slice(4,6)}.${s.slice(6)}`
      :'—';

  function quadrant(rs,delta){

    if(!finite(rs)||!finite(delta))
      return '산출 제외';

    if(delta===0)
      return '보합';

    return rs>=50
      ?(delta>0?'주도':'둔화')
      :(delta>0?'부상':'약세');
  }

  function snapshot(g,p,lag,min,cov){

    const old=lag==='0'
      ?g
      :g.rotation?.[lag]?.prior;

    const q=old?.periods?.[p];

    return finite(old?.active_count)&&
      old.active_count>=min&&
      q?.eligible===true&&
      finite(q.rs)&&
      q.rs>=1&&q.rs<=99&&
      finite(q.coverage_pct)&&
      q.coverage_pct>=cov
      ?q.rs:null;
  }

  function collect(
    d,type,scope,p,lag,min=3,cov=70
  ){

    const groups=type==='sector'
      ?d?.sectors
      :d?.themes?.status==='ready'
        ?d.themes.scopes?.[scope]
        :[];

    return (Array.isArray(groups)?groups:[])
      .map(g=>{

        const rs=snapshot(g,p,'0',min,cov);
        const rs5=snapshot(g,p,'5',min,cov);
        const rs21=snapshot(g,p,'21',min,cov);

        const prior=lag==='5'?rs5:rs21;

        const delta=
          finite(rs)&&finite(prior)
            ?rs-prior:null;

        const t=g.turnover;

        const ok=x=>
          finite(x?.coverage_pct)&&
          x.coverage_pct>=cov;

        const share=
          ok(t?.recent5)&&
          finite(t.recent5.share_pct)
            ?t.recent5.share_pct:null;

        const ratio=
          ok(t?.recent5)&&
          ok(t?.prior20)&&
          finite(t.ratio_5_20)
            ?t.ratio_5_20:null;

        const shareDelta=
          ok(t?.recent5)&&
          ok(t?.prior20)&&
          finite(t.share_delta_pp)
            ?t.share_delta_pp:null;

        return {
          id:g.theme_id||g.sector,
          name:g.theme_name||g.sector,
          count:g.active_count,
          rs,
          rs5,
          rs21,
          delta,
          date5:g.rotation?.['5']?.date,
          date21:g.rotation?.['21']?.date,
          share,
          ratio,
          shareDelta,
          state:quadrant(rs,delta)
        };
      });
  }

  function render(d){

    const root=
      document.getElementById('rotationMatrix');

    if(!root)return;

    const s=root._rotationState||{
      type:'sector',
      scope:'active',
      period:'1m',
      lag:'5',
      min:3,
      cov:70,
      filter:'all',
      selected:null
    };

    root._rotationState=s;

    const make=(tag,txt,cl)=>{

      const n=document.createElement(tag);

      if(txt!=null)n.textContent=txt;
      if(cl)n.className=cl;

      return n;
    };

    const ns='http://www.w3.org/2000/svg';

    function svg(parent,tag,attrs={},txt){

      const n=document.createElementNS(ns,tag);

      for(const [k,v] of Object.entries(attrs))
        n.setAttribute(k,String(v));

      if(txt!=null)n.textContent=txt;

      parent.append(n);

      return n;
    }

    root.replaceChildren();

    root.append(make(
      'div',
      `종가 ${date(d?.date)} · X: 선택 기간 RS · Y: 선택 기간 RS 순위 변화 · 기준선 RS 50 / 변화 0p`,
      'sub'
    ));

    root.append(make(
      'div',
      '사분면 상태는 STEP 8-G 종합점수와 별개입니다. 원 크기는 최근 5일 시장 거래대금 비중(상한 적용)이며, 점선은 비중 미산출입니다. 순매수액이나 실제 자금 유입을 뜻하지 않습니다.',
      'sub'
    ));

    root.append(make(
      'div',
      '현재 분류 기준의 과거 RS입니다. 이전 시점도 최소 종목 수·유효율 조건을 적용하며 RS 미산출은 제외합니다.',
      'sub'
    ));

    const controls=make('div',null,'filters');

    function menu(label,opts,key){

      const w=make('label',label,'filterlabel');
      const e=make('select');

      e.setAttribute('aria-label',label);
      e.dataset.rotationControl=key;

      for(const [v,n] of opts){

        const o=make('option',n);

        o.value=String(v);

        e.append(o);
      }

      e.value=String(s[key]);

      e.onchange=()=>{

        s[key]=['min','cov'].includes(key)
          ?Number(e.value)
          :e.value;

        if(key==='type'||key==='scope')
          s.selected=null;

        render(d);
      };

      w.append(e);
      controls.append(w);
    }

    menu('분석 대상',[
      ['sector','업종'],
      ['theme','테마']
    ],'type');

    if(s.type==='theme')
      menu('분류 범위',scopes,'scope');

    menu(
      'RS 기간',
      periods.map(p=>[p,p.toUpperCase()]),
      'period'
    );

    menu('변화 기간',[
      ['5','5거래일'],
      ['21','21거래일']
    ],'lag');

    menu('최소 거래 가능 종목',[
      [3,'3개'],
      [5,'5개'],
      [10,'10개']
    ],'min');

    menu('최소 유효율',[
      [70,'70%'],
      [80,'80%'],
      [90,'90%']
    ],'cov');

    menu('사분면',[
      ['all','전체'],
      ...Object.keys(colors).map(k=>[k,k])
    ],'filter');

    root.append(controls);

    const all=collect(
      d,
      s.type,
      s.scope,
      s.period,
      s.lag,
      s.min,
      s.cov
    );

    const valid=all.filter(
      r=>finite(r.delta)
    );

    const rows=valid.filter(
      r=>s.filter==='all'||r.state===s.filter
    ).sort((a,b)=>
      b.rs-a.rs||
      b.delta-a.delta||
      String(a.id).localeCompare(String(b.id))
    );

    root.append(make(
      'div',
      `전체 ${all.length} · 산출 ${valid.length} · 제외 ${all.length-valid.length} · 표시 ${rows.length}`,
      'sub'
    ));

    root.append(make(
      'div',
      Object.keys(colors).map(k=>
        `${k} ${valid.filter(r=>r.state===k).length}`
      ).join(' · '),
      'sub'
    ));

    if(!rows.length){

      root.append(make(
        'div',
        '조건을 충족하는 그룹이 없습니다.',
        'sub'
      ));

      return;
    }

    if(!rows.some(r=>r.id===s.selected))
      s.selected=rows[0].id;

    const plot=svg(root,'svg',{
      viewBox:'0 0 760 430',
      width:'100%',
      role:'img',
      'aria-label':'RS와 순위 변화 자금순환 매트릭스'
    });

    const L=60,R=730,T=28,B=380;

    const X=x=>L+(R-L)*x/100;

    const max=Math.max(
      10,
      Math.ceil(
        Math.max(
          ...rows.map(r=>Math.abs(r.delta))
        )/10
      )*10
    );

    const Y=y=>
      T+(B-T)*(max-y)/(2*max);

    for(const [x,y,w,h,k] of [

      [L,T,X(50)-L,Y(0)-T,'부상'],

      [X(50),T,R-X(50),Y(0)-T,'주도'],

      [L,Y(0),X(50)-L,B-Y(0),'약세'],

      [X(50),Y(0),R-X(50),B-Y(0),'둔화']

    ]){

      svg(plot,'rect',{
        x,y,
        width:w,
        height:h,
        fill:colors[k],
        opacity:.09
      });

      svg(plot,'text',{
        x:x+8,
        y:y+17,
        fill:colors[k],
        'font-size':12
      },k);
    }

    for(const x of [0,25,50,75,100]){

      svg(plot,'line',{
        x1:X(x),
        x2:X(x),
        y1:T,
        y2:B,
        stroke:'currentColor',
        opacity:x===50?.6:.15
      });

      svg(plot,'text',{
        x:X(x),
        y:B+17,
        fill:'currentColor',
        'font-size':11,
        'text-anchor':'middle'
      },x);
    }

    for(const y of [
      -max,-max/2,0,max/2,max
    ]){

      svg(plot,'line',{
        x1:L,
        x2:R,
        y1:Y(y),
        y2:Y(y),
        stroke:'currentColor',
        opacity:y===0?.6:.15
      });

      svg(plot,'text',{
        x:L-7,
        y:Y(y)+4,
        fill:'currentColor',
        'font-size':11,
        'text-anchor':'end'
      },num(y,0,'p',true));
    }

    svg(plot,'text',{
      x:(L+R)/2,
      y:419,
      fill:'currentColor',
      'font-size':12,
      'text-anchor':'middle'
    },'현재 RS (1~99)');

    svg(plot,'text',{
      x:L,
      y:15,
      fill:'currentColor',
      'font-size':12
    },`RS Δ${s.lag}일 (p)`);

    const circles=new Map();

    const labels=svg(plot,'g',{
      'pointer-events':'none'
    });

    const detail=make('div');

    const tableWrap=make(
      'div',null,'tablewrap'
    );

    const table=make('table');

    table.setAttribute(
      'aria-label',
      '자금순환 그룹 목록'
    );

    const head=make('thead');
    const body=make('tbody');
    const hr=make('tr');

    for(const k of [
      '그룹',
      '사분면',
      '종목 수',
      'RS',
      'Δ5일',
      'Δ21일',
      '5일 비중',
      '5일/직전20일',
      '비중 변화'
    ])
      hr.append(make('th',k));

    head.append(hr);
    table.append(head,body);
    tableWrap.append(table);

    const buttons=new Map();

    function select(r){

      s.selected=r.id;

      for(const [id,c] of circles)
        c.setAttribute(
          'stroke-width',
          id===r.id?'3':'1'
        );

      for(const [id,b] of buttons)
        b.setAttribute(
          'aria-pressed',
          String(id===r.id)
        );

      labels.replaceChildren();

      const left=r.rs>65;

      svg(labels,'text',{
        x:X(r.rs)+(left?-12:12),
        y:Math.max(T+14,Y(r.delta)-12),
        fill:'currentColor',
        'font-size':12,
        'font-weight':'bold',
        'text-anchor':left?'end':'start'
      },r.name);

      detail.replaceChildren();

      detail.append(make(
        'h3',
        r.name+' · RS 변화'
      ));

      detail.append(make(
        'div',
        `${r.state} · RS ${num(r.rs)} · Δ${s.lag}일 ${num(r.delta,0,'p',true)} · 거래대금 ${num(r.ratio,2,'배')} · 시장 비중 변화 ${num(r.shareDelta,2,'%p',true)}`,
        'sub'
      ));

      const line=svg(detail,'svg',{
        viewBox:'0 0 760 180',
        width:'100%',
        role:'img',
        'aria-label':r.name+' 세 시점 RS 변화'
      });

      const pts=[
        [0,r.rs21,r.date21,'21일 전'],
        [16,r.rs5,r.date5,'5일 전'],
        [21,r.rs,d.date,'현재']
      ];

      const xx=x=>55+650*x/21;
      const yy=y=>132-110*y/100;

      for(const y of [0,50,100]){

        svg(line,'line',{
          x1:55,
          x2:705,
          y1:yy(y),
          y2:yy(y),
          stroke:'currentColor',
          opacity:.2
        });

        svg(line,'text',{
          x:45,
          y:yy(y)+4,
          fill:'currentColor',
          'font-size':11,
          'text-anchor':'end'
        },y);
      }

      for(let i=0;i<pts.length;i++){

        const [x,v,dt,label]=pts[i];

        if(
          i&&finite(v)&&
          finite(pts[i-1][1])
        )
          svg(line,'line',{
            x1:xx(pts[i-1][0]),
            y1:yy(pts[i-1][1]),
            x2:xx(x),
            y2:yy(v),
            stroke:colors[r.state],
            'stroke-width':2,
            'stroke-dasharray':'5 3'
          });

        if(finite(v)){

          svg(line,'circle',{
            cx:xx(x),
            cy:yy(v),
            r:5,
            fill:colors[r.state]
          });

          svg(line,'text',{
            x:xx(x),
            y:yy(v)-8,
            fill:'currentColor',
            'font-size':12,
            'text-anchor':'middle'
          },num(v));
        }

        svg(line,'text',{
          x:xx(x),
          y:150,
          fill:'currentColor',
          'font-size':11,
          'text-anchor':'middle'
        },label+' '+num(v));

        svg(line,'text',{
          x:xx(x),
          y:166,
          fill:'currentColor',
          'font-size':10,
          'text-anchor':'middle'
        },date(dt));
      }

      detail.append(make(
        'div',
        '세 관측점만 표시합니다. 점선은 관측점 연결이며 사이 날짜의 실제 RS 경로가 아닙니다.',
        'sub'
      ));
    }

    for(const r of rows){

      const c=svg(plot,'circle',{
        cx:X(r.rs),
        cy:Y(r.delta),
        r:finite(r.share)
          ?Math.min(
            17,
            4+3*Math.sqrt(Math.max(0,r.share))
          )
          :5,
        fill:colors[r.state],
        opacity:.82,
        stroke:'currentColor',
        'stroke-width':1,
        'stroke-dasharray':finite(r.share)
          ?'none':'3 2',
        style:'cursor:pointer'
      });

      svg(c,'title',{},
        `${r.name} · RS ${r.rs} · Δ${s.lag}일 ${num(r.delta,0,'p',true)} · 비중 ${num(r.share,2,'%')}`
      );

      c.onclick=()=>select(r);

      circles.set(r.id,c);

      const tr=make('tr');
      const td=make('td');
      const b=make('button',r.name);

      b.type='button';
      b.onclick=()=>select(r);
      b.dataset.rotationId=r.id;

      td.append(b);
      tr.append(td);

      buttons.set(r.id,b);

      for(const v of [

        r.state,

        num(r.count),

        num(r.rs),

        finite(r.rs5)
          ?num(r.rs-r.rs5,0,'p',true)
          :'—',

        finite(r.rs21)
          ?num(r.rs-r.rs21,0,'p',true)
          :'—',

        num(r.share,2,'%'),

        num(r.ratio,2,'배'),

        num(r.shareDelta,2,'%p',true)

      ])
        tr.append(make('td',v));

      body.append(tr);
    }

    plot.append(labels);

    root.append(detail,tableWrap);

    select(
      rows.find(r=>r.id===s.selected)
    );
  }

  global.RotationToolsUI={
    quadrant,
    snapshot,
    collect,
    render
  };

})(globalThis);
