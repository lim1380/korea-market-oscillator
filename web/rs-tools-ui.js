'use strict';

function rsFilterKey() {
  const p = $('rsPeriod').value;
  const local = $('rsScope').value === 'market';

  return (local ? 'rs_market' : 'rs')
    + (p === 'weighted' ? '' : '_' + p);
}

function rsFilterMatch(s, min) {
  const v = s[rsFilterKey()];

  return !min || (
    Number.isFinite(v) && v >= min
  );
}

function screenerCols() {
  const base = tab === 'vcp' ? vcpCols
    : tab === 'vcp2' ? vcp2Cols
    : tab === 'rsline' ? lineCols
    : tab === 'ipo' ? ipoCols
    : normalCols;

  const scope = $('rsScope').value === 'market'
    ? '시장' : '전체';

  const p = $('rsPeriod').value;

  const label = `선택 RS (${scope}/${
    p === 'weighted' ? '종합' : p.toUpperCase()
  })`;

  return [
    ...base.slice(0,3),
    ['rs_selected',label],
    ...base.slice(3)
  ];
}

function relativeSeries(d, points, period) {
  const rows = (d?.history || []).slice(-period);

  const map = new Map(
    points.map(p => [p[0],p[9]])
  );

  const raw = rows.map(r => map.get(r.date));

  const base = raw.find(
    v => Number.isFinite(v) && v > 0
  );

  return rows.map((r,i) => ({
    date:r.date,
    value:base && Number.isFinite(raw[i]) && raw[i] > 0
      ? raw[i]/base*100
      : null
  }));
}

function drawRelativeChart(d, points, period, stock) {
  const {ctx,w,h} = canvas('rsLineChart');

  ctx.font = '11px system-ui';
  ctx.fillStyle = '#a0a0ae';

  const note = $('rsLineNote');

  if (
    !stock || !d || !points.length
    || points.at(-1)[0] !== d.date
  ) {
    note.textContent =
      '종목을 선택하거나 최신 차트를 다시 불러오세요.';

    return;
  }

  const rows = relativeSeries(d,points,period);

  const vals = rows.map(r=>r.value)
    .filter(Number.isFinite);

  if (!vals.length) {
    note.textContent='유효 RS Line 이력 없음';
    return;
  }

  const left=42,right=w-12,top=12,bottom=h-25;

  const lo=Math.min(100,...vals);
  const hi=Math.max(100,...vals);

  const pad=Math.max((hi-lo)*.08,1);
  const min=lo-pad,max=hi+pad;

  const x=i=>left+(right-left)*i/
    Math.max(1,rows.length-1);

  const y=v=>bottom-(bottom-top)*(v-min)/(max-min);

  for(let i=0;i<=4;i++){
    const v=min+(max-min)*i/4;

    ctx.strokeStyle='#30303c';
    ctx.beginPath();
    ctx.moveTo(left,y(v));
    ctx.lineTo(right,y(v));
    ctx.stroke();
    ctx.fillText(fmt(v,1),2,y(v)+4);
  }

  ctx.strokeStyle='#777';
  ctx.setLineDash([4,3]);
  ctx.beginPath();
  ctx.moveTo(left,y(100));
  ctx.lineTo(right,y(100));
  ctx.stroke();
  ctx.setLineDash([]);

  const pts=rows.map((r,i)=>
    r.value===null ? null : [x(i),y(r.value)]
  );

  line(ctx,pts,'#62d1a0');

  ctx.fillStyle='#62d1a0';

  for(let i=0;i<pts.length;i++){
    if(
      pts[i] &&
      ((!pts[i-1]&&!pts[i+1])||i===pts.length-1)
    ){
      ctx.beginPath();
      ctx.arc(...pts[i],3,0,2*Math.PI);
      ctx.fill();
    }
  }

  ctx.fillStyle='#a0a0ae';

  ctx.fillText(date(rows[0].date),left,h-5);
  ctx.textAlign='right';
  ctx.fillText(date(rows.at(-1).date),right,h-5);
  ctx.textAlign='left';

  note.textContent=
    `${stock.name} · KOSPI 대비 · 첫 유효값 100 · `+
    `${rows.length}거래일(일별) · `+
    `결측/미확인 기업행사 당일은 공백 · 추정 수정주가`;
}
