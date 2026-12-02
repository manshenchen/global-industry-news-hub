/* Calendar-month retention, independent of the visitor's local timezone. */
window.RetentionUI = (() => {
  "use strict";
  const BEIJING_OFFSET = 8 * 60 * 60 * 1000;
  const DAY = 24 * 60 * 60 * 1000;
  const pad = n => String(n).padStart(2, "0");
  function cutoff(now = Date.now()) {
    const nowTimestamp = new Date(now).getTime();
    if (!Number.isFinite(nowTimestamp)) throw new RangeError("Invalid current time");
    const beijing = new Date(nowTimestamp + BEIJING_OFFSET);
    const year = beijing.getUTCFullYear(), month = beijing.getUTCMonth(), day = beijing.getUTCDate();
    const target = new Date(Date.UTC(year, month - 6, 1));
    const endOfMonth = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate();
    const targetDay = Math.min(day, endOfMonth);
    const monthText = target.getUTCFullYear() + "-" + pad(target.getUTCMonth() + 1);
    return {timestamp:Date.UTC(target.getUTCFullYear(), target.getUTCMonth(), targetDay) - BEIJING_OFFSET,
      date:monthText + "-" + pad(targetDay), month:monthText,
      currentMonth:year + "-" + pad(month + 1), nowTimestamp};
  }
  function inWindow(item, bounds) {
    const timestamp = Date.parse(item?.published_at);
    return Number.isFinite(timestamp) && timestamp >= bounds.timestamp && timestamp <= bounds.nowTimestamp;
  }
  function filterNews(items, now = Date.now()) {
    const bounds = cutoff(now);
    return (Array.isArray(items) ? items : []).filter(item => inWindow(item, bounds));
  }
  function monthVisible(month, now = Date.now()) {
    const bounds = cutoff(now);
    return /^\d{4}-(0[1-9]|1[0-2])$/.test(month) && month >= bounds.month && month <= bounds.currentMonth;
  }
  function filterHotspots(data, now = Date.now()) {
    if (!data || !Array.isArray(data.items)) return data;
    const upper = new Date(now).getTime(), lower = upper - DAY;
    const recent = item => { const timestamp = Date.parse(item?.published_at);
      return Number.isFinite(timestamp) && timestamp >= lower && timestamp <= upper; };
    // Event details retain their six-month history; only the ranking's eligible
    // events must have a report within the rolling 24-hour window.
    return {...data, items:data.items.filter(event =>
      (Array.isArray(event.articles) && event.articles.length ? event.articles : [event]).some(recent))};
  }
  function eventExpired(event, now = Date.now()) {
    const timestamps = (Array.isArray(event?.articles) && event.articles.length ? event.articles : [event])
      .map(item => Date.parse(item?.published_at)).filter(Number.isFinite);
    return timestamps.length > 0 && Math.max(...timestamps) < cutoff(now).timestamp;
  }
  let previousDay = new Date(Date.now() + BEIJING_OFFSET).toISOString().slice(0, 10), timer;
  function checkDay() {
    const beijingNow = Date.now() + BEIJING_OFFSET;
    const day = new Date(beijingNow).toISOString().slice(0, 10);
    if (day !== previousDay) {
      previousDay = day;
      window.dispatchEvent(new Event("retentionchange"));
    }
    clearTimeout(timer);
    timer = setTimeout(checkDay, DAY - (beijingNow % DAY) + 50);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) checkDay(); });
  checkDay();
  return Object.freeze({cutoff, filterNews, monthVisible, filterHotspots, eventExpired});
})();
