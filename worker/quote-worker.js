// 自動產生，請勿直接修改（來源：worker/src.js、premarket/quote.html）
// 個股籌碼判讀，手機雲端版（Cloudflare Worker）。
//
// 請改這個檔（worker/src.js）或 premarket/quote.html，再執行
//     python tools/build_worker.py
// 產生 worker/quote-worker.js，那才是要貼到 Cloudflare 的檔案。
//
// 規則和 premarket/quote_analysis.py 完全相同，為什麼這樣算請看那邊的註解。
// 兩邊要一起改；tests/test_worker.py 會拿大量隨機資料比對，不一致就失敗。

const PAGE = "<!doctype html>\n<html lang=\"zh-Hant\">\n<meta charset=\"utf-8\">\n<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">\n<title>個股籌碼判讀</title>\n<link rel=\"manifest\" href=\"/manifest.webmanifest\">\n<link rel=\"apple-touch-icon\" href=\"/icon-180.png\">\n<link rel=\"icon\" href=\"/icon-192.png\">\n<meta name=\"apple-mobile-web-app-capable\" content=\"yes\">\n<meta name=\"apple-mobile-web-app-title\" content=\"籌碼判讀\">\n<meta name=\"theme-color\" content=\"#f6f6f3\" media=\"(prefers-color-scheme: light)\">\n<meta name=\"theme-color\" content=\"#141618\" media=\"(prefers-color-scheme: dark)\">\n<style>\n:root{--bg:#f6f6f3;--card:#fff;--ink:#1d1f21;--muted:#666b70;--line:#e1e1dc;--up:#c62828;--down:#1b7f4b;--up-bg:#fbeaea;--down-bg:#e6f4ec}\n@media(prefers-color-scheme:dark){:root{--bg:#141618;--card:#1e2124;--ink:#eceded;--muted:#a0a6ab;--line:#33373b;--up:#ff7b74;--down:#58c98d;--up-bg:#3a2224;--down-bg:#1c3428}}\n*{box-sizing:border-box}\nbody{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,\"PingFang TC\",\"Microsoft JhengHei\",sans-serif}\nmain{max-width:720px;margin:auto;padding:20px 16px 48px}\nh1{font-size:20px;margin:0 0 12px}h2{font-size:16px;margin:0 0 10px}\nform{display:flex;gap:8px}\ninput{flex:1;min-width:0;font:inherit;font-size:20px;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:inherit}\nbutton{font:inherit;padding:10px 22px;border:0;border-radius:8px;background:var(--ink);color:var(--bg);cursor:pointer}\nsection{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin-top:14px}\n.muted{color:var(--muted);font-size:14px}.up{color:var(--up)}.down{color:var(--down)}\n.price{font-size:34px;font-weight:700;line-height:1.2}\n.action{font-size:26px;font-weight:700}\ntable{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}\ntd{padding:8px 0;border-top:1px solid var(--line);vertical-align:top}tr:first-child td{border-top:0}\ntd:first-child{white-space:nowrap;padding-right:14px}td.n{text-align:right;white-space:nowrap;padding-left:10px}\n.now td{font-weight:700}\n.bar{display:flex;height:26px;border-radius:6px;overflow:hidden;font-size:13px;line-height:26px}\n.bar div{padding:0 8px;white-space:nowrap}.in{background:var(--down-bg);color:var(--down)}.out{background:var(--up-bg);color:var(--up);text-align:right}\n@media(min-width:900px){\nmain{max-width:1080px;padding-top:32px}form{max-width:520px}\n.cols{display:grid;grid-template-columns:1fr 1fr;gap:0 16px;align-items:start}\n}\n#recent{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}\n#recent button{padding:8px 14px;background:var(--card);color:inherit;border:1px solid var(--line)}\n</style>\n<main>\n<h1>個股籌碼判讀</h1>\n<form id=\"f\"><input id=\"code\" aria-label=\"股票代號\" placeholder=\"輸入代號，例如 0050\" autocomplete=\"off\" autocapitalize=\"characters\" maxlength=\"7\"><button>查詢</button></form>\n<div id=\"recent\" aria-label=\"最近查過\"></div>\n<p class=\"muted\" id=\"status\" role=\"status\"></p>\n<div id=\"out\"></div>\n</main>\n<script>\nconst $=id=>document.getElementById(id);\nconst esc=s=>String(s??\"\").replace(/[&<>\"']/g,c=>`&#${c.charCodeAt(0)};`);\nconst n=x=>x==null?\"—\":Number(x).toLocaleString(\"en-US\",{maximumFractionDigits:2});\nconst zone=z=>z?(z[0]===z[1]?n(z[0]):`${n(z[0])} – ${n(z[1])}`):\"—\";\nconst cls=x=>x>0?\"up\":x<0?\"down\":\"\";\nlet timer,seq=0,cur=\"\",recent=[];\ntry{recent=JSON.parse(localStorage.getItem(\"recent\"))||[]}catch{}\nfunction remember(q){\n  recent=[{code:q.code,name:q.name},...recent.filter(r=>r.code!==q.code)].slice(0,8);\n  try{localStorage.setItem(\"recent\",JSON.stringify(recent))}catch{}\n  showRecent();\n}\nfunction showRecent(){$(\"recent\").innerHTML=recent.map(r=>`<button type=\"button\" data-code=\"${esc(r.code)}\">${esc(r.code)} ${esc(r.name)}</button>`).join(\"\")}\nfunction render(d){\n  const q=d.quote,a=d.analysis,p=a.plan,ch=q.prev_close?q.price-q.prev_close:null;\n  const lv=(z,name,c)=>`<tr><td class=\"${c}\">${name}</td><td><b>${zone([z.low,z.high])}</b><br><span class=\"muted\">${esc(z.reasons.join(\"、\"))}</span></td><td class=\"n\">${z.strength}</td></tr>`;\n  const tot=(q.in_volume||0)+(q.out_volume||0),r=tot?q.out_volume/tot*100:0;\n  $(\"out\").innerHTML=`<div class=\"cols\"><div>\n<section><div>${esc(q.name)} ${esc(q.code)}</div>\n<div class=\"price ${cls(ch)}\">${n(q.price)}</div>\n<div class=\"${cls(ch)}\">${ch==null?\"\":`${ch>0?\"+\":\"\"}${ch.toFixed(2)}（${(ch/q.prev_close*100).toFixed(2)}%）`}</div>\n<div class=\"muted\">${esc(q.date)} ${esc(q.time)}${q.closed?\" 已收盤\":\" 盤中\"}　成交 ${n(q.volume)} 張</div></section>\n<section><div class=\"action ${cls(a.action===\"偏多\"?1:a.action===\"偏空\"?-1:0)}\">${esc(a.action)}</div>\n<div>${esc(a.verdict)}</div>${a.warnings.map(w=>`<div><b>注意：</b>${esc(w)}</div>`).join(\"\")}<div class=\"muted\">多空分數 ${a.score}（−100 到 +100）　資料完整度 ${Math.round(a.coverage*100)}%</div></section>\n<section><h2>參考價位</h2><table>\n<tr><td>買進區</td><td class=\"n\">${zone(p.buy)}</td></tr>\n<tr><td>賣出／減碼區</td><td class=\"n\">${zone(p.sell)}</td></tr>\n<tr><td>跌破就停損</td><td class=\"n\">${n(p.stop)}</td></tr>\n<tr><td>賺賠比</td><td class=\"n\">${p.risk_reward==null?\"—\":p.risk_reward+(p.risk_reward<1?\"（不划算）\":\"\")}</td></tr></table></section></div>\n<div><section><h2>賣壓與支撐</h2><table>\n${a.resistances.slice().reverse().map(z=>lv(z,\"賣壓\",\"down\")).join(\"\")||'<tr><td colspan=\"3\">上方沒有明顯賣壓</td></tr>'}\n<tr class=\"now\"><td>現價</td><td>${n(q.price)}</td><td></td></tr>\n${a.supports.map(z=>lv(z,\"支撐\",\"up\")).join(\"\")||'<tr><td colspan=\"3\">下方沒有明顯支撐</td></tr>'}</table></section></div></div>\n<section><h2>判斷依據</h2>${tot?`<div class=\"bar\"><div class=\"in\" style=\"width:${100-r}%\">內盤 ${(100-r).toFixed(0)}%</div><div class=\"out\" style=\"width:${r}%\">外盤 ${r.toFixed(0)}%</div></div>`:\"\"}\n<table>${a.factors.map(f=>`<tr><td>${esc(f.name)}</td><td>${esc(f.text)}</td><td class=\"n ${cls(f.score)}\">${f.score==null?\"不計\":(f.score>0?\"+\":\"\")+Math.round(f.score*100)}</td></tr>`).join(\"\")}</table></section>\n<p class=\"muted\">分數與價位是用固定規則算出來的，沒有經過回測，只供參考，不是投資建議。</p>`;\n}\nasync function load(code){\n  clearTimeout(timer);const me=++seq;\n  if(code!==cur)$(\"out\").innerHTML=\"\";\n  cur=code;$(\"status\").textContent=\"讀取中…\";\n  let closed=false;\n  try{\n    const r=await fetch(\"/api/quote?code=\"+encodeURIComponent(code)),d=await r.json();\n    if(me!==seq)return;\n    if(!r.ok)throw Error(d.error);\n    render(d);if(recent[0]?.code!==d.quote.code)remember(d.quote);closed=d.quote.closed;\n    $(\"status\").textContent=closed?\"\":\"盤中每 15 秒自動更新\";\n  }catch(e){if(me!==seq)return;$(\"status\").textContent=\"查不到：\"+e.message;return}\n  if(!closed)timer=setTimeout(()=>load(code),15000);\n}\nfunction go(c){$(\"code\").value=c;$(\"code\").blur();history.replaceState(null,\"\",\"?code=\"+encodeURIComponent(c));load(c)}\n$(\"f\").onsubmit=e=>{e.preventDefault();const c=$(\"code\").value.trim().toUpperCase();if(c)go(c)};\n$(\"recent\").onclick=e=>{const b=e.target.closest(\"button\");if(b)go(b.dataset.code)};\n// 從背景切回來時立刻更新，免得把昨天的價位當成現在的\ndocument.addEventListener(\"visibilitychange\",()=>{if(document.hidden)clearTimeout(timer);else if(cur)load(cur)});\nshowRecent();\nconst c0=new URLSearchParams(location.search).get(\"code\");if(c0){$(\"code\").value=c0;load(c0.toUpperCase())}\n</script>\n</html>\n";
const ICONS = {"180": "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", "192": "iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAIAAADdvvtQAAAPMUlEQVR4AeydB1QV1xaG1SiEICpREYjYjaCxRmPWSxRLjEovYowCAgpWBHt7lrxoFEHsYKcmSgldRI0ltqCJJguMFSsYBSwYIwoR8ja5LhcX4c6ZW+bMmdmu4TIz5z9l//tjmDnnXmxg0bY9buiA2g40qIf/0AENHECANDAPq9arhwAhBRo5gABpZB9WRoCQAY0cQIA0sg8rqw0QWocOVDmAAFW5gF9qO4AAqW0dVqxyAAGqcgG/1HYAAVLbOqxY5QACVOUCfqntAAKktnVYscoB4QGq6hW/JOMAAiSZVNIJBAGi47tkekWAJJNKOoEgQHR8l0yvCJBkUkknEASIju+S6ZUhgCTjuaQCQYAklU7hg0GAhPdcUj0iQJJKp/DBIEDCey6pHhEgSaVT+GAQIOE9l1SPcgBIUgkTWzAIkNgywth4ECDGEia24SJAYssIY+NBgBhLmNiGiwCJLSOMjQcBYixhYhsuAqQiI1jE7QACxO0RKlQ4gACpMAeLuB1AgLg9QoUKBxAgFeZgEbcDCBC3R6hQ4QACpMIcLOJ2AAHi9oi/QkY1ECAZJVsXoSJAunBVRm0iQDJKti5CRYB04aqM2kSAZJRsXYSKAOnCVRm1iQCJKtnsDQYBYi9nohoxAiSqdLA3GASIvZyJasQ0AWozpn+vtV9+Ej8dN7UdAAMt3D6iiBQ1gMxselq49DO0aE4xeAl0DQa2cfvIZJAlrVga0Oq4eb8OtLqWXr8m1la0gqIGkIG5Ma2YpdevgTk1M6kB9PTaPeklklZETy7dpdU1NYDyk89VlP1NK2wp9VtZ/rIg+RdaEVED6Nn1opxFCfeych7n3Hny+13c1HAArAMDf5sfV3r7oewAgoBL8x/d2H384oq0C18l46aGA2AdGPj87mMwk9ZG7QpEK2DsV7sOIEDa9VN2rSFAsku5csCaHiFAmjoo8/oIkMwB0DR8BEhTB3Vd38jI6JuVK04cP3bn1o2z2afXhgSbm5vrulPy9hEgcq8oKHv16nnk8CH3cWPbtmkD3ZuamrqNck1JSmzfvj0cimFDgMSQhdrH4OTokBgf18rEpEYxYBSxa2f9+vVrnKdyiABRsZ2702VLl2zcsF5PT69WaYcO7d3cRtVaJPBJBEhgw7m7a9qkSfzePRN8vFVL+/TurVqg49JXzSNAr4wQybcu77+fuS/j44/7c47H2LgZp0YAAQIkgMmkXQwb9llK8vcWFq1JKly6dJlEpmsNAqRrh0nbDwyYsWvHdkNDQ8IKWQcOEip1KkOAdGovUeNvv/32zu3bZs0MJFL/K1odtObyZbwC/euFzF9at34vLSXp88+HkfsQum59WPhWcr1OlXgF0qm9HI337/8R3DJbWpJ+puL58+cTfP3Wb9jI0a6AxQiQgGYrd+XtNX7Pt7HNmjZVPl3nUX5Bgb2j86FDP9SpoFHAHyAao5RYn40aNQoJDvpq+bKGDRsShpadfcbGxu7q1auEesFkCJBgVr/qqHnz5kmJCaPd3F4dE3yLiIwaM3bckz//JNAKLUGABHW8W9euWZkZPXv2IOy1vLx89px5y5Z/VVlZSVhFYJnEAYLV7A+6dYPnZIFtrbU7Zyen/ZkZrVq1qrX0zZPFxQ/cvhiTkJj4ZpF4zkgTIENDww3rQ69evpiWkpy5Lx12YG3SwMCAou9LFi+CIZEPICc318bW7tdffyOvQkUpQYBMTU0PZu2HH/fqFx5Ymzx6+BAsYgvvcuPGjWNjon19J5J3nZyS4jrKrbCoiLwKLaXUANLX14+K2F3rcpK5uXlKchL8UhPS644dO2RmpA0c8ClhpxUVFStWrgoInFVWVk5Yha5MQIAECTQ8bIuVVZ3zcjDpkhgfN2L4cEHGUm/woEEZaant2rUj7O7p06cenuO379hBqBeDTFIALV608LOhQ1Tbqqent21r2JTJk1TLNC/1nz4tMmIX3I0RNpV3/bqNncPJU6cJ9SKRSQcgRweHSX6+JLbWr19/4YL569aGwA6Jnq8G7r3CtmyeO2c2eftHjh61s3e8ffs2376o6yUCUJ/evUPXBvNy09XVJToyApLNqxan2MzMLD012c7WhlP5WrBp8xYv7wmlpaWvzzC0IwWA4CYjMnI3rA/w9d3aemBqclKLFs35VqxL/2GfPjBP2KVLl7oENc7D4uiUqdOCQ9bWOM/QIfMANW3SJDpyN9wdq2e6lZXl/n0Z73furF716rU8PNyTkxKNjY2rn1Sxf+/ePWfXUfsy96vQiL+IbYBgMRKuPXAF0sRomBpOTUnq27ev2o289dZbsDi68uv/kbfwy7lzw0faXrx4ibyKOJUsAFS3c3DfA7816i4nLYFnpbg939rb25FWqKZr1qxZQvxeXoujMTGxbqPHlJSUVGuG1V2GAfLz9XVydNSW8XALtWXTxpmBAbwaVCyO9v3wQ8JaL1++hMXRxUuWVlRUEFYRuYxVgIYOGfLfxQtJzL167RqJTKEBgEKC1yj2OV8d7O1gcRQmuDmVCsGjR49Gf/GlyBdHFUMlf2USIEtLy/CwzSRBnjt//rNhw719JrwoKyPRg2a026jvE+Leeecd2FexLZg/b/MmHm8tvfD77yNt7eHWR0WbLBaxB1DLli1iY6JI5m/yCwq8vHwgK4ePHHV1dYMLAOyTbP369UtLTYab61rFjRs3hinmqVMm11pa68mMfZnOLq7w2FVrKdMnGQMI1kpjo6NNWrbkNB3Wlca5e75+F1/uhQuwUHD7zh3OigoBPNhnZqRbWtac0Wnbtm1mRtqQwYMVMs7XysrK1UFrpk6bXsbI4ihnRDUEjAEUrnKt9HVscIvqM9H31q1br8/Azh9//GFn50D+Dhu41ME048CBA6CuYvv0k/8APeSzBgCxt89E8XwERxGFdl9ZAghWlzjXShXuzJu/8MyZs/UUB9Ve4YLk6OyyPyur2jlVuwYGBrHRUa4uziCC9dfYmGgjIyPYJ9kAX7jmHT12jETMroYZgJydnGB9m8Tonbt2q37SmTR56pawcJKmFJp1oWththrWXxs0ILXrxx+P27K5OKoImfyV1BHyFnWhhLXSkOAgkpZPnDj59YqVnMqgNcGBs2bDDQqnUiHo1q2rYofkNXzrNk8vb/j9RSJmXcMAQK1bvwfrFTDRx+n1tby8iX6T/vnnH04lCJKSkiHNsJwJ+9raXpSVweLoqtVBhGPQVr8U2xE7QPDMHBUZQbJW+vjxYw9PL15AHD9+ApYzHzx4oJUEFBYVubgwvzjK1wpRAwT3HLt37ujcqRNnVGVlZe6eXvCcxamsIYDlTJjfu3HjZo3zfA9hhnDESFuYLeRbkXW9qAFaE7SK5G91QQ5mBATm5ubCjhpbYWGhvaPTzz//rEZdRZX4hARYHH348KHiUFav4gXIx9trNNnnf0PXrd+fdUCTtMEN7xdfjktLT3/VCPE3WBz979Jlc+bOh5kn4kqSEooUoEGDrJcvW1qP4F9qappW/twJoDDdP4BXUyUlJWPGukdHxxAMU7ISMQLUqWPHrWFbSCzPycmZPXceiZJQAxezaf4zSC4nV65cGT7S9uzZs4QtS1UmOoCMjY2/jY3mXAyHfMDapMd47/LyctjX4paenjF2nMezZ89UtHnw4CF7R2cYgAqNTIrEBZCenl5MVISZmRmn+6WlpbBWCo/unEo1BD9lZzs4Ot+/f//NujDBExwSOtFv0osXL94sleEZcQEUGhLcowfRnz7xmzQ57/p13SUM5iRhJSslNbV6F3fy84HaTZuJ3opUvaKE90UEUMAMfwcHexKvlyxdfvzESRKlJhqYYJwRMNPO3nHrtu37MjMDAmd9OsD65KlTmrQpvbpiAWjkiOGzZ80k8RcmXaKio0mUWtHk5OZ+s2r1lKnTk1NSuBuUn0IUAHXv3n3jhvUk5mdnn5k3fyGJEjXCOEAfIFNTU7hx1tfX5wz45s2bPhN9yZfQORtEgeYOUAbIwMAAHtrfffddzkhKnjwZ5+H5119/cSpRIKQDlAFavWolyVopOOLtPaGg4C7s4CYqB2gC1KNHd2cnJxI7/GcEnjt/nkSJGoEdoAnQKFdXkmhh3iU1LY1EiRrhHaAJkIlJS86Afzh8BGZ+OWXMC5gNgCZAf5f/rdo3mIOZMnWaag2W0nWAJkCnTv+kIvii4mJvnwllxB9JVtEUFunOAZoAZR04UNeDFXDj7jG+uFg771bWnX3YMk2ASkpKPL283vzIOqyxu3uOF8n/yIeIqHaAJkAwsry864OHDtsbF5efXwCHMNf83Z69n4+wqfVzpSDATWwOUAYI7IDrDSxvfTJgYJt2HawHD12wcFFhYSGcx40JB+gDxIRN4h0k7ZEhQLQzwHj/CBDjCaQ9fASIdgYY7x8BYjyBtIdPE6Ameg1tLN7z/8ByZncr3NRwAKwDA8FGihRRA6hTU6PTjjZbrT+e26vbzJ5dcVPDAbAODDzlNBLMpMUQNYD8P+jSRL8RrbCl1G9TPT0/q868I9JSBWoA9SB4G6uWYpR+M/1atqAVJDWAip/jJzu1lnSKZlID6HRhsdb8k31DJ+8X0fKAGkDhF6/E5yn9HWdaFrDe73fXbm68cJlWFNQAKquonJN9rmdCukvWsdGHfsRNDQfAOjBwwRmaHzegBpDiJ+ZxWfkvDx5mFz7ATQ0HwDowUOEkrVfKANEKG/tV3wHlmgiQsh94xNMBBIinYShXdgABUvYDj3g6gADxNAzlyg4gQMp+4BFPBxAgnoahXNkBBEjZDzzi6QAPgHi2jHJZOIAAySLNugsSAdKdt7JoGQGSRZp1FyQCpDtvZdEyAiSLNOsuSARId97KomUhAJKFkXINEgGSa+a1FDcCpCUj5doMAiTXzGspbgRIS0bKtRkESK6Z11LcCJCWjJRrM6IGSK5JYSluBIilbIlwrAiQCJPC0pAQIJayJcKxIkAiTApLQ0KAWMqWCMeKAIkwKSwNSZoAsZQBxseKADGeQNrDR4BoZ4Dx/hEgxhNIe/gIEO0MMN4/AsR4AmkPHwGinQHG+0eAlBKIB3wdQID4OoZ6JQcQICU78ICvAwgQX8dQr+QAAqRkBx7wdQAB4usY6pUcQICU7MADvg4gQHwdq10v27MIkGxTr53AESDt+CjbVhAg2aZeO4EjQNrxUbatIECyTb12AkeAtOOjbFtBgCinnvXu/w8AAP//8LtrvQAAAAZJREFUAwAATtu5HBfcWAAAAABJRU5ErkJggg==", "512": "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"}; // {尺寸: base64 PNG}
const MANIFEST = {
  name: "個股籌碼判讀", short_name: "籌碼判讀", lang: "zh-Hant", id: "/", start_url: "/", scope: "/",
  display: "standalone", background_color: "#1d1f21", theme_color: "#1d1f21",
  icons: ["192", "512"].flatMap(n => ["any", "maskable"].map(purpose =>
    ({ src: `/icon-${n}.png`, sizes: `${n}x${n}`, type: "image/png", purpose }))),
};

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
    if (url.pathname === "/manifest.webmanifest")
      return new Response(JSON.stringify(MANIFEST), { headers: { "Content-Type": "application/manifest+json; charset=utf-8" } });
    const icon = /^\/icon-(\d+)\.png$/.exec(url.pathname);
    if (icon && ICONS[icon[1]])
      return new Response(Uint8Array.from(atob(ICONS[icon[1]]), c => c.charCodeAt(0)),
        { headers: { "Content-Type": "image/png", "Cache-Control": "public, max-age=86400" } });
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
