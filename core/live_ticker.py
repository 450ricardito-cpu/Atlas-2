import json
import streamlit.components.v1 as components


def _extract_binance_symbol(ticker: str) -> str:
    t = (ticker or "BTC/USDT").upper().strip()
    t = t.split(":")[0]
    if t == "GC=F":
        return "PAXGUSDT"
    if "=X" in t or "=F" in t or "^" in t:
        return ""
    if "/" in t:
        base, quote = t.split("/", 1)
        quote = "USDT" if quote in ("USD", "USDT", "USDC") else quote
        return f"{base}{quote}"
    if t.endswith("-USD"):
        return t.replace("-USD", "USDT")
    if t.endswith("USDT"):
        return t
    return ""


def render_live_market_tape(dark_mode: bool = True) -> None:
    """Renderiza una cinta de precios en tiempo real (Crypto Spot/Futuros, Oro, Forex e Índices) sin recargar la página."""
    bg = "rgba(10, 14, 24, 0.88)" if dark_mode else "rgba(255, 255, 255, 0.92)"
    border = "rgba(56, 189, 248, 0.25)" if dark_mode else "rgba(15, 23, 42, 0.12)"
    txt = "#f8fafc" if dark_mode else "#0f172a"
    muted = "#94a3b8" if dark_mode else "#64748b"

    html = f"""
    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: 'Inter', system-ui, sans-serif; }}
        body {{ background: transparent; overflow: hidden; }}
        .tape-wrap {{
          display: flex; align-items: center; gap: 10px;
          background: {bg}; border: 1px solid {border}; border-radius: 14px;
          padding: 7px 12px; width: 100%; overflow: hidden;
        }}
        .live-dot {{
          display: inline-flex; align-items: center; gap: 5px;
          font-size: 10.5px; font-weight: 800; color: #10b981;
          letter-spacing: 0.05em; white-space: nowrap; flex-shrink: 0;
          padding-right: 8px; border-right: 1px solid {border};
        }}
        .pulse {{
          width: 7px; height: 7px; border-radius: 50%; background: #10b981;
          box-shadow: 0 0 8px #10b981; animation: p 1.2s infinite;
        }}
        @keyframes p {{ 0%,100% {{ opacity: 1; transform: scale(1); }} 50% {{ opacity: 0.45; transform: scale(0.8); }} }}
        .tape-scroll {{
          display: flex; align-items: center; gap: 14px; overflow-x: auto;
          scrollbar-width: none; width: 100%;
        }}
        .tape-scroll::-webkit-scrollbar {{ display: none; }}
        .tk-item {{
          display: inline-flex; align-items: center; gap: 6px;
          padding: 3px 8px; border-radius: 8px; flex-shrink: 0;
          background: rgba(148, 163, 184, 0.08);
          transition: background 0.25s ease;
        }}
        .tk-item.flash-up {{ background: rgba(16, 185, 129, 0.25); }}
        .tk-item.flash-dn {{ background: rgba(239, 68, 68, 0.25); }}
        .tk-sym {{ font-size: 11px; font-weight: 700; color: {txt}; }}
        .tk-prc {{ font-size: 11.5px; font-weight: 800; color: {txt}; font-variant-numeric: tabular-nums; }}
        .tk-chg {{ font-size: 10px; font-weight: 700; font-variant-numeric: tabular-nums; }}
        .up {{ color: #10b981; }}
        .dn {{ color: #ef4444; }}
        .flat {{ color: {muted}; }}
      </style>
    </head>
    <body>
      <div class="tape-wrap">
        <div class="live-dot"><span class="pulse"></span> EN VIVO</div>
        <div class="tape-scroll" id="tape"></div>
      </div>
      <script>
        const ASSETS = [
          {{ sym: "BTC/USDT", ws: "btcusdt", dec: 2 }},
          {{ sym: "ETH/USDT", ws: "ethusdt", dec: 2 }},
          {{ sym: "SOL/USDT", ws: "solusdt", dec: 2 }},
          {{ sym: "BNB/USDT", ws: "bnbusdt", dec: 2 }},
          {{ sym: "XRP/USDT", ws: "xrpusdt", dec: 4 }},
          {{ sym: "DOGE/USDT", ws: "dogeusdt", dec: 5 }},
          {{ sym: "ADA/USDT", ws: "adausdt", dec: 4 }},
          {{ sym: "AVAX/USDT", ws: "avaxusdt", dec: 2 }},
          {{ sym: "ORO (XAU)", ws: "paxgusdt", dec: 2 }},
          {{ sym: "EUR/USD", fxBase: "EUR", fxQuote: "USD", dec: 5 }},
          {{ sym: "GBP/USD", fxBase: "GBP", fxQuote: "USD", dec: 5 }},
          {{ sym: "USD/JPY", fxBase: "USD", fxQuote: "JPY", dec: 3 }},
          {{ sym: "US 500", yf: "^GSPC", dec: 2 }},
          {{ sym: "US 100", yf: "^NDX", dec: 2 }},
          {{ sym: "NVDA", yf: "NVDA", dec: 2 }},
          {{ sym: "AAPL", yf: "AAPL", dec: 2 }}
        ];
        const state = {{}};
        const tape = document.getElementById("tape");

        function fmt(v, d) {{
          if (v === undefined || v === null || isNaN(v)) return "—";
          return Number(v).toLocaleString("en-US", {{ minimumFractionDigits: d, maximumFractionDigits: d }});
        }}

        function getKey(a) {{
          return a.ws || a.yf || (a.fxBase + a.fxQuote);
        }}

        function renderAll() {{
          tape.innerHTML = ASSETS.map(a => {{
            const k = getKey(a);
            const st = state[k] || {{}};
            const chg = st.chg;
            const cls = chg > 0 ? "up" : (chg < 0 ? "dn" : "flat");
            const sign = chg > 0 ? "+" : "";
            const flash = st.flash || "";
            const prefix = a.fxBase ? "" : "$";
            return `<div class="tk-item ${{flash}}" id="tk_${{k.replace(/[^a-zA-Z0-9]/g,'_')}}">
              <span class="tk-sym">${{a.sym}}</span>
              <span class="tk-prc">${{st.p ? prefix + fmt(st.p, a.dec) : "..."}}</span>
              <span class="tk-chg ${{cls}}">${{chg !== undefined ? sign + chg.toFixed(2) + "%" : ""}}</span>
            </div>`;
          }}).join("");
        }}

        function updateTick(key, newPrice, chgPct) {{
          const prev = state[key]?.p;
          let flash = "";
          if (prev !== undefined && newPrice > prev) flash = "flash-up";
          else if (prev !== undefined && newPrice < prev) flash = "flash-dn";
          state[key] = {{ p: newPrice, chg: chgPct, flash }};
          const safeId = "tk_" + key.replace(/[^a-zA-Z0-9]/g, "_");
          const el = document.getElementById(safeId);
          if (!el) {{ renderAll(); return; }}
          const a = ASSETS.find(x => getKey(x) === key);
          el.className = "tk-item " + flash;
          el.querySelector(".tk-prc").textContent = (a && a.fxBase ? "" : "$") + fmt(newPrice, a ? a.dec : 2);
          const cEl = el.querySelector(".tk-chg");
          if (chgPct !== undefined) {{
            cEl.className = "tk-chg " + (chgPct > 0 ? "up" : (chgPct < 0 ? "dn" : "flat"));
            cEl.textContent = (chgPct > 0 ? "+" : "") + chgPct.toFixed(2) + "%";
          }}
          if (flash) setTimeout(() => {{ if (el) el.className = "tk-item"; }}, 350);
        }}

        renderAll();

        // 1) Binance Multi-Stream WebSocket (sub-second live ticks!)
        const streams = ASSETS.filter(a => a.ws).map(a => a.ws + "@miniTicker").join("/");
        function connectWS() {{
          try {{
            const ws = new WebSocket("wss://stream.binance.com:9443/stream?streams=" + streams);
            ws.onmessage = (ev) => {{
              try {{
                const msg = JSON.parse(ev.data);
                const d = msg.data;
                if (!d || !d.s) return;
                const key = d.s.toLowerCase();
                const close = parseFloat(d.c);
                const open = parseFloat(d.o);
                const chg = open > 0 ? ((close - open) / open) * 100 : 0;
                updateTick(key, close, chg);
              }} catch (_) {{}}
            }};
            ws.onclose = () => setTimeout(connectWS, 3000);
          }} catch (_) {{}}
        }}
        connectWS();

        // 2) REST fallback + Forex + Yahoo Indices/Stocks
        async function pollRest() {{
          if (document.hidden) return;
          try {{
            const r = await fetch("https://data-api.binance.vision/api/v3/ticker/24hr");
            if (r.ok) {{
              const arr = await r.json();
              const map = {{}};
              for (const it of arr) map[it.symbol.toLowerCase()] = it;
              for (const a of ASSETS) {{
                if (a.ws && map[a.ws] && !state[a.ws]) {{
                  updateTick(a.ws, parseFloat(map[a.ws].lastPrice), parseFloat(map[a.ws].priceChangePercent));
                }}
              }}
            }}
          }} catch (_) {{}}
          await Promise.allSettled(ASSETS.filter(x => x.fxBase).map(async (a) => {{
            try {{
              const fx = await fetch("https://open.er-api.com/v6/latest/" + a.fxBase);
              if (fx.ok) {{
                const jd = await fx.json();
                if (jd?.rates?.[a.fxQuote]) updateTick(getKey(a), jd.rates[a.fxQuote], undefined);
              }}
            }} catch (_) {{}}
          }}));
          await Promise.allSettled(ASSETS.filter(x => x.yf).map(async (a) => {{
            try {{
              const url = "https://query1.finance.yahoo.com/v8/finance/chart/" + encodeURIComponent(a.yf) + "?interval=1m&range=1d";
              const r = await fetch("https://api.allorigins.win/raw?url=" + encodeURIComponent(url));
              if (r.ok) {{
                const jd = await r.json();
                const meta = jd?.chart?.result?.[0]?.meta;
                if (meta?.regularMarketPrice) {{
                  const p = parseFloat(meta.regularMarketPrice);
                  const prev = parseFloat(meta.chartPreviousClose || p);
                  const chg = prev > 0 ? ((p - prev) / prev) * 100 : 0;
                  updateTick(a.yf, p, chg);
                }}
              }}
            }} catch (_) {{}}
          }}));
        }}
        pollRest();
        setInterval(pollRest, 6000);
      </script>
    </body>
    </html>
    """
    components.html(html, height=48, scrolling=False)


