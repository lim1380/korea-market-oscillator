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
  renderExtremeAnalysis(d);

  $('marketHistoryPeriod').onchange = () => drawMarketHistory(d);
  $('extremeSignal').onchange = () => renderExtremeAnalysis(d);
}

function drawMarketHistory(d) {
  if (!d) return;
  const {ctx, w, h} = canvas('marketHistory');
  const rows = marketHistoryRows(
    d, $('marketHistoryPeriod').value
  );

  $('marketHistoryRange').textContent = rows.length
    ? `${date(rows[0].date)} ~ ${date(rows[rows.length-1].date)} · ${rows.length}거래일 · 공통 0~100점 축 · 미산출 구간은 공백 표시`
    : '유효한 과거 데이터 없음';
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
function marketHistoryRows(d, period) {
  const rows = d.history || [];
  const n = Number(period);

  if ([21, 63, 126, 252].includes(n)) {
    return rows.slice(-n);
  }

  if (n !== 0) return rows.slice(-252);

  const dates = new Set();

  for (const m of ['KOSPI', 'KOSDAQ']) {
    for (const r of d.market_sentiment?.[m]?.history || []) {
      if (sentimentScore(r.score)) dates.add(r.date);
    }
  }

  const start = rows.findIndex(
    r => sentimentScore(r.fear) || dates.has(r.date)
  );

  return start < 0 ? [] : rows.slice(start);
}

function extremeZone(score) {
  if (!sentimentScore(score)) return null;

  return score < 20
    ? 'fear'
    : score >= 80
      ? 'greed'
      : 'other';
}

function extremeStats(d, signal) {
  const rows = d.history || [];

  const map = new Map(
    (d.market_sentiment?.[signal]?.history || [])
      .map(r => [r.date, r.score])
  );

  const scores = rows.map(
    r => signal === 'ALL' ? r.fear : map.get(r.date)
  );

  const groups = ['fear', 'greed'].map(zone => {
    const days = [];
    const entries = [];

    for (let i = 0; i < rows.length; i++) {
      if (extremeZone(scores[i]) !== zone) continue;

      days.push(i);

      const prev = i ? extremeZone(scores[i-1]) : null;

      if (prev !== null && prev !== zone) {
        entries.push(i);
      }
    }

    const results = [5, 21, 63].map(horizon => {
      const values = [];

      for (const i of entries) {
        const a = rows[i]?.kospi;
        const b = rows[i+horizon]?.kospi;

        if (
          !Number.isFinite(a) ||
          !Number.isFinite(b) ||
          a <= 0 || b <= 0
        ) continue;

        values.push(100 * (b/a - 1));
      }

      const n = values.length;

      return {
        n,
        avg:n
          ? values.reduce((s,v)=>s+v,0)/n
          : null,
        up:n
          ? 100*values.filter(v=>v>0).length/n
          : null
      };
    });

    return {
      zone,
      days:days.length,
      entries:entries.length,
      last:entries.length
        ? rows[entries[entries.length-1]].date
        : null,
      results
    };
  });

  const valid = rows.filter(
    (r,i)=>sentimentScore(scores[i])
  );

  return {
    groups,
    count:valid.length,
    first:valid[0]?.date,
    last:valid[valid.length-1]?.date
  };
}

function renderExtremeAnalysis(d) {
  const root = $('extremeRows');

  root.replaceChildren();

  const signal = $('extremeSignal').value;
  const stats = extremeStats(d, signal);

  $('extremeRange').textContent = stats.count
    ? `${date(stats.first)} ~ ${date(stats.last)} · 유효 점수 ${stats.count}거래일`
    : '유효 점수 없음';

  for (const g of stats.groups) {
    const tr = el('tr');

    tr.append(
      el('th', g.zone === 'fear'
        ? '극단적 공포'
        : '극단적 탐욕'),
      el('td', `${g.days}일`),
      el('td', `${g.entries}회`),
      el('td', g.last ? date(g.last) : '—')
    );

    for (const s of g.results) {
      const td = el('td');

      td.append(
        el('strong', s.n ? pct(s.avg) : '—'),
        el('small',
          `표본 ${s.n} · 상승 ${s.n ? fmt(s.up,1)+'%' : '—'}`,
          'sub')
      );

      tr.append(td);
    }

    root.append(tr);
  }
}
