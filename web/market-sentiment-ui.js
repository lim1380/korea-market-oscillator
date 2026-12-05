'use strict';

// Read only the validated dashboard payload; no new API calls.
function sentimentScore(v) {
  return typeof v === 'number' && Number.isFinite(v) && v >= 0 && v <= 100;
}

function renderMarketDetails(d) {
  const root = $('marketComponentRows');
  root.replaceChildren();
  const markets = d.market_sentiment || {};
  const maps = ['KOSPI', 'KOSDAQ'].map(m =>
    new Map((markets[m]?.components || []).map(c => [c.name, c]))
  );
  const names = [...new Set(maps.flatMap(m => [...m.keys()]))];
  if (!names.length) {
    const tr = el('tr'), td = el('td', '시장별 구성지표 데이터 준비 중', 'sub');
    td.colSpan = 3;
    tr.append(td);
    root.append(tr);
  }
  for (const name of names) {
    const tr = el('tr');
    const label = el('th', name);
    label.scope = 'row';
    tr.append(label);
    for (const [i, map] of maps.entries()) {
      const c = map.get(name), td = el('td');
      const ok = sentimentScore(c?.score);
      td.append(el('strong', ok ? fmt(c.score, 1) : '—'));
      const bar = el('div', null, 'bar'), fill = el('span');
      fill.style.width = (ok ? c.score : 0) + '%';
      fill.style.background = i === 0 ? '#70a8fc' : '#62d1a0';
      bar.append(fill);
      td.append(bar, el('small', c ? `${c.observations}/252일` : '관측치 없음', 'sub'));
      tr.append(td);
    }
    root.append(tr);
  }
  $('marketHistoryAll').textContent = sentimentScore(d.fear) ? fmt(d.fear, 1) : '—';
  $('marketHistoryKospi').textContent = sentimentScore(markets.KOSPI?.score) ? fmt(markets.KOSPI.score, 1) : '—';
  $('marketHistoryKosdaq').textContent = sentimentScore(markets.KOSDAQ?.score) ? fmt(markets.KOSDAQ.score, 1) : '—';
  drawMarketHistory(d);
}

function drawMarketHistory(d) {
  if (!d) return;
  const {ctx, w, h} = canvas('marketHistory');
  const rows = (d.history || []).slice(-252);
  const markets = d.market_sentiment || {};
  const maps = ['KOSPI', 'KOSDAQ'].map(m =>
    new Map((markets[m]?.history || []).map(r => [r.date, r.score]))
  );
  const left = 34, right = w - 14, top = 14, bottom = h - 30;
  const x = i => left + (right - left) * i / Math.max(1, rows.length - 1);
  const y = v => bottom - (bottom - top) * v / 100;
  ctx.font = '11px system-ui';
  ctx.fillStyle = '#a0a0ae';
  for (const v of [0, 20, 40, 60, 80, 100]) {
    ctx.strokeStyle = '#30303c';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(left, y(v));
    ctx.lineTo(right, y(v));
    ctx.stroke();
    ctx.fillText(String(v), 3, y(v) + 4);
  }
  const series = [
    ['#ffd15b', r => r.fear],
    ['#70a8fc', r => maps[0].get(r.date)],
    ['#62d1a0', r => maps[1].get(r.date)]
  ];
  let any = false;
  for (const [color, get] of series) {
    const pts = rows.map((r, i) => {
      const v = get(r);
      return sentimentScore(v) ? [x(i), y(v)] : null;
    });
    if (pts.some(Boolean)) any = true;
    line(ctx, pts, color);
    // Draw singleton observations too, without joining across missing values.
    ctx.fillStyle = color;
    for (let i = 0; i < pts.length; i++) {
      if (pts[i] && ((!pts[i-1] && !pts[i+1]) || i === pts.length-1)) {
        ctx.beginPath();
        ctx.arc(pts[i][0], pts[i][1], 3, 0, 2*Math.PI);
        ctx.fill();
      }
    }
  }
  ctx.fillStyle = '#a0a0ae';
  if (!any) ctx.fillText('시장별 과거 지수 데이터 준비 중', left, top + 20);
  if (rows.length) {
    ctx.textAlign = 'left';
    ctx.fillText(date(rows[0].date), left, h - 8);
    if (rows.length > 1) {
      ctx.textAlign = 'right';
      ctx.fillText(date(rows[rows.length-1].date), right, h - 8);
    }
    ctx.textAlign = 'left';
  }
}
