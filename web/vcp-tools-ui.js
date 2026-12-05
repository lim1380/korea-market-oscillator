'use strict';

const vcp2Labels = {
  FORMING:'수축 형성 중',
  TIGHT:'타이트 수축',
  READY:'돌파 준비',
  BREAKOUT_CONFIRMED:'거래량 동반 돌파',
  BREAKOUT_UNCONFIRMED:'거래량 부족·미확인 돌파',
  ABOVE_AT_CONFIRMATION:'확정 시 상회',
  HOLDING:'피벗 상회 유지',
  RETEST:'피벗 재시험',
  EXTENDED:'과도한 이격',
  FAILED_BREAKOUT:'돌파 실패',
  BROKEN_BASE:'구조 훼손',
  STALE:'오래된 패턴'
};

const vcp2Cols = [
  ['name','종목'],
  ['code','코드'],
  ['market','시장'],
  ['rs','RS'],
  ['v2_score','품질 점수'],
  ['v2_status','상태'],
  ['v2_quality','품질 조건'],
  ['v2_depth','수축 폭'],
  ['v2_pivot','피벗(원)'],
  ['v2_gap','피벗 대비(%)'],
  ['v2_dry','건조도'],
  ['v2_leg_volume','수축 거래량 비율'],
  ['v2_value20','20일 평균 거래대금(억)'],
  ['v2_event','관측일'],
  ['v2_origin','관측 유형'],
  ['v2_ratio','돌파 거래량 배수']
];

function vcp2Value(s,k) {
  const p=s.vcp_v2, t=s.vcp_state, q=s.vcp_score;

  if (!p || !t || !q) return null;

  return ({
    v2_score:q.total,
    v2_status:vcp2Labels[t.status] || t.status,

    v2_quality:
      `${Object.values(p.quality_flags).filter(Boolean).length}/5`,

    v2_depth:
      p.legs.map(l=>fmt(l.depth,1)+'%').join(' → '),

    v2_pivot:t.pivot,
    v2_gap:t.distance_pct,
    v2_dry:p.dry_ratio,
    v2_leg_volume:p.leg_volume_ratio,
    v2_value20:p.avg_value20_eok,
    v2_event:t.event_date,

    v2_origin:
      t.event_type==='cross'?'돌파':
      t.event_type==='already_above'?'확정 시 상회':null,

    v2_ratio:t.event_volume_ratio
  })[k] ?? null;
}

function vcp2Match(s) {
  if (!s.vcp_v2 || !s.vcp_state || !s.vcp_score)
    return false;

  const f=$('vcp2State').value;

  return (!f || s.vcp_state.status===f) &&
    (!$('onlyCandidate').checked ||
      s.vcp_v2.quality_pass===true);
}

function vcp2Format(k,x) {
  if (x==null) return '—';

  if (k==='v2_event') return date(x);
  if (k==='v2_gap') return pct(x);
  if (k==='v2_pivot') return fmt(x,2);
  if (k==='v2_score') return fmt(x,1);

  if (typeof x==='number') return fmt(x,2);

  return String(x);
}

