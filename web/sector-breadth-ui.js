'use strict';

function renderSectorBreadth(d) {
  const root = $('sectorBreadth');
  if (!root) return;

  const metrics = [
    ['rs80', 'RS 80 이상'],
    ['rs90', 'RS 90 이상'],
    ['price_high_52w', '52주 신고가'],
    ['rs_line_high_52w', 'RS Line 신고가'],
    ['above_ma50', '50일선 상회'],
    ['above_ma200', '200일선 상회']
  ];

  const modes = [
    ['current', '현재 비율 순'],
    ['d5', '1주 변화량 순'],
    ['d21', '1개월 변화량 순'],
    ['vcp', 'VCP READY 수 순'],
    ['active', '거래 중 종목 수 순']
  ];

  const valid = x =>
    typeof x === 'number' && Number.isFinite(x);

  const selected = (attr, options, fallback) => {
    const x = root.querySelector(`[${attr}]`)?.value;

    return options.some(
      ([key]) => key === x
    ) ? x : fallback;
  };

  const metric = selected(
    'data-breadth-metric', metrics, 'rs80'
  );

  const mode = selected(
    'data-breadth-sort', modes, 'd5'
  );

  root.replaceChildren();

  const rows = (d?.sectors ?? []).filter(
    g => g.breadth?.metrics
  );

  if (!rows.length) {
    root.textContent = '업종 확산도 데이터 없음';
    return;
  }

  const control = (
    options, value, attr, label
  ) => {
    const s = el('select');

    s.setAttribute(attr, '');
    s.setAttribute('aria-label', label);

    for (const [key, text] of options) {
      const o = el('option', text);
      o.value = key;
      s.append(o);
    }

    s.value = value;
    s.onchange = () => renderSectorBreadth(d);

    root.append(s);
  };

  control(
    metrics,
    metric,
    'data-breadth-metric',
    '확산도 지표'
  );

  control(
    modes,
    mode,
    'data-breadth-sort',
    '확산도 정렬'
  );

  const now = g =>
    g.breadth.metrics[metric];

  const old = (g, lag) =>
    g.breadth_changes?.[lag]?.prior
      ?.metrics?.[metric];

  const change = (g, lag) =>
    g.breadth_changes?.[lag]
      ?.delta_pp?.[metric];

  const pick = g => ({
    current: now(g)?.pct,
    d5: change(g, '5'),
    d21: change(g, '21'),
    vcp: g.breadth.vcp_ready_count,
    active: g.breadth.active_count
  })[mode];

  const compare = (a,b) => {
    if (!valid(a)) return valid(b) ? 1 : 0;
    if (!valid(b)) return -1;

    return b-a;
  };

  rows.sort((a,b) =>
    compare(pick(a),pick(b)) ||
    compare(now(a)?.pct,now(b)?.pct) ||
    a.sector.localeCompare(b.sector,'ko')
  );

  const ratio = x =>
    valid(x) ? `${fmt(x,2)}%` : '—';

  const signed = x =>
    valid(x)
      ? `${x>0?'+':''}${fmt(x,2)}%p`
      : '—';

  const count = x =>
    valid(x) ? fmt(x) : '—';

  const anchor = lag => rows.find(
    g => g.breadth_changes?.[lag]?.date
  )?.breadth_changes[lag].date;

  const label = metrics.find(
    ([key]) => key === metric
  )[1];

  root.append(el(
    'div',
    `${label} · 현재 ${date(d.date)} · 5거래일 전 ${date(anchor('5'))} · 21거래일 전 ${date(anchor('21'))} · 현재 산출 ${rows.filter(g=>valid(now(g)?.pct)).length}/${rows.length}개`,
    'sub'
  ));

  const wrap = el('div', null, 'tablewrap');
  const t = el('table');
  const h = el('tr');

  const others = metrics.filter(
    ([key]) => key !== metric
  );

  [
    '업종',
    '현재 비율',
    '5일 전',
    'Δ1W(%p)',
    '21일 전',
    'Δ1M(%p)',
    '충족/유효 종목',
    '커버리지',
    '거래 중 종목',
    'VCP READY',
    ...others.map(([,label]) => label)
  ].forEach(x => h.append(el('th',x)));

  t.append(h);

  for (const g of rows) {
    const r = el('tr');
    const q = now(g);

    const deltaCell = lag => {
      const v = change(g,lag);

      return el(
        'td',
        signed(v),
        v>0?'up':v<0?'down':''
      );
    };

    const sample = q &&
      valid(q.hits) && valid(q.valid)

      ? `${count(q.hits)}/${count(q.valid)}`
      : '—';

    r.append(
      el('td',g.sector,'name'),
      el('td',ratio(q?.pct)),
      el('td',ratio(old(g,'5')?.pct)),
      deltaCell('5'),
      el('td',ratio(old(g,'21')?.pct)),
      deltaCell('21'),
      el('td',sample),
      el('td',ratio(q?.coverage_pct)),
      el('td',count(g.breadth.active_count)),
      el('td',count(g.breadth.vcp_ready_count))
    );

    for (const [key] of others) {
      r.append(el(
        'td',
        ratio(g.breadth.metrics[key]?.pct)
      ));
    }

    t.append(r);
  }

  wrap.append(t);
  root.append(wrap);

  root.append(el(
    'div',
    '현재 업종 분류 기준 · 거래 중 보통주 · 유효 종목 5개 이상 및 커버리지 80% 이상인 비율만 표시 · 비교 시점별 유효 종목은 다를 수 있음 · 52주 신고가는 직전 252거래일 추정 수정종가 돌파 · RS Line은 KOSPI 대비 · VCP READY는 현재 후보 수 · —는 미산출',
    'sub'
  ));
}
