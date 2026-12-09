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
          const v=get(g),td=make('td',key==='theme'?v:num(v,digits,suffix,signed));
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
    query.oninput=()=>{state.query=query.value;draw();};draw();
  }
  global.ThemeToolsUI={render,columns,sortRows,num};
})(typeof globalThis!=='undefined'?globalThis:window);
