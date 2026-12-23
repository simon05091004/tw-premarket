// 自動產生，請勿直接修改（來源：worker/src.js、premarket/quote.html）
// 個股籌碼判讀，手機雲端版（Cloudflare Worker）。
//
// 請改這個檔（worker/src.js）或 premarket/quote.html，再執行
//     python tools/build_worker.py
// 產生 worker/quote-worker.js，那才是要貼到 Cloudflare 的檔案。
//
// 規則和 premarket/quote_analysis.py 完全相同，為什麼這樣算請看那邊的註解。
// 兩邊要一起改；tests/test_worker.py 會拿大量隨機資料比對，不一致就失敗。

const PAGE = "<!doctype html>\n<html lang=\"zh-Hant\">\n<meta charset=\"utf-8\">\n<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">\n<title>個股籌碼判讀</title>\n<meta name=\"apple-mobile-web-app-title\" content=\"籌碼判讀\">\n<style>\n:root{--bg:#f6f6f3;--card:#fff;--ink:#1d1f21;--muted:#666b70;--line:#e1e1dc;--up:#c62828;--down:#1b7f4b;--up-bg:#fbeaea;--down-bg:#e6f4ec}\n@media(prefers-color-scheme:dark){:root{--bg:#141618;--card:#1e2124;--ink:#eceded;--muted:#a0a6ab;--line:#33373b;--up:#ff7b74;--down:#58c98d;--up-bg:#3a2224;--down-bg:#1c3428}}\n*{box-sizing:border-box}\nbody{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,\"PingFang TC\",\"Microsoft JhengHei\",sans-serif}\nmain{max-width:720px;margin:auto;padding:20px 16px 48px}\nh1{font-size:20px;margin:0 0 12px}h2{font-size:16px;margin:0 0 10px}\nform{display:flex;gap:8px}\ninput{flex:1;min-width:0;font:inherit;font-size:20px;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:inherit}\nbutton{font:inherit;padding:10px 22px;border:0;border-radius:8px;background:var(--ink);color:var(--bg);cursor:pointer}\nsection{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin-top:14px}\n.muted{color:var(--muted);font-size:14px}.up{color:var(--up)}.down{color:var(--down)}\n.price{font-size:34px;font-weight:700;line-height:1.2}\n.action{font-size:26px;font-weight:700}\ntable{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}\ntd{padding:8px 0;border-top:1px solid var(--line);vertical-align:top}tr:first-child td{border-top:0}\ntd:first-child{white-space:nowrap;padding-right:14px}td.n{text-align:right;white-space:nowrap;padding-left:10px}\n.now td{font-weight:700}\n.bar{display:flex;height:26px;border-radius:6px;overflow:hidden;font-size:13px;line-height:26px}\n.bar div{padding:0 8px;white-space:nowrap}.in{background:var(--down-bg);color:var(--down)}.out{background:var(--up-bg);color:var(--up);text-align:right}\n</style>\n<main>\n<h1>個股籌碼判讀</h1>\n<form id=\"f\"><input id=\"code\" aria-label=\"股票代號\" placeholder=\"輸入代號，例如 0050\" autocomplete=\"off\" autocapitalize=\"characters\" maxlength=\"7\" autofocus><button>查詢</button></form>\n<p class=\"muted\" id=\"status\" role=\"status\"></p>\n<div id=\"out\"></div>\n</main>\n<script>\nconst $=id=>document.getElementById(id);\nconst esc=s=>String(s??\"\").replace(/[&<>\"']/g,c=>`&#${c.charCodeAt(0)};`);\nconst n=x=>x==null?\"—\":Number(x).toLocaleString(\"en-US\",{maximumFractionDigits:2});\nconst zone=z=>z?(z[0]===z[1]?n(z[0]):`${n(z[0])} – ${n(z[1])}`):\"—\";\nconst cls=x=>x>0?\"up\":x<0?\"down\":\"\";\nlet timer,seq=0,cur=\"\";\nfunction render(d){\n  const q=d.quote,a=d.analysis,p=a.plan,ch=q.prev_close?q.price-q.prev_close:null;\n  const lv=(z,name,c)=>`<tr><td class=\"${c}\">${name}</td><td><b>${zone([z.low,z.high])}</b><br><span class=\"muted\">${esc(z.reasons.join(\"、\"))}</span></td><td class=\"n\">${z.strength}</td></tr>`;\n  const tot=(q.in_volume||0)+(q.out_volume||0),r=tot?q.out_volume/tot*100:0;\n  $(\"out\").innerHTML=`\n<section><div>${esc(q.name)} ${esc(q.code)}</div>\n<div class=\"price ${cls(ch)}\">${n(q.price)}</div>\n<div class=\"${cls(ch)}\">${ch==null?\"\":`${ch>0?\"+\":\"\"}${ch.toFixed(2)}（${(ch/q.prev_close*100).toFixed(2)}%）`}</div>\n<div class=\"muted\">${esc(q.date)} ${esc(q.time)}${q.closed?\" 已收盤\":\" 盤中\"}　成交 ${n(q.volume)} 張</div></section>\n<section><div class=\"action ${cls(a.action===\"偏多\"?1:a.action===\"偏空\"?-1:0)}\">${esc(a.action)}</div>\n<div>${esc(a.verdict)}</div>${a.warnings.map(w=>`<div><b>注意：</b>${esc(w)}</div>`).join(\"\")}<div class=\"muted\">多空分數 ${a.score}（−100 到 +100）　資料完整度 ${Math.round(a.coverage*100)}%</div></section>\n<section><h2>參考價位</h2><table>\n<tr><td>買進區</td><td class=\"n\">${zone(p.buy)}</td></tr>\n<tr><td>賣出／減碼區</td><td class=\"n\">${zone(p.sell)}</td></tr>\n<tr><td>跌破就停損</td><td class=\"n\">${n(p.stop)}</td></tr>\n<tr><td>賺賠比</td><td class=\"n\">${p.risk_reward==null?\"—\":p.risk_reward+(p.risk_reward<1?\"（不划算）\":\"\")}</td></tr></table></section>\n<section><h2>賣壓與支撐</h2><table>\n${a.resistances.slice().reverse().map(z=>lv(z,\"賣壓\",\"down\")).join(\"\")||'<tr><td colspan=\"3\">上方沒有明顯賣壓</td></tr>'}\n<tr class=\"now\"><td>現價</td><td>${n(q.price)}</td><td></td></tr>\n${a.supports.map(z=>lv(z,\"支撐\",\"up\")).join(\"\")||'<tr><td colspan=\"3\">下方沒有明顯支撐</td></tr>'}</table></section>\n<section><h2>判斷依據</h2>${tot?`<div class=\"bar\"><div class=\"in\" style=\"width:${100-r}%\">內盤 ${(100-r).toFixed(0)}%</div><div class=\"out\" style=\"width:${r}%\">外盤 ${r.toFixed(0)}%</div></div>`:\"\"}\n<table>${a.factors.map(f=>`<tr><td>${esc(f.name)}</td><td>${esc(f.text)}</td><td class=\"n ${cls(f.score)}\">${f.score==null?\"不計\":(f.score>0?\"+\":\"\")+Math.round(f.score*100)}</td></tr>`).join(\"\")}</table></section>\n<p class=\"muted\">分數與價位是用固定規則算出來的，沒有經過回測，只供參考，不是投資建議。</p>`;\n}\nasync function load(code){\n  clearTimeout(timer);const me=++seq;\n  if(code!==cur)$(\"out\").innerHTML=\"\";\n  cur=code;$(\"status\").textContent=\"讀取中…\";\n  let closed=false;\n  try{\n    const r=await fetch(\"/api/quote?code=\"+encodeURIComponent(code)),d=await r.json();\n    if(me!==seq)return;\n    if(!r.ok)throw Error(d.error);\n    render(d);closed=d.quote.closed;\n    $(\"status\").textContent=closed?\"\":\"盤中每 15 秒自動更新\";\n  }catch(e){if(me!==seq)return;$(\"status\").textContent=\"查不到：\"+e.message;return}\n  if(!closed)timer=setTimeout(()=>load(code),15000);\n}\n$(\"f\").onsubmit=e=>{e.preventDefault();const c=$(\"code\").value.trim().toUpperCase();if(c){history.replaceState(null,\"\",\"?code=\"+encodeURIComponent(c));load(c)}};\nconst c0=new URLSearchParams(location.search).get(\"code\");if(c0){$(\"code\").value=c0;load(c0.toUpperCase())}\n</script>\n</html>\n";

