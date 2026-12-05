/* Public display only. The desktop sends an aggregate snapshot; QQ identities never enter this page. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const board = $('board'), chart = $('chart'), rows = new Map();
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let current = null, pollId = '', frame = 0, scale = 5, step = 64;
  let renderedPeople = 0, renderedTotal = 0;
  const format = value => Math.round(value).toLocaleString('zh-CN');
  const ease = t => 1 - Math.pow(1 - t, 3);

  function niceScale(value) {
    const raw = Math.max(5, value * 1.12);
    const magnitude = Math.pow(10, Math.floor(Math.log10(raw)));
    const fraction = raw / magnitude;
    const rounded = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find(n => n >= fraction) || 10;
    return rounded * magnitude;
  }

  function rowFor(option) {
    if (rows.has(option.code)) return rows.get(option.code);
    const element = document.createElement('div');
    element.className = 'poll-row';
    element.dataset.code = option.code;
    // Every value from settings is assigned with textContent below.
    element.innerHTML = '<span class="rank"></span><div class="option"><span class="code"></span><span class="label"></span></div><div class="track"><div class="bar"></div></div><span class="count"></span>';
    $('rows').appendChild(element);
    const row = {element, count: 0, rank: element.querySelector('.rank'),
      code: element.querySelector('.code'), label: element.querySelector('.label'),
      bar: element.querySelector('.bar'), number: element.querySelector('.count')};
    rows.set(option.code, row);
    return row;
  }

  function layout() {
    if (!current) return;
    const count = current.options.length;
    // Fit all 26 choices on the canvas; short polls keep generous spacing.
    const available = Math.max(count * 26, window.innerHeight - 350);
    step = Math.min(72, available / Math.max(1, count));
    chart.style.height = (step * count) + 'px';
    board.classList.toggle('compact', step < 40);
    board.style.setProperty('--label-size', Math.min(23, Math.max(14, step * .42)) + 'px');
    board.style.setProperty('--count-size', Math.min(27, Math.max(15, step * .48)) + 'px');
    const order = new Map(current.options.map((o, i) => [o.code, i]));
    const ranked = [...current.options].sort((a, b) => b.count - a.count || order.get(a.code) - order.get(b.code));
    ranked.forEach((option, index) => {
      const row = rows.get(option.code);
      row.rank.textContent = String(index + 1).padStart(2, '0');
      row.element.style.height = Math.max(18, step - (step < 40 ? 4 : 10)) + 'px';
      row.element.style.transform = 'translateY(' + (index * step) + 'px)';
      row.element.classList.toggle('leader', index === 0 && option.count > 0);
      row.element.dataset.rank = index + 1;
    });
    // Very wide stage screens have little vertical space; scale the complete board to fit.
    const fit = Math.min(1, Math.max(1, window.innerHeight - 48) / board.offsetHeight);
    board.style.transform = 'translate(-50%, -50%) scale(' + fit + ')';
  }

  function drawTicks() {
    const nodes = $('ticks').children;
    for (let i = 0; i < 5; i++) nodes[i].textContent = format(scale * i / 4);
    chart.dataset.scale = scale.toFixed(2);
  }
  for (let i = 0; i < 5; i++) {
    const tick = document.createElement('span');
    tick.className = 'tick'; tick.style.left = (i * 25) + '%';
    $('ticks').appendChild(tick);
  }

  function animate() {
    cancelAnimationFrame(frame);
    const start = performance.now(), fromScale = scale;
    const targetScale = niceScale(Math.max(0, ...current.options.map(o => o.count)));
    const fromPeople = renderedPeople, fromTotal = renderedTotal;
    const values = current.options.map(o => ({row: rows.get(o.code), from: rows.get(o.code).count, to: o.count}));
    const targetPeople = current.participants, targetTotal = current.total_votes;
    function paint(now) {
      const progress = reducedMotion ? 1 : Math.min(1, (now - start) / 850);
      const t = ease(progress);
      scale = fromScale + (targetScale - fromScale) * t;
      for (const {row, from, to} of values) {
        row.count = from + (to - from) * t;
        row.bar.style.width = Math.max(0, Math.min(100, row.count / scale * 100)) + '%';
        row.number.textContent = format(row.count);
      }
      renderedPeople = fromPeople + (targetPeople - fromPeople) * t;
      renderedTotal = fromTotal + (targetTotal - fromTotal) * t;
      $('people').textContent = format(renderedPeople);
      $('total').textContent = format(renderedTotal);
      drawTicks();
      if (progress < 1) frame = requestAnimationFrame(paint);
    }
    frame = requestAnimationFrame(paint);
  }

  function clock() {
    if (!current) return;
    if (current.phase === 'closed') { $('clock').textContent = '投票已结束 · 最终结果'; return; }
    if (current.phase === 'pending') { $('clock').textContent = '等待开始'; return; }
    $('clock').textContent = '实时更新中';
  }

  window.setStagePoll = payload => {
    if (!payload) {
      current = null; board.hidden = true; cancelAnimationFrame(frame); return;
    }
    if (!Array.isArray(payload.options) || !payload.options.length) return;
    const fresh = payload.id !== pollId;
    if (fresh) {
      cancelAnimationFrame(frame); rows.clear(); $('rows').replaceChildren();
      scale = 5; renderedPeople = renderedTotal = 0; pollId = payload.id;
    }
    current = payload;
    board.hidden = false;
    board.dataset.phase = payload.phase;
    const codes = new Set(payload.options.map(o => o.code));
    for (const [code, row] of rows) if (!codes.has(code)) { row.element.remove(); rows.delete(code); }
    for (const option of payload.options) {
      const row = rowFor(option);
      row.code.textContent = option.code;
      row.label.textContent = option.text;
      row.label.title = option.text;
    }
    $('title').textContent = payload.settings.title;
    $('statusText').textContent = ({open: 'LIVE', pending: 'READY', closed: 'FINAL'})[payload.phase] || '';
    $('subtitle').textContent = '实时票数排名';
    $('instruction').textContent = '在 QQ 群中发送对应选项投票';
    layout(); animate(); clock();
  };
  window.addEventListener('resize', layout);
  // Keep hidden canvases idle. Clock updates do not recreate or animate chart rows.
  setInterval(() => { if (current && !document.hidden) clock(); }, 500);
})();
