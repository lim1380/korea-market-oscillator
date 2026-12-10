/* STEP 9-E: daily RS rotation trajectory; read-only. */
(function () {
  'use strict';

  const finite = x =>
    typeof x === 'number' && Number.isFinite(x);

  function quadrant(rs, delta) {
    if (!finite(rs) || !finite(delta))
      return '산출 제외';

    if (delta === 0)
      return '보합';

    return rs >= 50
      ? (delta > 0 ? '주도' : '둔화')
      : (delta > 0 ? '부상' : '약세');
  }

  function points(rows, sources, rx, dx, start, end, mode) {
    return Array.from(
      {length:end-start+1},
      (_,j) => {

        const i=start+j;
        const source=sources[i];
        const r=rows[i];

        const rs=r?.[rx];
        const delta=r?.[dx];

        const ok=
          ['R','O','C'].includes(source) &&
          (mode==='all'||source===mode) &&
          finite(rs) &&
          rs>=1 &&
          rs<=99 &&
          finite(delta) &&
          Math.abs(delta)<=98;

        return {
          i,
          source,
          rs:ok?rs:null,
          delta:ok?delta:null
        };
      }
    );
  }

  function segments(ps) {

    const out=[];

    let prev=null;
    let seg=null;

    for(const p of ps) {

      if(p.rs===null || p.delta===null) {
        prev=null;
        seg=null;
        continue;
      }

      if(
        !prev ||
        p.i!==prev.i+1 ||
        p.source!==prev.source
      ) {
        seg=[];
        out.push(seg);
      }

      seg.push(p);
      prev=p;
    }

    return out;
  }

  if(typeof module!=='undefined' && module.exports) {
    module.exports={quadrant,points,segments};
    return;
  }

  const root=document.getElementById('rotationHistory');

  if(!root)return;

  const src={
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

  const make=(tag,text,cl)=>{

    const n=document.createElement(tag);

    if(text!=null)n.textContent=text;
    if(cl)n.className=cl;

    return n;
  };

  const svgEl=(tag,attrs,text)=>{

    const n=document.createElementNS(
      'http://www.w3.org/2000/svg',
      tag
    );

    Object.entries(attrs).forEach(
      ([k,v])=>n.setAttribute(k,String(v))
    );

    if(text!=null)n.textContent=text;

    return n;
  };

  const fmt=v=>finite(v)
    ?v.toLocaleString(
      'ko-KR',
      {maximumFractionDigits:2}
    )
    :'—';

  const get=async name=>{

    const r=await fetch(
      'data/group-history/'+name,
      {cache:'no-store'}
    );

    if(!r.ok)
      throw Error('이력 파일 조회 실패');

    return r.json();
  };

  async function init(){

    const idx=await get('index.json');

    const {
      dates,
      sources,
      groups,
      metrics
    }=idx;

    if(
      idx.schema_version!==1 ||
      !dates.length ||
      dates.length!==sources.length ||
      !sources.every(s=>Object.hasOwn(src,s))
    )
      throw Error('이력 스키마 오류');

    const key=k=>{

      const n=metrics.findIndex(
        m=>m[0]===k
      );

      if(n<0)
        throw Error('지표 누락: '+k);

      return n;
    };

    const cache=new Map();

    let seq=0;
    let current=null;

    async function load(g){

      if(
        !/^[a-f0-9]{20}-[a-f0-9]{16}\.json$/
          .test(g.file)
      )
        throw Error('잘못된 파일명');

      if(!cache.has(g.file)){

        const d=await get(g.file);

        if(
          d.id!==g.id ||
          !Array.isArray(d.rows) ||
          d.rows.length!==dates.length ||
          !d.rows.every(
            r=>r===null||(
              Array.isArray(r) &&
              r.length===metrics.length &&
              r.every(v=>v===null||finite(v))
            )
          )
        )
          throw Error('그룹 데이터 오류');

        cache.set(g.file,d.rows);
      }

      return cache.get(g.file);
    }

    root.replaceChildren();

    root.append(make(
      'div',
      `기준 ${idx.market_date} · RS 순위 vs RS 변화(p) · 기존 저장 지표 사용(별도 커버리지 재필터 없음). 실제 순매수 및 표준 RRG 아님. 과거 현재 분류 재구성값은 시점별 분류 아님.`,
      'sub'
    ));

    const controls=make(
      'div',null,'filters'
    );

    root.append(controls);

    function option(v,t){

      const o=make('option',t);
      o.value=v;

      return o;
    }

    function select(label,opts){

      const w=make(
        'label',label+' ','filterlabel'
      );

      const s=make('select');

      s.setAttribute('aria-label',label);

      opts.forEach(
        ([v,t])=>s.append(option(v,t))
      );

      w.append(s);
      controls.append(w);

      return s;
    }

    const scope=select('궤적 분류',[
      ['sector','업종'],
      ['active','테마 ACTIVE'],
      ['core','CORE'],
      ['supply','SUPPLY'],
      ['rd','R&D'],
      ['all','ALL']
    ]);

    scope.value='active';

    const picks=[1,2,3].map(
      n=>select('궤적 그룹 '+n,[])
    );

    const period=select(
      '궤적 RS 기간',
      ['1m','3m','6m','12m'].map(
        p=>[p,p.toUpperCase()]
      )
    );

    const lag=select(
      '궤적 변화 기간',
      [
        ['5','5거래일'],
        ['21','21거래일']
      ]
    );

    const range=select(
      '궤적 길이',
      [5,10,21,63,126,252].map(
        n=>[String(n),n+'거래일']
      )
    );

    range.value='21';

    const mode=select('궤적 자료',[
      ['all','모든 출처'],
      ['R',src.R],
      ['O',src.O],
      ['C',src.C]
    ]);

    const csv=make('button','궤적 CSV');

    csv.type='button';
    csv.disabled=true;

    controls.append(csv);

    const end=make('input');

    end.type='range';
    end.min='0';
    end.max=String(dates.length-1);
    end.value=end.max;
    end.step='1';
    end.style.width='100%';

    end.setAttribute(
      'aria-label',
      '궤적 종료 거래일'
    );

    const status=make('div',null,'sub');
    const chart=make('div');
    const detail=make('div',null,'sub');

    root.append(
      end,status,chart,detail
    );

    function reset(){

      const list=groups
        .filter(g=>g.scope===scope.value)
        .sort(
          (a,b)=>a.name.localeCompare(
            b.name,'ko'
          )
        );

      picks.forEach((s,j)=>{

        s.replaceChildren(
          option('','선택 안 함')
        );

        list.forEach(
          g=>s.append(option(g.id,g.name))
        );

        const preferred=[
          '양자내성암호(PQC)',
          'HBM',
          '전력기기'
        ][j];

        s.value=scope.value==='active'
          ?(
            list.find(g=>g.name===preferred)?.id ||
            (j===0?list[0]?.id||'':'')
          )
          :(j===0?list[0]?.id||'':'');
      });

      update();
    }

    async function update(){

      const ticket=++seq;

      current=null;
      csv.disabled=true;

      chart.replaceChildren();
      detail.replaceChildren();

      status.textContent='조회 중';

      try{

        const selected=[
          ...new Set(
            picks.map(s=>s.value)
              .filter(Boolean)
          )
        ].map(
          id=>groups.find(g=>g.id===id)
        );

        if(!selected.length){

          status.textContent=
            '그룹을 선택하세요.';

          return;
        }

        const rows=await Promise.all(
          selected.map(load)
        );

        if(ticket!==seq)return;

        const stop=Number(end.value);

        const start=Math.max(
          0,
          stop-Number(range.value)+1
        );

        const rx=key('rs_'+period.value);

        const dx=key(
          'rs_'+period.value+'_d'+lag.value
        );

        const all=rows.map(
          r=>points(
            r,sources,rx,dx,
            start,stop,mode.value
          )
        );

        const valid=all.flat().filter(
          p=>p.rs!==null
        );

        current={
          selected,
          rows,
          all,
          start,
          stop,
          rx,
          dx,
          period:period.value,
          lag:lag.value
        };

        csv.disabled=false;

        status.textContent=
          `${dates[start]} ~ ${dates[stop]} · RS ${period.value.toUpperCase()} / Δ${lag.value}일 · 유효 좌표 ${valid.length}개`;

        if(!valid.length){

          chart.append(make(
            'div',
            '산출 가능한 좌표가 없습니다.',
            'sub'
          ));

          return;
        }

        const W=900;
        const H=430;
        const L=65;
        const R=28;
        const T=25;
        const B=46;

        const cap=Math.max(
          10,
          Math.ceil(
            Math.max(
              ...valid.map(
                p=>Math.abs(p.delta)
              )
            )/10
          )*10
        );

        const x=v=>
          L+(W-L-R)*v/100;

        const y=v=>
          T+(H-T-B)*(cap-v)/(2*cap);

        const svg=svgEl(
          'svg',
          {
            viewBox:`0 0 ${W} ${H}`,
            role:'img',
            'aria-label':'일별 RS 이동 궤적',
            style:'width:100%;height:auto;display:block'
          }
        );

        for(const [
          a,b,c,d,label,color
        ] of [
          [0,50,0,cap,'부상','#e3b64c'],
          [50,100,0,cap,'주도','#35bd91'],
          [0,50,-cap,0,'약세','#70a8fc'],
          [50,100,-cap,0,'둔화','#ef7676']
        ]){

          svg.append(
            svgEl('rect',{
              x:x(a),
              y:y(d),
              width:x(b)-x(a),
              height:y(c)-y(d),
              fill:color,
              opacity:.09
            }),

            svgEl('text',{
              x:x(a)+8,
              y:y(d)+17,
              fill:color,
              'font-size':13
            },label)
          );
        }

        for(const v of [0,25,50,75,100]){

          svg.append(
            svgEl('line',{
              x1:x(v),
              x2:x(v),
              y1:T,
              y2:H-B,
              stroke:'currentColor',
              opacity:v===50?.55:.12
            }),

            svgEl('text',{
              x:x(v),
              y:H-25,
              fill:'currentColor',
              'font-size':12,
              'text-anchor':'middle'
            },v)
          );
        }

        for(const v of [
          -cap,-cap/2,0,cap/2,cap
        ]){

          svg.append(
            svgEl('line',{
              x1:L,
              x2:W-R,
              y1:y(v),
              y2:y(v),
              stroke:'currentColor',
              opacity:v===0?.55:.12
            }),

            svgEl('text',{
              x:L-8,
              y:y(v)+4,
              fill:'currentColor',
              'font-size':12,
              'text-anchor':'end'
            },fmt(v))
          );
        }

        svg.append(svgEl(
          'text',
          {
            x:W/2,
            y:H-5,
            fill:'currentColor',
            'font-size':12,
            'text-anchor':'middle'
          },
          'RS 순위 →'
        ));

        const defs=svgEl('defs',{});

        svg.append(defs);

        all.forEach((ps,j)=>{

          const marker=svgEl(
            'marker',
            {
              id:'rh-arrow-'+j,
              viewBox:'0 0 10 10',
              refX:9,
              refY:5,
              markerWidth:5,
              markerHeight:5,
              orient:'auto'
            }
          );

          marker.append(svgEl(
            'path',
            {
              d:'M0 0 L10 5 L0 10 Z',
              fill:colors[j]
            }
          ));

          defs.append(marker);

          for(const seg of segments(ps)){

            if(seg.length>1){

              svg.append(svgEl(
                'polyline',
                {
                  points:seg.map(
                    p=>`${x(p.rs)},${y(p.delta)}`
                  ).join(' '),

                  fill:'none',
                  stroke:colors[j],
                  'stroke-width':2,

                  'stroke-dasharray':
                    seg[0].source==='R'
                      ?'5 4'
                      :'none',

                  'marker-end':
                    `url(#rh-arrow-${j})`
                }
              ));
            }

            seg.forEach((p,k)=>{

              const dot=svgEl(
                'circle',
                {
                  cx:x(p.rs),
                  cy:y(p.delta),

                  r:k===seg.length-1?4:2.2,

                  fill:p.source==='R'
                    ?'none'
                    :colors[j],

                  stroke:colors[j],

                  opacity:k===seg.length-1
                    ?1
                    :.6,

                  'data-day':dates[p.i],
                  'data-source':p.source
                }
              );

              dot.append(svgEl(
                'title',
                {},
                `${selected[j].name} · ${dates[p.i]} · ${src[p.source]} · RS ${p.rs} / Δ ${p.delta} · ${quadrant(p.rs,p.delta)}`
              ));

              svg.append(dot);
            });
          }

          const p=ps.at(-1);

          const r=rows[j][stop];

          const permitted=(
            mode.value==='all'||
            mode.value===sources[stop]
          );

          const text=
            `${selected[j].name} · ${dates[stop]} ${src[sources[stop]]} · RS ${fmt(p.rs)} / Δ ${fmt(p.delta)}p · ${quadrant(p.rs,p.delta)} · 거래대금 비중 ${fmt(permitted?r?.[key('share')]:null)}% · RS80 ${fmt(permitted?r?.[key('rs80')]:null)}%`;

          const n=make('div',text);

          n.style.color=colors[j];

          detail.append(n);
        });

        chart.append(
          svg,

          make(
            'div',
            '점선·빈 점 R / 실선·채운 점 O / C 단독점 · 화살표는 연결 구간의 진행 방향. 누락 및 출처 변경 시 연결하지 않음. 종료일이 미산출이면 산출 제외 표시.',
            'sub'
          )
        );

      }catch(e){

        if(ticket===seq){

          status.textContent=
            '궤적 조회 실패: '+e.message;
        }
      }
    }

    csv.onclick=()=>{

      if(!current)return;

      const {
        selected,
        all,
        period,
        lag
      }=current;

      const cell=v=>{

        let s=v==null?'':String(v);

        if(
          typeof v==='string' &&
          /^[=+\-@\t\r\n]/.test(s)
        )
          s="'"+s;

        return '"'+s.replace(/"/g,'""')+'"';
      };

      const out=[[
        'date',
        'source',
        'scope',
        'group',
        'rs_period',
        'delta_days',
        'rs',
        'delta',
        'quadrant'
      ]];

      all.forEach((ps,j)=>

        ps.forEach(p=>out.push([
          dates[p.i],
          src[p.source],
          selected[j].scope,
          selected[j].name,
          period,
          lag,
          p.rs,
          p.delta,
          quadrant(p.rs,p.delta)
        ]))
      );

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
        `rotation_${period}_${lag}_${dates[current.stop]}.csv`;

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
      ...picks,
      period,
      lag,
      range,
      mode,
      end
    ].forEach(
      s=>s.onchange=update
    );

    reset();
  }

  init().catch(()=>{

    root.textContent=
      '일별 자금순환 이력 미준비. 기존 대시보드는 계속 사용할 수 있습니다.';
  });

})();
