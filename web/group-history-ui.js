/* STEP 9-D: source-labelled daily group history. */
(function () {
  'use strict';

  const root=document.getElementById('groupHistory');

  if(!root)return;

  const base='data/group-history/';

  const source={
    R:'재구성',
    O:'최초 실제 관측',
    C:'현재 대시보드(미보관)',
    M:'누락'
  };

  const colors=[
    '#62d1a0',
    '#70a8fc',
    '#ffd15b'
  ];

  const finite=x=>
    typeof x==='number'&&Number.isFinite(x);

  const make=(tag,text,cl)=>{

    const n=document.createElement(tag);

    if(text!=null)n.textContent=text;
    if(cl)n.className=cl;

    return n;
  };

  const option=(v,t)=>{

    const o=make('option',t);
    o.value=v;

    return o;
  };

  const date=d=>d
    ?`${d.slice(0,4)}.${d.slice(4,6)}.${d.slice(6)}`
    :'—';

  const fmt=(v,u)=>finite(v)
    ?v.toLocaleString(
      'ko-KR',
      {maximumFractionDigits:2}
    )+u
    :'—';

  const get=async file=>{

    const res=await fetch(
      base+file,
      {cache:'no-store'}
    );

    if(!res.ok)
      throw Error('History file unavailable');

    return res.json();
  };

  let seq=0;

  async function init(){

    const index=await get('index.json');

    const {
      dates,
      sources,
      theme_dates,
      groups,
      metrics
    }=index;

    if(
      index.schema_version!==1||
      !dates.length||
      sources.length!==dates.length||
      theme_dates.length!==dates.length||
      !sources.every(
        x=>Object.hasOwn(source,x)
      )
    )
      throw Error('History schema mismatch');

    root.replaceChildren();

    root.append(make(
      'div',
      `시장 ${date(index.market_date)} · ${dates.length}거래일 · ${groups.length}그룹 · R 재구성(고정 현재 분류), O 최초 실제 관측, C 현재 대시보드(미보관), M 누락`,
      'sub'
    ));

    root.append(make(
      'div',
      'R은 시점별 분류가 아닙니다. 거래대금 비중은 순매수가 아니며, 실제 관측과 재구성의 연결선은 끊어서 표시합니다. —: 미산출.',
      'sub'
    ));

    const controls=make(
      'div',
      null,
      'filters'
    );

    function select(label,options){

      const w=make(
        'label',
        label+' ',
        'filterlabel'
      );

      const s=make('select');

      s.setAttribute('aria-label',label);

      options.forEach(
        ([v,t])=>s.append(option(v,t))
      );

      w.append(s);
      controls.append(w);

      return s;
    }

    const scope=select('분류',[
      ['sector','업종'],
      ['active','테마 ACTIVE'],
      ['core','테마 CORE'],
      ['supply','테마 SUPPLY'],
      ['rd','테마 R&D'],
      ['all','테마 ALL']
    ]);

    const picks=[1,2,3].map(
      n=>select('그룹 '+n,[])
    );

    const metric=select(
      '지표',
      metrics.map(m=>[m[0],m[1]])
    );

    const range=select('기간',[
      ['21','1개월'],
      ['63','3개월'],
      ['126','6개월'],
      ['252','1년'],
      ['504','2년'],
      ['all','전체']
    ]);

    range.value='252';

    const mode=select(
      '자료',
      ['all','O','R','C'].map(
        k=>[
          k,
          k==='all'?'모든 출처':source[k]
        ]
      )
    );

    const csv=make(
      'button',
      'CSV 다운로드'
    );

    csv.type='button';
    csv.disabled=true;

    controls.append(csv);
    root.append(controls);

    const status=make(
      'div',null,'sub'
    );

    const chart=make('div');

    const detail=make(
      'div',null,'sub'
    );

    const scrub=make('input');

    scrub.type='range';
    scrub.min='0';
    scrub.step='1';
    scrub.style.width='100%';

    scrub.setAttribute(
      'aria-label',
      '조회 거래일'
    );

    root.append(
      status,
      chart,
      scrub,
      detail
    );

    const cache=new Map();

    let current=null;

    function reset(){

      const list=groups
        .filter(g=>g.scope===scope.value)
        .sort(
          (a,b)=>a.name.localeCompare(
            b.name,'ko'
          )
        );

      picks.forEach((s,i)=>{

        s.replaceChildren(
          option('','선택 안 함')
        );

        list.forEach(
          g=>s.append(option(g.id,g.name))
        );

        s.value=i===0
          ?(list[0]?.id||'')
          :'';
      });

      update();
    }

    async function load(g){

      if(
        !/^[a-f0-9]{20}-[a-f0-9]{16}\.json$/
          .test(g.file)
      )
        throw Error('Invalid group filename');

      if(!cache.has(g.file)){

        const x=await get(g.file);

        if(
          x.id!==g.id||
          !Array.isArray(x.rows)||
          x.rows.length!==dates.length||
          !x.rows.every(
            r=>r===null||(
              Array.isArray(r)&&
              r.length===metrics.length&&
              r.every(
                v=>v===null||finite(v)
              )
            )
          )
        )
          throw Error('Invalid group rows');

        cache.set(g.file,x.rows);
      }

      return cache.get(g.file);
    }

    function svgEl(tag,attrs,text){

      const n=document.createElementNS(
        'http://www.w3.org/2000/svg',
        tag
      );

      Object.entries(attrs).forEach(
        ([k,v])=>n.setAttribute(k,String(v))
      );

      if(text!=null)n.textContent=text;

      return n;
    }

    function value(rows,i,k){

      return (
        mode.value==='all'||
        sources[i]===mode.value
      )
        ?rows[i]?.[k]??null
        :null;
    }

    async function update(){

      const ticket=++seq;

      current=null;
      csv.disabled=true;

      chart.replaceChildren();

      detail.textContent='';
      status.textContent='데이터 조회 중';

      scrub.disabled=true;

      try{

        const ids=[
          ...new Set(
            picks.map(s=>s.value)
              .filter(Boolean)
          )
        ];

        const selected=ids
          .map(
            id=>groups.find(g=>g.id===id)
          )
          .filter(Boolean);

        if(!selected.length){

          status.textContent=
            '그룹을 선택하세요.';

          return;
        }

        const rows=await Promise.all(
          selected.map(load)
        );

        if(ticket!==seq)return;

        const k=metrics.findIndex(
          m=>m[0]===metric.value
        );

        const m=metrics[k];

        const start=range.value==='all'
          ?0
          :Math.max(
            0,
            dates.length-Number(range.value)
          );

        const end=dates.length-1;

        current={
          selected,rows,k,m,start,end
        };

        const values=[];

        for(const r of rows){

          for(let i=start;i<=end;i++){

            const v=value(r,i,k);

            if(finite(v))
              values.push(v);
          }
        }

        status.textContent=
          `${date(dates[start])} ~ ${date(dates[end])} · ${m[1]} (${m[2]}) · 유효값 ${values.length}개`;

        scrub.min=String(start);
        scrub.max=String(end);
        scrub.value=String(end);
        scrub.disabled=false;

        if(!values.length){

          chart.append(make(
            'div',
            '선택 기간에 산출된 값이 없습니다.',
            'sub'
          ));

          inspect();
          return;
        }

        let lo=m[3]
          ?0
          :Math.min(0,...values);

        let hi=m[3]
          ?100
          :Math.max(0,...values);

        if(lo===hi)hi=lo+1;

        const W=900;
        const H=300;

        const L=76;
        const R=20;
        const T=18;
        const B=42;

        const x=i=>
          L+(W-L-R)*(i-start)/
            Math.max(1,end-start);

        const y=v=>
          T+(H-T-B)*(hi-v)/(hi-lo);

        const svg=svgEl(
          'svg',
          {
            viewBox:`0 0 ${W} ${H}`,
            role:'img',
            'aria-label':m[1]+' 추세 차트',
            style:'width:100%;height:auto;display:block'
          }
        );

        for(let j=0;j<=4;j++){

          const v=lo+(hi-lo)*j/4;
          const yy=y(v);

          svg.append(
            svgEl('line',{
              x1:L,
              y1:yy,
              x2:W-R,
              y2:yy,
              stroke:'currentColor',
              opacity:'.13'
            }),

            svgEl('text',{
              x:L-8,
              y:yy+4,
              'text-anchor':'end',
              fill:'currentColor',
              'font-size':12
            },fmt(v,''))
          );
        }

        const ticks=[
          ...new Set(
            Array.from(
              {length:5},
              (_,j)=>Math.round(
                start+(end-start)*j/4
              )
            )
          )
        ];

        for(const i of ticks){

          svg.append(svgEl(
            'text',
            {
              x:x(i),
              y:H-13,
              'text-anchor':
                i===start
                  ?'start'
                  :i===end
                    ?'end'
                    :'middle',
              fill:'currentColor',
              'font-size':12
            },
            date(dates[i])
          ));
        }

        for(let j=0;j<rows.length;j++){

          const r=rows[j];

          let seg=[];
          let kind=null;

          function flush(){

            if(seg.length>1){

              svg.append(svgEl(
                'polyline',
                {
                  points:seg.map(
                    ([i,v])=>`${x(i)},${y(v)}`
                  ).join(' '),

                  fill:'none',
                  stroke:colors[j],
                  'stroke-width':2,

                  'stroke-dasharray':
                    kind==='R'?'5 4':'none'
                }
              ));
            }

            if(seg.length===1||kind==='C'){

              for(const [i,v] of seg){

                svg.append(svgEl(
                  'circle',
                  {
                    cx:x(i),
                    cy:y(v),
                    r:3,
                    fill:kind==='R'
                      ?'none'
                      :colors[j],
                    stroke:colors[j]
                  }
                ));
              }
            }

            seg=[];
          }

          for(let i=start;i<=end;i++){

            const v=value(r,i,k);
            const s=sources[i];

            if(!finite(v)||s!==kind){

              flush();
              kind=s;
            }

            if(finite(v))
              seg.push([i,v]);
          }

          flush();
        }

        const cursor=svgEl(
          'line',
          {
            x1:x(end),
            x2:x(end),
            y1:T,
            y2:H-B,
            stroke:'currentColor',
            'stroke-dasharray':'3 3',
            opacity:'.55'
          }
        );

        svg.append(cursor);

        current.move=i=>{

          cursor.setAttribute(
            'x1',x(i)
          );

          cursor.setAttribute(
            'x2',x(i)
          );
        };

        chart.append(svg);

        const legend=make(
          'div',null,'sub'
        );

        selected.forEach((g,j)=>{

          const n=make(
            'span',
            '● '+g.name+'　'
          );

          n.style.color=colors[j];

          legend.append(n);
        });

        legend.append(make(
          'span',
          '점선 R · 실선 O · C 단독점'
        ));

        chart.append(legend);

        csv.disabled=false;

        inspect();

      }catch(e){

        if(ticket===seq){

          status.textContent=
            '장기 이력 조회 실패: '+e.message;
        }
      }
    }

    function inspect(){

      if(!current)return;

      const i=Number(scrub.value);

      const {
        selected,rows,k,m
      }=current;

      current.move?.(i);

      detail.textContent=
        `${date(dates[i])} · ${source[sources[i]]} · 테마 기준 ${date(theme_dates[i])} · `+
        selected.map(
          (g,j)=>
            `${g.name}: ${fmt(value(rows[j],i,k),m[2])}`
        ).join(' / ');
    }

    csv.onclick=()=>{

      if(!current)return;

      const {
        selected,rows,k,m,start,end
      }=current;

      const cell=v=>{

        let s=v==null?'':String(v);

        if(
          typeof v==='string'&&
          /^[=+\-@\t\r\n]/.test(s)
        )
          s="'"+s;

        return '"'+s.replace(/"/g,'""')+'"';
      };

      const out=[
        [
          'date',
          'source',
          'theme_date',
          'scope',
          'group',
          'metric',
          'unit',
          'value'
        ]
      ];

      for(let i=start;i<=end;i++){

        for(let j=0;j<selected.length;j++){

          out.push([
            dates[i],
            source[sources[i]],
            theme_dates[i],
            selected[j].scope,
            selected[j].name,
            m[0],
            m[2],
            value(rows[j],i,k)
          ]);
        }
      }

      const url=URL.createObjectURL(
        new Blob(
          [
            '\ufeff',
            out.map(
              r=>r.map(cell).join(',')
            ).join('\r\n')
          ],
          {
            type:'text/csv;charset=utf-8'
          }
        )
      );

      const a=make('a');

      a.href=url;

      a.download=
        `group-history_${m[0]}_${dates[end]}.csv`;

      document.body.append(a);

      a.click();
      a.remove();

      setTimeout(
        ()=>URL.revokeObjectURL(url),
        1000
      );
    };

    scope.onchange=reset;

    [
      ...picks,metric,range,mode
    ].forEach(
      s=>s.onchange=update
    );

    scrub.oninput=inspect;

    reset();
  }

  init().catch(()=>{

    root.textContent=
      '장기 이력 데이터 미준비. 기존 대시보드 기능은 그대로 사용할 수 있습니다.';
  });

})();
