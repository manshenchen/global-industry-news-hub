/* Shareable event details for the static news hub. No framework or API keys. */
(() => {
  "use strict";
  const ID = /^\d{4}-\d{2}-\d{2}-[0-9a-f]{20}$/;
  const legacy = new Map(), snapshots = new Map();
  let config = {}, dialog, active = "", request = 0, initialized = false, silentClose = false;
  const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]));
  function safeURL(value) {
    try { const url = new URL(value); return /^https?:$/.test(url.protocol) ? url.href : ""; }
    catch (_) { return ""; }
  }
  function time(value) {
    const date = new Date(value);
    return Number.isFinite(date.getTime()) ? date.toLocaleString("zh-CN", {timeZone:"Asia/Shanghai", hour12:false}) + "（北京时间）" : "未记录";
  }
  function eventKey(item) {
    if (ID.test(item.id || "")) return item.id;
    let hash = 2166136261;
    for (const c of String(item.link || item.title || "")) hash = Math.imul(hash ^ c.charCodeAt(0), 16777619);
    const key = "legacy-" + (hash >>> 0).toString(16);
    legacy.set(key, item);
    return key;
  }
  function shareURL(id) {
    const url = new URL(location.href);
    url.search = ""; url.hash = ""; url.searchParams.set("event", id);
    return url.href;
  }
  function cardActions(item) {
    const id = eventKey(item), shareable = ID.test(id);
    return `<div class="event-actions"><button type="button" data-hotspot-open="${esc(id)}">查看事件 · Details</button><button type="button" data-hotspot-copy="${esc(id)}"${shareable ? "" : ' disabled title="旧榜单尚未保存事件档案"'}>复制链接 · Share</button>${shareable ? "" : '<small>旧榜单暂不支持分享</small>'}</div>`;
  }
  function current(id) {
    return (config.getData?.()?.items || []).find(item => item.id === id) || legacy.get(id);
  }
  function archive(id) {
    const path = "data/events/" + id.slice(0, 10) + ".json";
    if (!snapshots.has(path)) snapshots.set(path, fetch(path, {cache:"no-cache"}).then(response => {
      if (!response.ok) throw new Error("Archive unavailable");
      return response.json();
    }));
    return snapshots.get(path).then(data => data.events?.[id] || null);
  }
  function routeId() { return new URL(location.href).searchParams.get("event") || ""; }
  function route(id, replace = false) {
    const url = new URL(location.href);
    if (id) url.searchParams.set("event", id); else url.searchParams.delete("event");
    if (url.href !== location.href) history[replace ? "replaceState" : "pushState"]({}, "", url);
  }
  function openDialog() { if (!dialog.open) dialog.showModal(); }
  function frame(content) {
    dialog.innerHTML = `<div class="event-dialog-top"><h2 id="event-detail-title">事件报道详情</h2><button type="button" data-event-close aria-label="关闭事件详情">关闭 · Close</button></div><div class="event-dialog-body">${content}</div><p class="event-copy-status" role="status" aria-live="polite"></p>`;
    openDialog();
  }
  function renderEvent(event, id) {
    const shareable = ID.test(id);
    const hasReports = Array.isArray(event.articles) && event.articles.length > 0;
    if (window.RetentionUI && RetentionUI.eventExpired(event)) {
      frame(`<p class="event-muted">这个事件的已收录报道已超过本站近半年保留期，详情已到期，不再展示旧报道。</p><p class="event-muted">当前保留范围从 ${esc(RetentionUI.cutoff().date)}（北京时间 00:00）开始，按六个日历月计算。关闭详情可返回当前热点榜。</p>`);
      return;
    }
    const rawReports = hasReports ? event.articles : [event];
    const reports = (window.RetentionUI ? RetentionUI.filterNews(rawReports) : rawReports).filter(a => a?.title && safeURL(a.link)).slice();
    reports.sort((a,b) => (Date.parse(b.published_at) || 0) - (Date.parse(a.published_at) || 0));
    const groups = new Map();
    for (const article of reports) {
      const publisher = article.publisher || article.source || "来源未记录";
      if (!groups.has(publisher)) groups.set(publisher, []);
      groups.get(publisher).push(article);
    }
    const displayEvent = window.RetentionUI && !RetentionUI.filterNews([event]).length ? (reports[0] || {}) : event;
    const chinese = displayEvent.lang === "zh" ? displayEvent.title : (displayEvent.t || displayEvent.title || "事件报道详情");
    const secondary = displayEvent.t ? (displayEvent.lang === "zh" ? `英文译文：${displayEvent.t}` : `原标题：${displayEvent.title}`) : (displayEvent.lang === "zh" ? "" : "暂无中文译文，以下保留原标题。");
    const timestamps = reports.map(a => a.published_at).filter(t => Number.isFinite(Date.parse(t))).sort((a,b) => Date.parse(a)-Date.parse(b));
    const first = timestamps[0] || (window.RetentionUI ? undefined : event.first_published_at);
    const latest = timestamps.at(-1) || (window.RetentionUI ? undefined : event.latest_published_at);
    const newest = reports[0];
    frame(`<h3 class="event-headline">${esc(chinese)}</h3>${secondary ? `<p class="event-original">${esc(secondary)}</p>` : ""}
      <p class="event-muted">${hasReports ? `保留范围内 ${reports.length} 篇报道 · ${groups.size} 家媒体` : "旧榜单只保存了代表报道，其余媒体原文尚未留存"}</p>
      <dl class="event-times">${event.first_seen_at ? `<div><dt>本站首次上榜</dt><dd>${esc(time(event.first_seen_at))}</dd></div>` : ""}<div><dt>最早收录报道发布于</dt><dd>${esc(time(first))}</dd></div><div><dt>最新一篇发布于</dt><dd>${esc(time(latest))}</dd></div>${event.last_ranked_at ? `<div><dt>最近一次上榜</dt><dd>${esc(time(event.last_ranked_at))}</dd></div>` : ""}</dl>
      ${newest ? `<section class="event-source"><h4>最新进展 · 已收录的最新报道</h4><a href="${esc(safeURL(newest.link))}" target="_blank" rel="noopener noreferrer">${esc(newest.lang !== "zh" && newest.t ? newest.t : newest.title)}</a><p class="event-muted">${esc(newest.publisher || newest.source || "")} · ${esc(time(newest.published_at))}</p></section>` : ""}
      <p class="event-muted">时间来自 RSS 的原始发布时间；仅表示本站已收录报道的范围。${window.RetentionUI ? `详情仅保留 ${esc(RetentionUI.cutoff().date)}（北京时间 00:00）起的近半年报道；当前热点排名仍只统计最近 24 小时。` : ""}标题与机器译文可能有误差，请以媒体原文为准。</p>
      ${shareable ? `<div class="event-actions"><button type="button" data-hotspot-copy="${esc(id)}">复制此事件链接</button></div><label class="event-share-label">事件链接（保留期内可访问）<input class="event-share-input" type="url" readonly value="${esc(shareURL(id))}" aria-label="事件链接"></label>` : ""}
      <h3>各媒体原文</h3>${[...groups].map(([publisher,articles]) => `<section class="event-source"><h4>${esc(publisher)} <small>· ${articles.length} 篇</small></h4><ul>${articles.map(article => {
        const url = safeURL(article.link), translated = article.lang !== "zh" && article.t;
        const google = new URL(url).hostname === "news.google.com";
        return `<li><a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(translated || article.title)}</a>${translated ? `<p class="event-original">原标题：${esc(article.title)}</p>` : ""}<p class="event-muted">${esc(time(article.published_at))}${google ? " · 经 Google News 跳转原文" : ""}</p></li>`;
      }).join("")}</ul></section>`).join("") || '<p class="event-muted">暂未记录可用的原文链接。</p>'}`);
  }
  async function open(id, options = {}) {
    if (!initialized) return;
    const mine = ++request;
    active = id;
    if (options.navigate !== false) config.onNavigate?.();
    if (ID.test(id) && options.route !== false) route(id);
    let event = current(id);
    if (event && (Array.isArray(event.articles) || !ID.test(id))) {
      renderEvent(event, id); return;
    }
    frame('<p class="event-muted">正在读取事件档案…</p>');
    if (!ID.test(id)) {
      frame('<p class="event-muted">这个事件链接格式无效，请返回热点榜重新选择。</p>'); return;
    }
    try { event = await archive(id) || event; } catch (_) { /* handled below */ }
    if (mine !== request || active !== id) return;
    if (event) renderEvent(event, id);
    else if (window.RetentionUI && id.slice(0, 10) < RetentionUI.cutoff().date) frame(`<p class="event-muted">这个链接创建于当前保留范围之前，旧事件档案可能已超过近半年保留期而清理。</p><p class="event-muted">本站目前展示 ${esc(RetentionUI.cutoff().date)}（北京时间 00:00）起的报道。若该事件近期仍有新报道，也可能是档案暂时无法加载，可稍后刷新重试。</p>`);
    else frame('<p class="event-muted">未找到这个事件档案，或档案暂时无法加载。请稍后刷新重试。当前热点榜仍可正常浏览。</p>');
  }
  async function copy(id) {
    if (!ID.test(id)) return;
    const event = current(id);
    if (event && window.RetentionUI && RetentionUI.eventExpired(event)) { await open(id); return; }
    const url = shareURL(id);
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(url);
      const status = dialog?.open ? dialog.querySelector('[role="status"]') : document.getElementById("event-global-status");
      if (status) status.textContent = "事件链接已复制，近半年保留范围内仍可访问。";
    } catch (_) {
      await open(id);
      const input = dialog.querySelector(".event-share-input");
      if (input) { input.focus(); input.select(); }
      const status = dialog.querySelector('[role="status"]');
      if (status) status.textContent = "浏览器限制自动复制，请复制上方已选中的事件链接。";
    }
  }
  function syncRoute() {
    const id = routeId();
    if (id) open(id, {route:false});
    else if (dialog.open) { silentClose = true; dialog.close(); silentClose = false; active = ""; ++request; }
  }
  function init(options) {
    config = options || {};
    if (initialized) { refresh(); return; }
    initialized = true;
    const style = document.createElement("style");
    style.textContent = `.event-actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:12px 0}.event-actions button,.event-dialog-top button{font:inherit;color:var(--ink,#e8f1ff);padding:9px 12px;min-height:44px;background:#142a48;border:1px solid #36557a;border-radius:9px;cursor:pointer}.event-actions button:disabled{opacity:.55;cursor:default}.event-actions small{color:var(--muted,#9db4d6)}.event-dialog{color:var(--ink,#e8f1ff);background:#09172b;border:1px solid #36557a;border-radius:14px;padding:0;width:min(900px,94vw);max-height:88vh}.event-dialog::backdrop{background:rgba(0,5,15,.75)}.event-dialog-top{display:flex;gap:16px;align-items:center;justify-content:space-between;padding:16px 20px;background:#102442;position:sticky;top:0;z-index:1}.event-dialog-top h2{font-size:19px;margin:0}.event-dialog-body{padding:18px 22px}.event-headline{font-size:24px;line-height:1.5;margin:0 0 10px}.event-original,.event-muted{color:#a2b8d5;font-size:14px;line-height:1.65;overflow-wrap:anywhere}.event-times{font-size:14px;line-height:1.7}.event-times>div{display:flex;gap:12px;flex-wrap:wrap;margin:5px 0}.event-times dt{color:#a2b8d5}.event-times dd{margin:0}.event-share-label{display:block;font-size:14px;color:#a2b8d5}.event-share-input{display:block;box-sizing:border-box;width:100%;margin:6px 0 24px;padding:10px;background:#041022;color:#c8e5ff;border:1px solid #36557a;border-radius:8px;font:inherit}.event-source{border-top:1px solid #253d5b;padding:12px 0}.event-source h4{font-size:16px;margin:0 0 10px}.event-source h4 small{color:#a2b8d5;font-weight:400}.event-source ul{list-style:none;padding:0;margin:0}.event-source li{margin:0 0 16px;overflow-wrap:anywhere}.event-source a{color:#8bceff;font-size:16px;line-height:1.55}.event-source p{margin:4px 0}.event-copy-status{font-size:14px;color:#80e4c6;margin:0;padding:0 22px 16px}.event-toast{position:fixed;right:18px;bottom:18px;z-index:40;background:#102a40;color:#bbf7d0;padding:0 14px;border-radius:9px;max-width:90vw}.event-toast:not(:empty){padding:12px 14px}@media(max-width:600px){.event-dialog-body{padding:16px}.event-headline{font-size:20px}.event-times>div{display:block}}`;
    document.head.appendChild(style);
    dialog = document.createElement("dialog");
    dialog.className = "event-dialog";
    dialog.setAttribute("aria-labelledby", "event-detail-title");
    document.body.appendChild(dialog);
    const status = document.createElement("div");
    status.id = "event-global-status"; status.className = "event-toast";
    status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
    document.body.appendChild(status);
    document.addEventListener("click", event => {
      const target = event.target.closest?.("[data-hotspot-open],[data-hotspot-copy],[data-event-close]");
      if (!target || target.disabled) return;
      if (target.hasAttribute("data-hotspot-open")) open(target.dataset.hotspotOpen);
      else if (target.hasAttribute("data-hotspot-copy")) copy(target.dataset.hotspotCopy);
      else dialog.close();
    });
    dialog.addEventListener("close", () => {
      if (!silentClose && routeId()) route("", true);
      active = ""; ++request;
    });
    window.addEventListener("popstate", syncRoute);
    window.addEventListener("retentionchange", () => { if (active && dialog.open) open(active, {route:false,navigate:false}); });
    syncRoute();
  }
  function refresh() {
    if (!initialized) return;
    const id = routeId();
    if (id && id === active && current(id)) open(id, {route:false,navigate:false});
  }
  window.HotspotsUI = Object.freeze({init, cardActions, refresh, open, copy});
})();