const WEIGHTS = { trade_side: 25, institution: 20, vwap: 15, trend: 25, book: 7, volume: 8 };
const MIN_COVERAGE = 0.6, BULL = 25, BEAR = -25, CLUSTER_PCT = 0.006, CLUSTER_ATR = 0.3;

// ── 和 Python 一致的小工具 ─────────────────────────────
const sum = (a, f = x => x) => a.reduce((t, x) => t + f(x), 0);
function roundEven(x) {
  const f = Math.floor(x), d = x - f;
  return d < 0.5 ? f : d > 0.5 ? f + 1 : f % 2 ? f + 1 : f;
}
function round(x, digits) {
  // 正好在中間的值（必為 1/8 的倍數）取偶數，其餘 toFixed 就是正確捨入
  const k = 10 ** digits;
  return Number.isInteger(x * 8) ? roundEven(x * k) / k : Number(x.toFixed(digits));
}
const comma = x => Math.trunc(x).toLocaleString("en-US");
const signed = x => (x >= 0 ? "+" : "") + comma(x);
const fixed = (x, d) => round(x, d).toFixed(d);
const pct = (x, d) => fixed(x * 100, d) + "%";
const uniq = a => [...new Set(a)];

// ── 分析 ───────────────────────────────────────────────
function tickSize(p, etf) {
  if (etf) return p < 50 ? 0.01 : 0.05;
  for (const [limit, t] of [[10, 0.01], [50, 0.05], [100, 0.1], [500, 0.5], [1000, 1]])
    if (p < limit) return t;
  return 5;
}
function roundTick(p, etf, down = false) {
  const t = tickSize(p, etf), n = p / t;
  return round((down ? Math.floor(n + 1e-6) : roundEven(n)) * t, 2);
}
function calcAtr(bars, n = 14) {
  if (bars.length < n + 1) return null;
  const b = bars.slice(-n - 1);
  let t = 0;
  for (let i = 1; i <= n; i++)
    t += Math.max(b[i].high, b[i - 1].close) - Math.min(b[i].low, b[i - 1].close);
  return t / n;
}
function swings(bars, wing = 3) {
  const out = [];
  for (let i = wing; i < bars.length - wing; i++) {
    const near = bars.slice(i - wing, i + wing + 1);
    if (bars[i].high === Math.max(...near.map(b => b.high))) out.push([bars[i].high, "前波高點"]);
    if (bars[i].low === Math.min(...near.map(b => b.low))) out.push([bars[i].low, "前波低點"]);
  }
  return out;
}
function volumePeaks(bars, bins = 24, top = 3) {
  if (bars.length < 20) return [];
  const lo = Math.min(...bars.map(b => b.low)), hi = Math.max(...bars.map(b => b.high));
  if (hi <= lo) return [];
  const w = (hi - lo) / bins, hist = Array(bins).fill(0);
  for (const b of bars) {
    const i = Math.min(Math.trunc((b.low - lo) / w), bins - 1);
    const j = Math.min(Math.trunc((b.high - lo) / w), bins - 1);
    for (let k = i; k <= j; k++) hist[k] += b.volume / (j - i + 1);
  }
  return hist.map((_, k) => k)
    .filter(k => hist[k] > 0 && hist[k] >= (k ? hist[k - 1] : 0) && hist[k] >= (k < bins - 1 ? hist[k + 1] : 0))
    .sort((a, b) => hist[b] - hist[a]).slice(0, top).map(k => lo + (k + 0.5) * w);
}
function walls(levels) {
  return levels.filter((lv, i) => {
    const rest = levels.filter((_, j) => j !== i);
    const avg = rest.length ? sum(rest, x => x.volume) / rest.length : 0;
    return avg > 0 && lv.volume >= 2 * avg;
  });
}
function findLevels(q, done, vw, mas, a) {
  const price = q.price, cands = [];
  const add = (p, label, weight) => { if (p) cands.push([p, label, weight]); };
  add(q.low, "今日低點", 1.5);
  add(q.high, "今日高點", 1.5);
  if (done.length) {
    add(done.at(-1).low, "前一日低點", 1);
    add(done.at(-1).high, "前一日高點", 1);
  }
  add(vw, "今日均價", 1);
  for (const [n, w] of [[5, 1], [20, 2], [60, 2]]) add(mas[n], `${n}日均線`, w);
  for (const [p, label] of swings(done.slice(-120))) add(p, label, 1.5);
  for (const p of volumePeaks(done.slice(-60))) add(p, "成交密集區", 2);
  for (const lv of walls(q.bids)) add(lv.price, "大量買單", 1);
  for (const lv of walls(q.asks)) add(lv.price, "大量賣單", 1);

  const width = Math.max(price * CLUSTER_PCT, (a || 0) * CLUSTER_ATR);
  const cluster = points => {
    points.sort((x, y) => Math.abs(x[0] - price) - Math.abs(y[0] - price));
    const zones = [];
    for (const c of points) {
      const z = zones.at(-1);
      if (z && Math.abs(c[0] - z[0][0]) <= width) z.push(c); else zones.push([c]);
    }
    return zones.slice(0, 3).map(z => {
      const s = sum(z, c => c[2]), ps = z.map(c => c[0]);
      return {
        low: roundTick(Math.min(...ps), q.etf), high: roundTick(Math.max(...ps), q.etf),
        strength: s >= 5 ? "強" : s >= 2.5 ? "中" : "弱", reasons: uniq(z.map(c => c[1])),
      };
    });
  };
  return [cluster(cands.filter(c => c[0] < price)), cluster(cands.filter(c => c[0] > price))];
}
function calcFactors(q, done, vw, mas, inst) {
  const price = q.price, out = [];
  const add = (key, name, value, text) => out.push({
    key, name, weight: WEIGHTS[key],
    score: value == null ? null : round(Math.max(-1, Math.min(1, value)), 2), text,
  });

  const iv = q.in_volume, ov = q.out_volume;
  if (iv != null && ov != null && iv + ov > 0) {
    const r = ov / (iv + ov);
    const side = r >= 0.55 ? "買方較主動" : r <= 0.45 ? "賣方較主動" : "買賣均衡";
    add("trade_side", "內外盤", (r - 0.5) / 0.15,
      `外盤 ${pct(r, 1)}（${comma(ov)} 張）、內盤 ${pct(1 - r, 1)}（${comma(iv)} 張），${side}`);
  } else add("trade_side", "內外盤", null, "沒有資料");

  const last = inst.slice(-5), vol5 = sum(last, x => x.volume);
  if (last.length === 5 && vol5 > 0) {
    const net = sum(last, x => x.total - (q.etf ? x.dealer : 0));
    const who = [["foreign", "外資"], ["trust", "投信"], ["dealer", "自營商"]]
      .map(([k, name]) => `${name} ${signed(sum(last, x => x[k]))}`).join("、");
    add("institution", "三大法人", net / vol5 / 0.15,
      `近 5 日${q.etf ? "外資加投信" : "合計"} ${signed(net)} 張（${who}），資料到 ${last.at(-1).date.slice(5)}`);
  } else add("institution", "三大法人", null, "沒有資料");

  if (vw) {
    const gap = price / vw - 1;
    add("vwap", "今日均價", gap / 0.015,
      `現價比均價 ${fixed(vw, 2)} ${gap >= 0 ? "高" : "低"} ${pct(Math.abs(gap), 2)}，` +
      `今天買進的人平均${gap >= 0 ? "賺錢" : "賠錢"}`);
  } else add("vwap", "今日均價", null, "沒有資料");

  const have = [5, 20, 60].filter(n => mas[n]);
  if (have.length) {
    const above = have.filter(n => price >= mas[n]), below = have.filter(n => price < mas[n]);
    add("trend", "均線趨勢", (above.length - below.length) / have.length,
      [above.length ? `站上 ${above.join("/")} 日線` : "", below.length ? `跌破 ${below.join("/")} 日線` : ""]
        .filter(Boolean).join("、"));
  } else add("trend", "均線趨勢", null, "歷史資料不足");

  const b = sum(q.bids, x => x.volume), s = sum(q.asks, x => x.volume);
  if (b + s > 0)
    add("book", "五檔掛單", (b - s) / (b + s) / 0.5,
      `委買 ${comma(b)} 張、委賣 ${comma(s)} 張（掛單可隨時撤，僅供參考）`);
  else add("book", "五檔掛單", null, "沒有資料");

  const vols = done.slice(-20).map(x => x.volume).filter(Boolean);
  if (!q.closed) add("volume", "量能", null, "盤中累積量還不完整，收盤後才計分");
  else if (vols.length >= 20 && q.volume && q.prev_close) {
    const ratio = q.volume / (sum(vols) / vols.length), dir = Math.sign(price - q.prev_close);
    add("volume", "量能", ratio > 0.8 ? dir * (ratio - 0.8) : 0,
      `成交量是 20 日均量的 ${fixed(ratio, 1)} 倍，${dir > 0 ? "收漲" : dir < 0 ? "收跌" : "平盤"}`);
  } else add("volume", "量能", null, "沒有資料");
  return out;
}
export function analyze(q, daily, inst) {
  const price = q.price, done = daily.filter(b => b.date < q.date);
  const closes = [...done.map(b => b.close), price], mas = {};
  for (const n of [5, 20, 60]) mas[n] = closes.length >= n ? round(sum(closes.slice(-n)) / n, 4) : null;
  const a = calcAtr(done), vw = q.avg_price;

  const factors = calcFactors(q, done, vw, mas, inst);
  const got = factors.filter(f => f.score != null), weight = sum(got, f => f.weight);
  const coverage = weight / sum(Object.values(WEIGHTS));
  const score = weight ? roundEven(sum(got, f => Math.round(f.score * 100) * f.weight) / weight) : 0;
  const [supports, resistances] = findLevels(q, done, vw, mas, a);

  const prev = q.prev_close || price;
  const locked = q.bids.length && !q.asks.length && price > prev ? "漲停"
    : q.asks.length && !q.bids.length && price < prev ? "跌停" : null;
  let action, verdict;
  if (coverage < MIN_COVERAGE) [action, verdict] = ["資料不足", "拿到的資料太少，不下結論"];
  else if (locked) [action, verdict] = [`${locked}鎖住`, locked === "漲停"
    ? "沒有賣單，買不太到；打開時再重新判讀" : "沒有買單，賣不太掉；不要接"];
  else if (score >= BULL) [action, verdict] = ["偏多", "買方佔優，拉回支撐不破可考慮分批買進"];
  else if (score <= BEAR) [action, verdict] = ["偏空", "賣壓較重，先不要買；手上有的反彈到賣壓區可考慮減碼"];
  else [action, verdict] = ["觀望", "多空力道接近，等站上賣壓區或回到支撐區再決定"];

  const buffer = a ? 0.5 * a : price * 0.01;
  const plan = { buy: null, stop: null, target: null, sell: null, risk_reward: null };
  if (!["資料不足", "漲停鎖住", "跌停鎖住"].includes(action)) {
    const r0 = resistances[0], s0 = supports[0];
    if (r0) plan.sell = [r0.low, r0.high];
    if (s0) {
      plan.stop = roundTick(s0.low - buffer, q.etf, true);
      if (action !== "偏空") {
        plan.buy = [s0.low, s0.high];
        if (r0) {
          plan.target = r0.low;
          const risk = s0.high - plan.stop;
          if (risk > 0) plan.risk_reward = round((plan.target - s0.high) / risk, 1);
        }
      }
    }
  }
  const warnings = [];
  if (!done.length) warnings.push("抓不到日 K，均線與前波價位都沒算進去，支撐賣壓不完整");
  const rr = plan.risk_reward;
  if (rr != null && rr < 1)
    warnings.push(`買進區離上方賣壓太近，賺賠比只有 ${rr.toFixed(1)}，現在進場不划算`);
  return { action, warnings, verdict, score, coverage: round(coverage, 2), factors,
    supports, resistances, plan, atr: a ? round(a, 2) : null };
}

