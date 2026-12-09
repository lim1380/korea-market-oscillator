/* STEP 8-F-5-C: theme analytics, read-only dashboard view. */
(function (global) {
  'use strict';
  const scopes = [['active','ACTIVE (CORE + SUPPLY)'],['core','CORE'],
    ['supply','SUPPLY'],['rd','R&D'],['all','ALL (WATCH 포함)']];
  const periods = ['1m','3m','6m','12m'];
  const metrics = [['rs80','RS ≥ 80'],['rs90','RS ≥ 90'],
    ['price_high_52w','52주 신고가'],['rs_line_high_52w','RS Line 신고가'],
    ['above_ma50','MA50 상회'],['above_ma200','MA200 상회'],
    ['vcp_ready','VCP READY']];
  const finite = v => typeof v === 'number' && Number.isFinite(v);
  const num = (v,d=0,suffix='',signed=false) => !finite(v) ? '—' :
    (signed && v>0?'+':'')+v.toLocaleString('ko-KR',{
      minimumFractionDigits:d,maximumFractionDigits:d})+suffix;
  const date = s => typeof s==='string' && /^\d{8}$/.test(s) ?
    `${s.slice(0,4)}.${s.slice(4,6)}.${s.slice(6)}` : '—';
  function columns(view,p,lag){
    const common=[['theme','테마',g=>g.theme_name],
      ['members','구성',g=>g.member_count],['active','거래 가능',g=>g.active_count]];
    if(view==='strength') return common.concat([
      ['rs',`RS ${p.toUpperCase()}`,g=>g.periods?.[p]?.rs],
      ['return','수익률',g=>g.periods?.[p]?.return_pct,2,'%'],
      ['coverage','RS 유효율',g=>g.periods?.[p]?.coverage_pct,1,'%'],
      ['delta5','RS Δ5일',g=>g.rotation?.['5']?.delta?.[p],0,'p',true],
      ['delta21','RS Δ21일',g=>g.rotation?.['21']?.delta?.[p],0,'p',true],
      ['value','당일 거래대금',g=>g.turnover?.today?.value_eok,0,'억'],
      ['share','당일 비중',g=>g.turnover?.today?.share_pct,2,'%'],
      ['recent','최근 5일 비중',g=>g.turnover?.recent5?.share_pct,2,'%'],
      ['ratio','5일/직전20일',g=>g.turnover?.ratio_5_20,2,'배'],
      ['shareDelta','비중 변화',g=>g.turnover?.share_delta_pp,2,'%p',true]
    ]);
    return common.concat(metrics.map(([k,label])=>['b_'+k,label,
      g=>g.breadth?.metrics?.[k]?.pct,1,'%',false,k]),
      metrics.map(([k,label])=>['d_'+k,`Δ${lag}일 ${label}`,
        g=>g.breadth_changes?.[lag]?.delta_pp?.[k],1,'%p',true,k]));
  }
  function sortRows(groups,get,desc){
    return [...groups].sort((a,b)=>{
      const x=get(a),y=get(b),valid=v=>finite(v)||typeof v==='string';
      if(!valid(x)&&!valid(y)) return String(a.theme_id).localeCompare(String(b.theme_id));
      if(!valid(x))return 1;if(!valid(y))return -1;
      const cmp=finite(x)&&finite(y)?x-y:String(x).localeCompare(String(y),'ko');
      return (desc?-cmp:cmp)||String(a.theme_id).localeCompare(String(b.theme_id));
    });
  }
  // STEP 8-F-5-D: join theme membership to stock data.
  function memberRows(d,g){
    const byKey=new Map((d.stocks||[]).map(s=>[s.key,s]));
    const roles=new Map();

    for(const [scope,role] of [
      ['all','WATCH'],
      ['rd','R&D'],
      ['supply','SUPPLY'],
      ['core','CORE']
    ]){
      const group=d.themes?.scopes?.[scope]?.find(
        x=>x.theme_id===g.theme_id
      );

      for(const key of group?.member_keys||[])
        roles.set(key,role);
    }

    return [...new Set(g.member_keys||[])]
      .filter(key=>byKey.has(key))
      .map(key=>({
        stock:byKey.get(key),
        role:roles.get(key)||'—'
      }));
  }

  function sortMembers(rows,get,desc){
    return [...rows].sort((a,b)=>{
      const x=get(a),y=get(b);
      const valid=v=>finite(v)||typeof v==='string';
      const tie=()=>a.stock.key.localeCompare(b.stock.key);

      if(!valid(x)&&!valid(y))return tie();
      if(!valid(x))return 1;
      if(!valid(y))return -1;

      const c=finite(x)&&finite(y)
        ?x-y
        :String(x).localeCompare(String(y),'ko');

      return (desc?-c:c)||tie();
    });
  }

  function renderMembers(panel,d,g,scope,period){
    const make=(tag,txt,cl)=>{
      const n=document.createElement(tag);
      if(txt!=null)n.textContent=txt;
      if(cl)n.className=cl;
      return n;
    };

    panel.replaceChildren();

    if(!g){
      panel.append(make(
        'div',
        '위 표에서 테마명을 클릭하면 구성종목이 표시됩니다.',
        'sub'
      ));
      return;
    }

    const rows=memberRows(d,g);

    const cols=[
      ['name','종목',r=>r.stock.name],
      ['code','코드',r=>r.stock.code],
      ['market','시장',r=>r.stock.market],
      ['role','분류',r=>r.role],
      ['rs','종합 RS',r=>r.stock.rs],

      ...periods.map(p=>[
        'rs_'+p,
        'RS '+p.toUpperCase(),
        r=>r.stock['rs_'+p]
      ]),

      ['d5','종합 RS Δ5일',r=>r.stock.rs_delta_5,0,'p',true],
      ['d21','종합 RS Δ21일',r=>r.stock.rs_delta_21,0,'p',true],
      ['close','종가',r=>r.stock.close,0,'원'],
      ['pct','등락률',r=>r.stock.pct,2,'%',true],
      ['value','거래대금',r=>r.stock.value,0,'억'],
      ['cap','시가총액',r=>r.stock.cap,0,'억'],
      ['vcp','VCP V2 상태',r=>r.stock.vcp_state?.status],
      ['score','VCP 점수',r=>r.stock.vcp_score?.total,1]
    ];

    let sort='rs_'+period,desc=true,page=0;
    const size=50;

    const scopeLabel=
      scopes.find(x=>x[0]===scope)?.[1]||scope;

    panel.append(make(
      'h3',
      g.theme_name+' · 구성종목'
    ));

    panel.append(make(
      'div',
      `${scopeLabel} · ${rows.length}/${g.member_count}개 · 종목명 클릭: 기존 차트`,
      'sub'
    ));

    const filters=make('div',null,'filters');
    const search=make('input');

    search.type='search';
    search.placeholder='구성종목명 / 코드';
    search.setAttribute('aria-label','테마 구성종목 검색');

    filters.append(search);
    panel.append(filters);

    const wrap=make('div',null,'tablewrap');
    const table=make('table');

    table.setAttribute('aria-label','테마 구성종목');

    const head=make('thead');
    const body=make('tbody');

    table.append(head,body);
    wrap.append(table);
    panel.append(wrap);

    const pager=make('div',null,'pager');
    const info=make('span',null,'sub');
    const nav=make('div');
    const prev=make('button','이전');
    const next=make('button','다음');

    prev.type=next.type='button';

    nav.append(prev,next);
    pager.append(info,nav);
    panel.append(pager);

    function draw(){
      const q=search.value.trim().toLowerCase();

      const list=rows.filter(r=>
        `${r.stock.name} ${r.stock.code}`
          .toLowerCase().includes(q)
      );

      const ordered=sortMembers(
        list,
        cols.find(c=>c[0]===sort)[2],
        desc
      );

      const pages=Math.max(
        1,
        Math.ceil(ordered.length/size)
      );

      page=Math.min(page,pages-1);

      const hr=make('tr');

      for(const [key,label] of cols){
        const th=make('th');

        th.scope='col';

        th.setAttribute(
          'aria-sort',
          sort===key
            ?(desc?'descending':'ascending')
            :'none'
        );

        const b=make(
          'button',
          label+(sort===key?(desc?' ▼':' ▲'):'')
        );

        b.type='button';

        b.style.cssText=
          'background:none;border:0;padding:0;color:inherit;font:inherit';

        b.onclick=()=>{
          desc=sort===key
            ?!desc
            :!['name','code','market','role','vcp'].includes(key);

          sort=key;
          page=0;
          draw();
        };

        th.append(b);
        hr.append(th);
      }

      head.replaceChildren(hr);
      body.replaceChildren();

      for(const r of ordered.slice(
        page*size,
        (page+1)*size
      )){
        const tr=make('tr');

        tr.dataset.memberKey=r.stock.key;

        for(const [
          key,,get,digits,suffix,signed
        ] of cols){

          const v=get(r);
          const td=make('td');

          if(key==='name'){
            const b=make('button',v);

            b.type='button';
            b.dataset.memberChart=r.stock.key;

            b.onclick=()=>{
              if(typeof global.selectStock==='function')
                global.selectStock(r.stock);
            };

            td.append(b);

            if(!r.stock.active)
              td.append(make('small',' · 무거래','sub'));

          }else{

            td.textContent=typeof v==='string'
              ?v
              :num(v,digits,suffix,signed);

            if(signed&&finite(v))
              td.className=v>0?'up':v<0?'down':'';

            if(key==='vcp'&&v==='READY')
              td.className='gold';
          }

          tr.append(td);
        }

        body.append(tr);
      }

      if(!ordered.length){
        const tr=make('tr');
        const td=make(
          'td',
          '조건에 맞는 구성종목이 없습니다.',
          'empty'
        );

        td.colSpan=cols.length;
        tr.append(td);
        body.append(tr);
      }

      info.textContent=
        `${ordered.length}개 · ${page+1}/${pages} 페이지`;

      prev.disabled=page===0;
      next.disabled=page>=pages-1;
    }

    search.oninput=()=>{
      page=0;
      draw();
    };

    prev.onclick=()=>{
      if(page>0){
        page--;
        draw();
      }
    };

    next.onclick=()=>{
      page++;
      draw();
    };

    draw();
  }
  function render(d){
    const root=document.getElementById('themeAnalytics');
    if(!root)return;
    const prev=root.querySelector('[data-theme-scope]')?.value;
    const old=root._themeView||{};
    const state={scope:prev||old.scope||d?.themes?.default_scope||'active',
      period:old.period||'1m',lag:old.lag||'5',view:old.view||'strength',
      sort:old.sort||'rs',desc:old.desc??true,query:old.query||''};
    root._themeView=state;
    const t=d?.themes;
    const make=(tag,txt,cl)=>{const n=document.createElement(tag);
      if(txt!=null)n.textContent=txt;if(cl)n.className=cl;return n;};
    root.replaceChildren();
    if(t?.schema_version!==1||t.status!=='ready'||!t.scopes){
      root.append(make('div',`테마 데이터 미준비 (${t?.status||'unavailable'}). 기존 분석은 그대로 이용할 수 있습니다.`,'sub'));return;
    }
    if(!scopes.some(([k])=>k===state.scope))state.scope='active';
    root.append(make('div',`종가 ${date(t.market_date)} · 분류 스냅샷 ${date(t.theme_date)} · 전체 매핑 ${num(t.input_memberships)}건`,'sub'));
    root.append(make('div','현재 분류 기준으로 과거 지표를 계산합니다 (시점별 분류 아님). 테마 간 종목 중복으로 거래대금 비중 합계가 100%를 넘을 수 있습니다.','sub'));
    const tabs=make('div',null,'tabs');
    for(const [k,label] of [['strength','테마 강도·자금 흐름'],['breadth','테마 강세 확산도']]){
      const b=make('button',label,state.view===k?'active':'');b.type='button';
      b.dataset.themeTab=k;b.setAttribute('aria-pressed',String(state.view===k));
      b.onclick=()=>{state.view=k;state.sort=k==='strength'?'rs':'b_rs80';state.desc=true;render(d);};tabs.append(b);
    }
    root.append(tabs);
    const filters=make('div',null,'filters');
    function menu(label,opts,key){
      const wrap=make('label',label,'filterlabel'),s=make('select');
      s.dataset['theme'+key[0].toUpperCase()+key.slice(1)]='';s.setAttribute('aria-label',label);
      for(const [k,name] of opts){const o=make('option',name);o.value=k;s.append(o);}
      s.value=state[key];s.onchange=()=>{state[key]=s.value;render(d);};wrap.append(s);filters.append(wrap);
    }
    menu('분류 범위',scopes,'scope');
    if(state.view==='strength')menu('RS 기간',periods.map(x=>[x,x.toUpperCase()]),'period');
    else menu('변화 기간',[['5','5거래일'],['21','21거래일']],'lag');
    const query=make('input');query.type='search';query.placeholder='테마명 / ID';
    query.setAttribute('aria-label','테마 검색');query.dataset.themeSearch='';query.value=state.query;
    filters.append(query);root.append(filters);
    const note=make('div',null,'sub');root.append(note);
    const wrap=make('div',null,'tablewrap'),table=make('table');
    table.setAttribute('aria-label','테마 분석');
    const head=make('thead'),body=make('tbody');table.append(head,body);wrap.append(table);root.append(wrap);
    const cols=columns(state.view,state.period,state.lag);
    if(!cols.some(c=>c[0]===state.sort))state.sort=state.view==='strength'?'rs':'b_rs80';
    function draw(){
      const q=state.query.trim().toLowerCase(),groups=t.scopes[state.scope];
      const list=(Array.isArray(groups)?groups:[]).filter(g=>
        `${g.theme_name} ${g.theme_id}`.toLowerCase().includes(q));
      const order=cols.find(c=>c[0]===state.sort);
      note.textContent=`${list.length}/${groups?.length??0}개 테마 · 헤더 클릭 정렬 · —: 데이터 부족/산출 불가`+
        (state.view==='breadth'?' · 비율: 지표별 유효 종목 기준 · 셀에 마우스를 올리면 분모/커버리지 표시':' · RS는 선택 분류 범위 내 테마 상대 순위');
      const tr=make('tr');
      for(const [key,label] of cols){
        const th=make('th');th.scope='col';th.setAttribute('aria-sort',state.sort===key?(state.desc?'descending':'ascending'):'none');
        const b=make('button',label+(state.sort===key?(state.desc?' ▼':' ▲'):''));b.type='button';
        b.style.cssText='background:none;border:0;padding:0;color:inherit;font:inherit';
        b.onclick=()=>{state.desc=state.sort===key?!state.desc:key!=='theme';state.sort=key;draw();};th.append(b);tr.append(th);
      }
      head.replaceChildren(tr);body.replaceChildren();
      for(const g of sortRows(list,order[2],state.desc)){
        const row=make('tr');row.style.cursor='default';row.dataset.themeId=g.theme_id;
        for(const [key,,get,digits,suffix,signed,metric] of cols){
          const v=get(g),td=make('td',key==='theme'?null:num(v,digits,suffix,signed));

          if(key==='theme'){
            const b=make('button',v);

            b.type='button';
            b.dataset.themeMembers=g.theme_id;

            b.onclick=()=>showMembers(g.theme_id,true);

            td.append(b);
          }
          if(signed&&finite(v))td.className=v>0?'up':v<0?'down':'';
          if(key==='rs'&&finite(v)&&v>=80)td.className='gold';
          if(metric){const m=g.breadth?.metrics?.[metric];
            const prior=g.breadth_changes?.[state.lag]?.prior?.metrics?.[metric];
            const detail=x=>x?`${num(x.hits)}/${num(x.valid)} · 유효율 ${num(x.coverage_pct,1,'%')}`:'—';
            td.title=key.startsWith('d_')?`현재 ${detail(m)} / 이전 ${detail(prior)}`:detail(m);}
          row.append(td);
        }body.append(row);
      }
      if(!list.length){const tr=make('tr'),td=make('td','조건에 맞는 테마가 없습니다.','empty');td.colSpan=cols.length;tr.append(td);body.append(tr);}
    }
    const members=make('div');

    members.id='themeMembers';

    root.append(members);

    function showMembers(id,scroll=false){
      root._themeMemberId=id;

      const group=t.scopes[state.scope]?.find(
        g=>g.theme_id===id
      );

      renderMembers(
        members,
        d,
        group,
        state.scope,
        state.period
      );

      if(scroll)
        members.scrollIntoView({
          behavior:'smooth',
          block:'nearest'
        });
    }

    query.oninput=()=>{
      state.query=query.value;
      draw();
    };

    draw();

    showMembers(root._themeMemberId);
  }
  global.ThemeToolsUI={
    render,
    columns,
    sortRows,
    num,
    memberRows,
    sortMembers
  };
})(typeof globalThis!=='undefined'?globalThis:window);
