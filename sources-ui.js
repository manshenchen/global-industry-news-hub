// Labels shared by channel filters, publisher metadata and source filters.
const EXTRA_NEWS_CATEGORIES = [
  ["贸易与供应链", "Trade & Supply Chains · 贸易与供应链"]
];

const EXTRA_SOURCE_COUNTRIES = [
  ["FR", "France · 法国"],
  ["NZ", "New Zealand · 新西兰"],
  ["PH", "Philippines · 菲律宾"],
  ["QA", "Qatar · 卡塔尔"],
  ["NG", "Nigeria · 尼日利亚"],
  ["AR", "Argentina · 阿根廷"],
  ["PA", "Panama · 巴拿马"],
  ["INTL", "International organizations · 国际组织"]
];

// Old archive entries predate coverage tags. Match the original feed names.
const WORLD_NEWS_SOURCES = new Set([
  "BBC World", "The Guardian World", "Al Jazeera English",
  "UN News", "UN News 中文", "France 24 English"
]);