// ── 抓資料與解析 ───────────────────────────────────────
class QuoteError extends Error {}

function num(x) {
  if (x && typeof x === "object") x = x.raw;
  const n = parseFloat(String(x ?? "").replace(/,/g, ""));
  return Number.isFinite(n) ? n : null;
}
// 取出 start 開始的那個 JSON 物件：數大括號，跳過字串
function jsonAt(s, start) {
  let depth = 0, inStr = false;
  for (let i = start; i < s.length; i++) {
    const c = s[i];
    if (inStr) { if (c === "\\") i++; else if (c === '"') inStr = false; }
    else if (c === '"') inStr = true;
    else if (c === "{") depth++;
    else if (c === "}" && --depth === 0) {
      try { return JSON.parse(s.slice(start, i + 1)); } catch { return null; }
    }
  }
  return null;
}
export function parseQuote(html) {
  const mark = '"quote":{"data":', i = html.indexOf(mark);
  const d = i < 0 ? null : jsonAt(html, i + mark.length);
  if (!d || !("inMarket" in d)) throw new QuoteError("Yahoo 頁面格式變了，讀不到內外盤與五檔");
  const price = num(d.price);
  if (!price) throw new QuoteError("目前沒有成交價（可能停牌或尚未開盤）");
  const t = new Date(Date.parse(d.regularMarketTime) + 8 * 3600e3).toISOString();
  const side = (p, v) => (d.orderbook || [])
    .map(o => ({ price: num(o[p]), volume: Math.trunc(o[v] || 0) })).filter(r => r.price && r.volume);
  return {
    code: d.systexId, symbol: d.symbol, name: d.symbolName, etf: d.holdingType === "ETF", price,
    prev_close: num(d.regularMarketPreviousClose), open: num(d.regularMarketOpen),
    high: num(d.regularMarketDayHigh), low: num(d.regularMarketDayLow),
    avg_price: num(d.avgPrice), volume: d.volumeK, in_volume: d.inMarket, out_volume: d.outMarket,
    bids: side("bid", "bidVolK"), asks: side("ask", "askVolK"),
    date: t.slice(0, 10), time: t.slice(11, 16), closed: d.marketStatus === "close",
  };
}
export function parseInstitution(html) {
  const m = /"institutionBuySell-\d+-day-[^"]+":\{"data":/.exec(html);
  const d = m ? jsonAt(html, m.index + m[0].length) : null;
  return ((d && d.trades) || []).filter(t => t.totalDiffVolK != null).map(t => ({
    date: t.date.slice(0, 10), foreign: t.foreignDiffVolK, trust: t.investmentTrustDiffVolK,
    dealer: t.dealerDiffVolK, total: t.totalDiffVolK, volume: Math.trunc(num(t.volumeK) || 0),
  })).sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
}
function parseDaily(payload) {
  const r = payload.chart.result[0], q = r.indicators.quote[0];
  return (r.timestamp || []).map((ts, i) => ({
    date: new Date((ts + 8 * 3600) * 1000).toISOString().slice(0, 10),
    open: q.open[i], high: q.high[i], low: q.low[i], close: q.close[i], volume: (q.volume[i] || 0) / 1000,
  })).filter(b => b.open != null && b.high != null && b.low != null && b.close != null);
}

