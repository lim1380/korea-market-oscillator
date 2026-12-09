/* STEP 8-G: group leadership screener. */
(function(global){
  'use strict';

  const scopes=[
    ['active','ACTIVE (CORE + SUPPLY)'],
    ['core','CORE'],
    ['supply','SUPPLY'],
    ['rd','R&D'],
    ['all','ALL (WATCH 포함)']
  ];

  const periods=['1m','3m','6m','12m'];

  const finite=x=>
    typeof x==='number'&&Number.isFinite(x);

  const clip=x=>Math.max(0,Math.min(100,x));
  const norm=x=>clip(50+2*x);
  const avg=(a,b)=>(a+b)/2;

  const num=(x,d=1,s='',signed=false)=>
    finite(x)
      ?(signed&&x>0?'+':'')+
        x.toLocaleString('ko-KR',{
          minimumFractionDigits:d,
          maximumFractionDigits:d
        })+s
      :'—';

  function evaluate(g,p,min=3,coverage=70){

    const q=g.periods?.[p];
    const r5=g.rotation?.['5'];
    const r21=g.rotation?.['21'];
    const b=g.breadth?.metrics;
    const b5=g.breadth_changes?.['5'];
    const b21=g.breadth_changes?.['21'];
    const t=g.turnover;

    const row={
      id:g.theme_id||g.sector,
      name:g.theme_name||g.sector,
      count:g.active_count,
      rs:q?.rs,
      rs5:r5?.delta?.[p],
      rs21:r21?.delta?.[p],
      rs80:b?.rs80?.pct,
      ma50:b?.above_ma50?.pct,
      b5:b5?.delta_pp?.rs80,
      b21:b21?.delta_pp?.rs80,
      ratio:t?.ratio_5_20,
      share:t?.recent5?.share_pct,
      shareDelta:t?.share_delta_pp,
      vcp:g.breadth?.vcp_ready_count,
      score:null,
      state:'산출 제외',
      flow:false,
      reason:''
    };

    const values=[
      row.rs,
      row.rs5,
      row.rs21,
      row.rs80,
      row.ma50,
      row.b5,
      row.b21,
      row.ratio,
      row.share,
      row.shareDelta
    ];

    const checks=[
      q,
      r5?.prior?.periods?.[p],
      r21?.prior?.periods?.[p],
      b?.rs80,
      b?.above_ma50,
      b5?.prior?.metrics?.rs80,
      b21?.prior?.metrics?.rs80,
      t?.recent5,
      t?.prior20
    ];

    if(!finite(row.count)||row.count<min){

      row.reason='거래 가능 종목 부족';

    }else if(
      q?.eligible!==true||
      r5?.prior?.periods?.[p]?.eligible!==true||
      r21?.prior?.periods?.[p]?.eligible!==true||
      !values.every(finite)||
      row.ratio<0
    ){

      row.reason='필수 지표 미산출';

    }else if(
      !checks.every(
        x=>finite(x?.coverage_pct)&&
        x.coverage_pct>=coverage
      )
    ){

      row.reason='유효율 부족';
    }

    if(row.reason)return row;

    row.score=Math.round((
      .30*row.rs+
      .15*row.rs80+
      .10*row.ma50+
      .15*norm(avg(row.rs5,row.rs21))+
      .10*norm(avg(row.b5,row.b21))+
      .20*clip(50*row.ratio)
    )*10)/10;

    row.flow=
      row.ratio>=1.2&&row.shareDelta>0;

    if(
      row.rs>=60&&
      row.rs5<0&&
      row.b5<0
    ){

      row.state='둔화';

    }else if(
      row.rs>=80&&
      row.rs80>=30&&
      row.ma50>=50
    ){

      row.state='주도';

    }else if(
      row.rs>=50&&
      row.rs5>=10&&
      row.rs21>0&&
      row.b5>0
    ){

      row.state='부상';

    }else{

      row.state='관찰';
    }

    return row;
  }

  function screen(d,type,scope,p,min=3,coverage=70){

    const groups=type==='sector'
      ?d?.sectors
      :d?.themes?.status==='ready'
        ?d.themes.scopes?.[scope]
        :[];

    return (Array.isArray(groups)?groups:[])
      .map(g=>evaluate(g,p,min,coverage));
  }

  function sortRows(rows,key,desc=true){

    return [...rows].sort((a,b)=>{

      const x=a[key],y=b[key];

      const valid=v=>
        finite(v)||typeof v==='string';

      const tie=()=>
        String(a.id).localeCompare(String(b.id),'ko');

      if(!valid(x)&&!valid(y))return tie();
      if(!valid(x))return 1;
      if(!valid(y))return -1;

      const c=finite(x)&&finite(y)
        ?x-y
        :String(x).localeCompare(String(y),'ko');

      return (desc?-c:c)||tie();
    });
  }

  function render(d){

    const root=
      document.getElementById('leaderScreener');

    if(!root)return;

    const state=root._leaderState||{
      type:'sector',
      scope:'active',
      period:'1m',
      min:3,
      coverage:70,
      mode:'ranked',
      sort:'score',
      desc:true
    };

    root._leaderState=state;

    const make=(tag,text,cl)=>{

      const e=document.createElement(tag);

      if(text!=null)e.textContent=text;
      if(cl)e.className=cl;

      return e;
    };

    root.replaceChildren();

    root.append(make(
      'div',
      '종가 '+(d?.date||'—')+
      ' · 상대강도 순위는 업종 또는 선택 테마 분류 내부에서만 비교합니다.',
      'sub'
    ));

    root.append(make(
      'div',
      '점수: RS 30% · RS80 15% · MA50 10% · RS 변화 15% · RS80 확산 변화 10% · 거래대금 배수 20%. 변화는 5일·21일 평균을 사용합니다.',
      'sub'
    ));

    root.append(make(
      'div',
      '거래대금 증가는 순자금 유입이 아닌 거래활동의 대용 지표입니다. 현재 분류 기준 과거 지표이며 투자전략 검증 점수가 아닙니다.',
      'sub'
    ));

    const controls=make('div',null,'filters');

    function menu(label,opts,key){

      const w=make('label',label,'filterlabel');
      const s=make('select');

      s.setAttribute('aria-label',label);
      s.dataset.leaderControl=key;

      for(const [v,n] of opts){

        const o=make('option',n);

        o.value=String(v);
        s.append(o);
      }

      s.value=String(state[key]);

      s.onchange=()=>{

        state[key]=['min','coverage'].includes(key)
          ?Number(s.value)
          :s.value;

        render(d);
      };

      w.append(s);
      controls.append(w);
    }

    menu('분석 대상',[
      ['sector','업종'],
      ['theme','테마']
    ],'type');

    if(state.type==='theme')
      menu('분류 범위',scopes,'scope');

    menu(
      'RS 기간',
      periods.map(p=>[p,p.toUpperCase()]),
      'period'
    );

    menu('최소 거래 가능 종목',[
      [3,'3개'],
      [5,'5개'],
      [10,'10개']
    ],'min');

    menu('최소 유효율',[
      [70,'70%'],
      [80,'80%'],
      [90,'90%']
    ],'coverage');

    menu('검색 유형',[
      ['ranked','전체 산출'],
      ['주도','주도'],
      ['부상','부상'],
      ['flow','거래활동 확대'],
      ['둔화','둔화'],
      ['관찰','관찰'],
      ['excluded','산출 제외']
    ],'mode');

    root.append(controls);

    const note=make('div',null,'sub');

    root.append(note);

    const wrap=make('div',null,'tablewrap');
    const table=make('table');
    const head=make('thead');
    const body=make('tbody');

    table.setAttribute(
      'aria-label',
      '주도 업종·테마 스크리너'
    );

    table.append(head,body);
    wrap.append(table);
    root.append(wrap);

    const cols=[
      ['name','업종 / 테마'],
      ['count','거래 가능',0],
      ['score','종합 점수'],
      ['state','상태'],
      ['rs','RS',0],
      ['rs5','RS Δ5일',0,'p',true],
      ['rs21','RS Δ21일',0,'p',true],
      ['rs80','RS80',1,'%'],
      ['ma50','MA50 상회',1,'%'],
      ['b5','RS80 Δ5일',1,'%p',true],
      ['b21','RS80 Δ21일',1,'%p',true],
      ['ratio','5일/직전20일',2,'배'],
      ['share','5일 비중',2,'%'],
      ['shareDelta','비중 변화',2,'%p',true],
      ['vcp','VCP READY',0],
      ['reason','제외 사유']
    ];

    const all=screen(
      d,
      state.type,
      state.scope,
      state.period,
      state.min,
      state.coverage
    );

    function draw(){

      const eligible=all.filter(
        r=>finite(r.score)
      );

      const list=state.mode==='excluded'
        ?all.filter(r=>!finite(r.score))
        :eligible.filter(r=>
          state.mode==='ranked'||
          (state.mode==='flow'
            ?r.flow
            :r.state===state.mode)
        );

      note.textContent=
        `전체 ${all.length}개 · 산출 ${eligible.length}개 · 제외 ${all.length-eligible.length}개 · 표시 ${list.length}개`;

      const hr=make('tr');

      for(const [key,label] of cols){

        const th=make('th');

        const b=make(
          'button',
          label+(state.sort===key
            ?(state.desc?' ▼':' ▲')
            :'')
        );

        th.scope='col';

        th.setAttribute(
          'aria-sort',
          state.sort===key
            ?(state.desc?'descending':'ascending')
            :'none'
        );

        b.type='button';

        b.style.cssText=
          'background:none;border:0;padding:0;color:inherit;font:inherit';

        b.onclick=()=>{

          state.desc=state.sort===key
            ?!state.desc
            :!['name','state','reason'].includes(key);

          state.sort=key;

          draw();
        };

        th.append(b);
        hr.append(th);
      }

      head.replaceChildren(hr);
      body.replaceChildren();

      for(const row of sortRows(
        list,state.sort,state.desc
      )){

        const tr=make('tr');

        tr.dataset.leaderId=row.id;
        tr.style.cursor='default';

        for(const [
          key,,digits,suffix,signed
        ] of cols){

          const v=row[key];

          const td=make(
            'td',
            typeof v==='string'
              ?(v||'—')
              :num(v,digits,suffix,signed)
          );

          if(key==='state'&&row.flow)
            td.append(make(
              'small',
              ' · 거래 확대',
              'sub'
            ));

          if(signed&&finite(v))
            td.className=
              v>0?'up':v<0?'down':'';

          if(
            key==='score'&&
            finite(v)&&v>=80
          )
            td.className='gold';

          tr.append(td);
        }

        body.append(tr);
      }

      if(!list.length){

        const tr=make('tr');

        const td=make(
          'td',
          '조건에 맞는 그룹이 없습니다.',
          'empty'
        );

        td.colSpan=cols.length;

        tr.append(td);
        body.append(tr);
      }
    }

    draw();
  }

  global.LeaderToolsUI={
    evaluate,
    screen,
    sortRows,
    render
  };

})(globalThis);