def render_live_asset_widget(
    ticker: str,
    initial_price: float,
    sl_price: float | None = None,
    tp_price: float | None = None,
    dark_mode: bool = True,
    is_futures: bool = False,
    display_name: str = "",
) -> None:
    """Widget en tiempo real para cualquier activo (Crypto Spot/Futuros, Forex, Oro, Índices y Acciones) con distancia viva a SL/TP."""
    bsym = _extract_binance_symbol(ticker)
    is_fut = bool(is_futures or (":" in (ticker or "")))
    if bsym == "PAXGUSDT":
        is_fut = False
    bg = "rgba(15, 23, 42, 0.85)" if dark_mode else "rgba(255, 255, 255, 0.94)"
    border = "rgba(56, 189, 248, 0.30)" if dark_mode else "rgba(15, 23, 42, 0.14)"
    txt = "#f8fafc" if dark_mode else "#0f172a"
    muted = "#94a3b8" if dark_mode else "#64748b"
    dec = 4 if initial_price < 2 else (2 if initial_price >= 20 else 3)
    if initial_price < 0.01:
        dec = 6

    shown_name = display_name.strip() or ticker
    payload = json.dumps({
        "ticker": ticker,
        "shownName": shown_name,
        "bsym": bsym.lower(),
        "bsymUpper": bsym,
        "isFut": is_fut,
        "initPrice": float(initial_price or 0),
        "sl": float(sl_price) if sl_price else None,
        "tp": float(tp_price) if tp_price else None,
        "dec": dec,
    })

    html = f"""
    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: 'Inter', system-ui, sans-serif; }}
        body {{ background: transparent; }}
        .live-box {{
          display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px;
          background: {bg}; border: 1px solid {border}; border-radius: 14px; padding: 10px 14px;
        }}
        .left {{ display: flex; align-items: center; gap: 10px; }}
        .badge {{
          display: inline-flex; align-items: center; gap: 5px;
          background: rgba(16, 185, 129, 0.16); color: #10b981;
          border: 1px solid rgba(16, 185, 129, 0.35);
          padding: 3px 8px; border-radius: 999px; font-size: 10px; font-weight: 800;
        }}
        .dot {{ width: 6px; height: 6px; border-radius: 50%; background: #10b981; animation: bl 1s infinite; }}
        @keyframes bl {{ 0%,100% {{ opacity: 1; }} 50% {{ opacity: 0.35; }} }}
        .prc {{ font-size: 20px; font-weight: 900; color: {txt}; font-variant-numeric: tabular-nums; transition: color 0.25s; }}
        .prc.up {{ color: #10b981; }}
        .prc.dn {{ color: #ef4444; }}
        .meta {{ font-size: 11px; color: {muted}; font-weight: 600; }}
        .right {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 11px; font-weight: 700; }}
        .pill {{ padding: 4px 9px; border-radius: 8px; background: rgba(148,163,184,0.1); color: {txt}; }}
      </style>
    </head>
    <body>
      <div class="live-box">
        <div class="left">
          <span class="badge"><span class="dot"></span> VIVO</span>
          <div>
            <div class="prc" id="livePrc">—</div>
            <div class="meta" id="liveMeta">{shown_name} · Tiempo real</div>
          </div>
        </div>
        <div class="right" id="liveRight"></div>
      </div>
      <script>
        const CFG = {payload};
        let lastP = CFG.initPrice;
        const prcEl = document.getElementById("livePrc");
        const metaEl = document.getElementById("liveMeta");
        const rightEl = document.getElementById("liveRight");

        function fmt(v) {{
          if (!v || isNaN(v)) return "—";
          return "$" + Number(v).toLocaleString("en-US", {{ minimumFractionDigits: CFG.dec, maximumFractionDigits: CFG.dec }});
        }}

        function updateUI(p, chgPct, srcLabel) {{
          const dir = p > lastP ? "up" : (p < lastP ? "dn" : "");
          lastP = p;
          prcEl.textContent = fmt(p);
          if (dir) {{
            prcEl.className = "prc " + dir;
            setTimeout(() => {{ prcEl.className = "prc"; }}, 420);
          }}
          const chgStr = chgPct !== undefined ? ` · 24h: ${{chgPct >= 0 ? "+" : ""}}${{chgPct.toFixed(2)}}%` : "";
          metaEl.textContent = `${{CFG.shownName}}${{chgStr}} · ${{srcLabel}}`;

          let pills = "";
          if (CFG.sl && CFG.tp) {{
            const distTp = ((CFG.tp - p) / p) * 100;
            const distSl = ((p - CFG.sl) / p) * 100;
            pills += `<span class="pill" style="color:#10b981">TP: ${{fmt(CFG.tp)}} (${{distTp >= 0 ? "+" : ""}}${{distTp.toFixed(2)}}%)</span>`;
            pills += `<span class="pill" style="color:#ef4444">SL: ${{fmt(CFG.sl)}} (${{distSl >= 0 ? "-" : "+"}}${{Math.abs(distSl).toFixed(2)}}%)</span>`;
          }}
          rightEl.innerHTML = pills;
        }}

        updateUI(CFG.initPrice, undefined, "Sincronizando...");

        if (CFG.bsym) {{
          const wsUrl = CFG.isFut
            ? ("wss://fstream.binance.com/ws/" + CFG.bsym + "@miniTicker")
            : ("wss://stream.binance.com:9443/ws/" + CFG.bsym + "@miniTicker");
          const restUrl = CFG.isFut
            ? ("https://fapi.binance.com/fapi/v1/ticker/24hr?symbol=" + CFG.bsymUpper)
            : ("https://data-api.binance.vision/api/v3/ticker/24hr?symbol=" + CFG.bsymUpper);
          const lbl = CFG.isFut ? "Binance Futuros Live" : (CFG.bsym === "paxgusdt" ? "Oro Spot Live" : "Binance Spot Live");

          function connect() {{
            try {{
              const ws = new WebSocket(wsUrl);
              ws.onmessage = (ev) => {{
                const d = JSON.parse(ev.data);
                const c = parseFloat(d.c), o = parseFloat(d.o);
                const chg = o > 0 ? ((c - o) / o) * 100 : 0;
                updateUI(c, chg, lbl);
              }};
              ws.onclose = () => setTimeout(connect, 2500);
            }} catch (_) {{}}
          }}
          connect();
          async function pollBin() {{
            try {{
              const r = await fetch(restUrl);
              if (r.ok) {{
                const d = await r.json();
                updateUI(parseFloat(d.lastPrice), parseFloat(d.priceChangePercent), lbl);
              }}
            }} catch (_) {{}}
          }}
          pollBin();
          setInterval(pollBin, 3500);
        }} else if (CFG.ticker.includes("=X")) {{
          const base = CFG.ticker.slice(0, 3);
          const quote = CFG.ticker.slice(3, 6);
          async function pollFx() {{
            try {{
              const r = await fetch("https://open.er-api.com/v6/latest/" + base);
              if (r.ok) {{
                const d = await r.json();
                if (d?.rates?.[quote]) updateUI(d.rates[quote], undefined, "Forex En Vivo");
              }}
            }} catch (_) {{}}
          }}
          pollFx();
          setInterval(pollFx, 3500);
        }} else {{
          async function pollYahoo() {{
            try {{
              const url = "https://query1.finance.yahoo.com/v8/finance/chart/" + encodeURIComponent(CFG.ticker) + "?interval=1m&range=1d";
              const r = await fetch("https://api.allorigins.win/raw?url=" + encodeURIComponent(url));
              if (r.ok) {{
                const jd = await r.json();
                const meta = jd?.chart?.result?.[0]?.meta;
                if (meta?.regularMarketPrice) {{
                  const p = parseFloat(meta.regularMarketPrice);
                  const prev = parseFloat(meta.chartPreviousClose || p);
                  const chg = prev > 0 ? ((p - prev) / prev) * 100 : 0;
                  updateUI(p, chg, "Mercado En Vivo");
                }}
              }}
            }} catch (_) {{}}
          }}
          pollYahoo();
          setInterval(pollYahoo, 5000);
        }}
      </script>
    </body>
    </html>
    """
    components.html(html, height=68, scrolling=False)