const QUOTE_TTL = 5e3, HISTORY_TTL = 600e3, cache = new Map();
async function cached(key, ttl, make) {
  const hit = cache.get(key);
  if (hit && Date.now() - hit[0] < ttl) return hit[1];
  const value = await make();
  if (cache.size > 300) cache.clear();
  cache.set(key, [Date.now(), value]);
  return value;
}
async function get(url) {
  let r;
  try {
    // UA 用短的就好：query1 對一長串假裝成 Chrome 的 UA 會回 429
    r = await fetch(url, { headers: { "User-Agent": "Mozilla/5.0" }, signal: AbortSignal.timeout(15000) });
  } catch (e) {
    console.warn(url, e);
    throw new QuoteError("連不上 Yahoo，請稍後再試");
  }
  if (r.status === 404) throw new QuoteError("查無這個代號");
  if (!r.ok) throw new QuoteError(`Yahoo 回應 ${r.status}，請稍後再試`);
  return r;
}
const optional = p => p.catch(e => { console.warn(e); return []; });

async function lookup(raw) {
  const code = raw.trim().toUpperCase().replace(/\.TWO?$/, "");
  if (!/^\d{4,6}[A-Z]?$/.test(code))
    throw new QuoteError("代號格式不對，請輸入像 0050、2330、00679B 的代號");
  const base = `https://tw.stock.yahoo.com/quote/${code}`;
  const inst = optional(cached(`i:${code}`, HISTORY_TTL,
    async () => parseInstitution(await (await get(base + "/institutional-trading")).text())));
  const q = await cached(`q:${code}`, QUOTE_TTL, async () => parseQuote(await (await get(base)).text()));
  const daily = await optional(cached(`d:${code}`, HISTORY_TTL, async () => parseDaily(await (await get(
    `https://query1.finance.yahoo.com/v8/finance/chart/${q.symbol}?range=1y&interval=1d`)).json())));
  return { quote: q, analysis: analyze(q, daily, await inst) };
}

export default {
  async fetch(request) {
    const url = new URL(request.url);
    const json = (status, data) => new Response(JSON.stringify(data), {
      status, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
    });
    if (url.pathname === "/")
      return new Response(PAGE, { headers: { "Content-Type": "text/html; charset=utf-8" } });
    if (url.pathname !== "/api/quote") return new Response("not found", { status: 404 });
    try {
      return json(200, await lookup(url.searchParams.get("code") || ""));
    } catch (e) {
      if (e instanceof QuoteError) return json(400, { error: e.message });
      console.error(e);
      return json(500, { error: "程式出錯，請稍後再試" });
    }
  },
};
