/* Monthly archives are fetched only for an explicit browse or archive search. */
window.NewsArchive = (() => {
  const pageSize = 20;
  const monthKey = /^\d{4}-(0[1-9]|1[0-2])$/;
  const knownCounts = new Map();
  const archives = new Map();
  const openMonths = new Set();
  const matchOverrides = new Map();
  const pages = new Map();
  const pending = [];
  let activeRequests = 0;
  let indexStatus = 'loading';
  let context, visibleMonths = [], lastCurrent, lastFilter, lastSort;
  let matchDefault = true;

  const retained = items => window.RetentionUI ? RetentionUI.filterNews(items) : (items || []);
  const visible = month => !window.RetentionUI || RetentionUI.monthVisible(month);
  function pruneCaches() {
    for (const month of knownCounts.keys()) if (!visible(month)) knownCounts.delete(month);
    for (const [month, archive] of archives) {
      if (!visible(month)) archives.delete(month);
      else if (archive.state === 'ready') archive.items = retained(archive.items);
    }
    for (const collection of [openMonths, matchOverrides, pages]) {
      for (const month of collection.keys()) if (!visible(month)) collection.delete(month);
    }
  }

  function repaint() {
    // A late fetch must not replace a different channel or its detail screen.
    if (context && context.list.querySelector('.archive-view')) context.onRender();
  }

  function setIndex(index) {
    if (!index || !Array.isArray(index.months)) {
      indexStatus = 'error';
    } else {
      knownCounts.clear();
      for (const entry of index.months) {
        if (monthKey.test(entry.month) && visible(entry.month)) knownCounts.set(entry.month, Number(entry.total) || 0);
      }
      indexStatus = 'ready';
    }
    repaint();
  }

  async function retryIndex() {
    indexStatus = 'loading';
    repaint();
    try {
      const response = await fetch('archive/index.json', {cache:'no-cache'});
      if (!response.ok) throw new Error('Index unavailable');
      setIndex(await response.json());
    } catch {
      setIndex(null);
    }
  }

  async function load(month) {
    activeRequests++;
    try {
      const response = await fetch('archive/' + month + '.json', {cache:'no-cache'});
      if (!response.ok) throw new Error('Archive unavailable');
      const data = await response.json();
      if (!Array.isArray(data.items)) throw new Error('Invalid archive');
      if (visible(month)) archives.set(month, {state:'ready', items:retained(data.items)});
      else archives.delete(month);
    } catch {
      if (visible(month)) archives.set(month, {state:'error'});
    } finally {
      activeRequests--;
      pump();
      repaint();
    }
  }

  function pump() {
    while (activeRequests < 3 && pending.length) {
      const month = pending.shift();
      if (visible(month)) load(month); else archives.delete(month);
    }
  }

  function requestMonth(month) {
    if (!visible(month) || !knownCounts.has(month) || archives.has(month)) return;
    archives.set(month, {state:'loading'});
    pending.push(month);
    pump();
  }

  function hasFilter() {
    return !!(context.query.trim() || context.category || context.country !== 'GLOBAL');
  }

  function isOpen(month) {
    if (hasFilter()) return matchOverrides.get(month) ?? matchDefault;
    return openMonths.has(month);
  }

  function setOpen(month, open) {
    if (hasFilter()) matchOverrides.set(month, open);
    else if (open) openMonths.add(month);
    else openMonths.delete(month);
    if (open && (!hasFilter() || context.scope === 'all')) requestMonth(month);
  }

  function expandAll() {
    matchDefault = true;
    visibleMonths.forEach(month => setOpen(month, true));
    repaint();
  }

  function collapseAll() {
    matchDefault = false;
    visibleMonths.forEach(month => setOpen(month, false));
    repaint();
  }

  function handleClick(event) {
    const button = event.target.closest('button');
    if (!button || !button.closest('.archive-view')) return;
    const month = button.closest('[data-month]')?.dataset.month;
    const action = button.dataset.archiveAction;
    if (button.hasAttribute('data-month-btn')) {
      setOpen(month, !isOpen(month));
    } else if (action === 'full') {
      requestMonth(month);
    } else if (action === 'retry') {
      archives.delete(month);
      requestMonth(month);
    } else if (action === 'retry-index') {
      retryIndex();
      return;
    } else if (action === 'retry-search') {
      for (const [key, archive] of archives) {
        if (archive.state === 'error') { archives.delete(key); requestMonth(key); }
      }
    } else if (action === 'next' || action === 'prev') {
      pages.set(month, (pages.get(month) || 0) + (action === 'next' ? 1 : -1));
    } else {
      return;
    }
    repaint();
    if (month) {
      const header = context.list.querySelector('[data-month-btn="' + month + '"]');
      header?.focus({preventScroll:true});
      if (action === 'prev' || action === 'next') header?.scrollIntoView?.({block:'start'});
    }
  }

  function mergeMonth(snapshot, historical) {
    if (!historical) return snapshot;
    if (!snapshot.length) return historical;
    // Keep the recent record (including newer translations) when both files contain it.
    const seen = new Set(snapshot.map(x => x.link));
    return snapshot.concat(historical.filter(x => !seen.has(x.link)));
  }

  function matches(row, query) {
    if (context.category && !(context.matchesCategory ? context.matchesCategory(row, context.category) : row.category === context.category)) return false;
    if (context.country !== 'GLOBAL' && row.country !== context.country) return false;
    return !query || [row.title,row.t,row.summary,row.source,row.publisher].join(' ').toLowerCase().includes(query);
  }

  function actionButton(action, label, disabled = false) {
    return '<button type="button" class="mini archive-button" data-archive-action="' + action + '"' +
      (disabled ? ' disabled' : '') + '>' + label + '</button>';
  }

  function monthBlock(month, rows, filtered, useArchive) {
    const open = isOpen(month);
    const archive = useArchive ? archives.get(month) : null;
    const boundary = window.RetentionUI && month === RetentionUI.cutoff().month;
    const unknownBoundaryCount = boundary && !filtered && knownCounts.has(month) && archive?.state !== 'ready';
    const total = filtered || archive?.state === 'ready' || unknownBoundaryCount ? rows.length : Math.max(rows.length, knownCounts.get(month) || 0);
    const countLabel = unknownBoundaryCount ? (rows.length ? rows.length + ' 条已加载 · 完整数量待核验' : '保留范围内条数待加载')
      : total + ' stories · ' + total + ' 条';
    let body = '';
    if (open) {
      if (archive?.state === 'error') {
        body += '<div class="archive-actions archive-status">本月归档加载失败。' + actionButton('retry','重试 · Retry') + '</div>';
      } else if (archive?.state === 'loading') {
        body += '<p class="archive-status" role="status">正在加载完整月档… · Loading month…</p>';
      } else if (!filtered && knownCounts.has(month) && archive?.state !== 'ready' && (total > rows.length || unknownBoundaryCount)) {
        body += '<div class="archive-actions">' + actionButton('full',unknownBoundaryCount ? '查看本月保留范围内的新闻' : '查看本月全部 ' + total + ' 条 · Open full month') + '</div>';
      }
      const sorted = [...rows].sort((a,b) => {
        if (a.published_at === b.published_at) return 0;
        const order = a.published_at < b.published_at ? -1 : 1;
        return context.sort === 'old' ? order : -order;
      });
      const pageCount = Math.ceil(sorted.length / pageSize);
      const page = Math.max(0, Math.min(pages.get(month) || 0, pageCount - 1));
      pages.set(month, page);
      body += sorted.slice(page * pageSize, (page+1) * pageSize).map(context.itemHTML).join('');
      if (pageCount > 1) {
        body += '<nav class="archive-actions archive-pages" aria-label="月份分页">' +
          actionButton('prev','上一页 · Previous',page === 0) + '<span>第 ' + (page+1) + ' / ' + pageCount + ' 页</span>' +
          actionButton('next','下一页 · Next',page === pageCount-1) + '</nav>';
      }
    }
    return '<section class="month' + (open ? '' : ' closed') + '" data-month="' + month + '">' +
      '<button type="button" data-month-btn="' + month + '" aria-expanded="' + open + '" aria-controls="month-' + month + '">' +
      '<span class="mt">' + context.monthLabel(month) + '<small>' + countLabel + ' · ' +
      (open ? '点击折叠 · Collapse' : '点击展开 · Expand') + '</small></span><span class="chev">▾</span></button>' +
      '<div class="body" id="month-' + month + '">' + body + '</div></section>';
  }

  function render(options) {
    if (context?.list !== options.list) options.list.addEventListener('click', handleClick);
    context = options;
    pruneCaches();
    const {scope, sort, news, currentMonth, category, country} = context;
    const query = context.query.trim().toLowerCase();
    const filter = JSON.stringify([scope,query,category,country]);
    if (lastFilter !== filter) { matchOverrides.clear(); matchDefault = true; }
    if (lastFilter !== filter || lastSort !== sort) pages.clear();
    lastFilter = filter;
    lastSort = sort;
    if (currentMonth && currentMonth !== lastCurrent) {
      openMonths.add(currentMonth);
      lastCurrent = currentMonth;
    }
    const filtered = hasFilter();
    const fullSearch = scope === 'all' && filtered;
    const useArchive = fullSearch || !filtered;
    const recentByMonth = new Map();
    for (const row of retained(news)) {
      const month = context.beijingMonth(row.published_at);
      if (!monthKey.test(month)) continue;
      if (!recentByMonth.has(month)) recentByMonth.set(month, []);
      recentByMonth.get(month).push(row);
    }
    const months = new Set(recentByMonth.keys());
    if (useArchive) knownCounts.forEach((_,month) => months.add(month));
    if (fullSearch) knownCounts.forEach((_,month) => requestMonth(month));
    let status = window.RetentionUI ? '<p class="archive-status">近半年新闻 · ' + RetentionUI.cutoff().date + ' 至今（北京时间）</p>' : '';
    if (indexStatus === 'error' && useArchive) {
      status += '<div class="archive-actions archive-status">归档目录暂时无法加载。' + actionButton('retry-index','重试目录 · Retry') + '</div>';
    }
    const loading = Array.from(archives.values()).filter(x => x.state === 'loading').length;
    const failed = Array.from(archives.values()).filter(x => x.state === 'error').length;
    if (fullSearch && (loading || indexStatus === 'loading')) {
      status += '<p class="archive-status" role="status">正在检索全部归档' + (window.RetentionUI ? '（近半年）' : '') + '…' + (loading ? ' 还有 ' + loading + ' 个月份待加载。' : '') + '</p>';
    }
    if (fullSearch && failed) {
      status += '<div class="archive-actions archive-status">' + failed + ' 个月份读取失败，当前仅显示已读取的结果。' + actionButton('retry-search','重试 · Retry') + '</div>';
    }
    const ordered = Array.from(months).sort();
    if (sort !== 'old') ordered.reverse();
    visibleMonths = [];
    const blocks = [];
    for (const month of ordered) {
      const recent = recentByMonth.get(month) || [];
      const historical = useArchive ? archives.get(month)?.items : null;
      const all = retained(mergeMonth(recent, historical));
      const rows = filtered ? all.filter(row => matches(row,query)) : all;
      if (filtered && !rows.length) continue;
      if (!rows.length && archives.get(month)?.state === 'ready') continue;
      visibleMonths.push(month);
      blocks.push(monthBlock(month, rows, filtered, useArchive));
    }
    if (!blocks.length && (!fullSearch || (!loading && !failed && indexStatus === 'ready'))) {
      blocks.push('<div class="empty">No matching news · 当前范围内没有匹配的新闻</div>');
    }
    context.list.innerHTML = '<div class="archive-view">' + status + blocks.join('') + '</div>';
  }

  window.addEventListener('retentionchange', () => { pruneCaches(); repaint(); });
  return {render, setIndex, expandAll, collapseAll};
})();