function drawVcp2Detail(d,points,stock) {
  const panel=$('vcp2Detail');

  const s=stock && d?.stocks?.find(
    r=>r.key===stock.key
  );

  const p=s?.vcp_v2;
  const t=s?.vcp_state;
  const q=s?.vcp_score;

  panel.hidden=!(p && t && q);

  if (panel.hidden) return;

  const note=$('vcp2Note');
  const summary=$('vcp2Breakdown');

  const {ctx,w,h}=canvas('vcp2Chart');

  const labels={
    structure:'구조',
    tight:'타이트함',
    volume:'거래량',
    proximity:'피벗',
    strength:'RS',
    liquidity:'유동성'
  };

  const weights={
    structure:30,
    tight:20,
    volume:20,
    proximity:15,
    strength:10,
    liquidity:5
  };

  summary.textContent=
    `${s.name} · ${vcp2Labels[t.status]||t.status} · `+
    `${fmt(q.total,1)}/100점 · `+
    `품질 ${vcp2Value(s,'v2_quality')} · `+
    Object.keys(weights).map(
      k=>`${labels[k]} ${fmt(q.parts[k],1)}/${weights[k]}`
    ).join(' · ');

  const rows=points.slice(-90);

  const dates=(d.history||[]).slice(-90)
    .map(r=>r.date);

  if (
    p.as_of!==d.date ||
    t.as_of!==d.date ||
    rows.length!==90 ||
    dates.length!==90 ||
    rows.some((r,i)=>
      r[0]!==dates[i] ||
      !Number.isFinite(r[4]) ||
      r[4]<=0
    )
  ) {
    note.textContent=
      '최신 90거래일 차트를 불러오는 중이거나 데이터가 일치하지 않습니다.';
    return;
  }

  const pos=new Map(
    dates.map((day,i)=>[day,i])
  );

  if (
    p.legs.some(l=>
      !pos.has(l.high_date) ||
      !pos.has(l.low_date)
    )
  ) {
    note.textContent='수축 구간 날짜 불일치';
    return;
  }

  const vals=[
    ...rows.map(r=>r[4]),
    ...p.legs.flatMap(l=>[l.high,l.low]),
    t.pivot,
    t.support
  ];

  const lo=Math.min(...vals);
  const hi=Math.max(...vals);

  const pad=Math.max(
    (hi-lo)*.08,hi*.005
  );

  const min=lo-pad,max=hi+pad;
  const left=10,right=w-68;
  const top=24,bottom=h-28;

  const x=i=>left+
    (right-left)*i/(rows.length-1);

  const y=v=>bottom-
    (bottom-top)*(v-min)/(max-min);

  ctx.font='11px system-ui';
  ctx.fillStyle='#a0a0ae';

  for(let i=0;i<=4;i++){
    const v=min+(max-min)*i/4;

    ctx.strokeStyle='#30303c';
    ctx.beginPath();
    ctx.moveTo(left,y(v));
    ctx.lineTo(right,y(v));
    ctx.stroke();

    ctx.fillText(fmt(v),right+4,y(v)+4);
  }

  // Draw actual contraction high/low regions.
  for(const [i,l] of p.legs.entries()){
    const a=x(pos.get(l.high_date));
    const b=x(pos.get(l.low_date));

    ctx.fillStyle='#70a8fc22';

    ctx.fillRect(
      a,y(l.high),
      b-a,y(l.low)-y(l.high)
    );

    line(
      ctx,
      [[a,y(l.high)],[b,y(l.low)]],
      '#70a8fc'
    );

    ctx.fillStyle='#ffd15b';

    ctx.fillText(
      `T${i+1} ${fmt(l.depth,1)}%`,
      a,Math.max(12,y(l.high)-5)
    );
  }

  // Draw the daily adjusted close series.
  line(
    ctx,
    rows.map((r,i)=>[x(i),y(r[4])]),
    '#62d1a0'
  );

  // Draw pivot and structural support.
  for(const [v,color,label] of [
    [t.pivot,'#ffd15b','피벗'],
    [t.support,'#70a8fc','최종 저점']
  ]){
    ctx.setLineDash([4,3]);

    line(
      ctx,
      [[left,y(v)],[right,y(v)]],
      color
    );

    ctx.setLineDash([]);

    ctx.fillStyle=color;

    ctx.fillText(
      label+' '+fmt(v,2),
      left+3,Math.max(12,y(v)-4)
    );
  }

  // Mark observed breakout and failure dates.
  for(const [day,color,label] of [
    [
      t.event_date,
      '#ffd15b',
      t.event_type==='cross'?'돌파':'확정 상회'
    ],
    [t.failure_date,'#ef7676','실패']
  ]){
    if(!pos.has(day))continue;

    const i=pos.get(day);
    const px=x(i),py=y(rows[i][4]);

    ctx.setLineDash([3,3]);

    line(
      ctx,
      [[px,top],[px,bottom]],
      color
    );

    ctx.setLineDash([]);

    ctx.fillStyle=color;
    ctx.beginPath();
    ctx.arc(px,py,4,0,2*Math.PI);
    ctx.fill();

    ctx.fillText(
      label,
      Math.max(left,Math.min(px,right-60)),
      top-5
    );
  }

  ctx.fillStyle='#a0a0ae';

  ctx.fillText(date(dates[0]),left,h-5);

  ctx.textAlign='right';
  ctx.fillText(date(dates.at(-1)),right,h-5);
  ctx.textAlign='left';

  note.textContent=
    `일별 종가(녹색) · 실제 수축 고점/저점(파랑) · `+
    (t.event_date
      ? `${vcp2Value(s,'v2_origin')} 관측일 ${date(t.event_date)} · `
      : '')+
    `피벗 대비 ${pct(t.distance_pct)} · `+
    `추정 수정주가 · 현재 패턴 재구성, 매매 신호 아님`;
}
