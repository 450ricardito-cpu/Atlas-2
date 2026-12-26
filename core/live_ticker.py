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
    """Renderiza barra horizontal de tarjetas con precios en tiempo real + reloj local (UTC-4) al estilo pro-trader."""
    wrap_bg = "#0A0E14" if dark_mode else "#F8FAFC"
    wrap_bd = "rgba(255,255,255,0.08)" if dark_mode else "rgba(15,23,42,0.10)"
    card_bg = "rgba(255,255,255,0.035)" if dark_mode else "#FFFFFF"
    card_bd = "rgba(255,255,255,0.07)" if dark_mode else "rgba(15,23,42,0.09)"
    active_bg = "rgba(59,130,246,0.14)" if dark_mode else "rgba(37,99,235,0.09)"
    active_bd = "rgba(96,165,250,0.68)" if dark_mode else "rgba(37,99,235,0.55)"
    txt = "#F8FAFC" if dark_mode else "#0F172A"
    muted = "#94A3B8" if dark_mode else "#64748B"

    html = f"""
    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: 'Inter', system-ui, -apple-system, sans-serif; }}
        body {{ background: transparent; overflow: hidden; }}
        .strip {{
          display: flex; align-items: center; gap: 10px;
          background: {wrap_bg}; border: 1px solid {wrap_bd}; border-radius: 16px;
          padding: 7px 12px; width: 100%; overflow: hidden;
          box-shadow: 0 10px 28px rgba(0,0,0,0.28);
        }}
        .cards {{
          display: flex; align-items: center; gap: 8px; overflow-x: auto;
          scrollbar-width: none; flex: 1; min-width: 0;
        }}
        .cards::-webkit-scrollbar {{ display: none; }}
        .card {{
          display: flex; align-items: center; gap: 9px;
          padding: 7px 12px; border-radius: 12px; flex-shrink: 0;
          background: {card_bg}; border: 1px solid {card_bd};
          cursor: pointer; transition: border-color 0.2s ease, background 0.2s ease;
        }}
        .card:hover {{ border-color: rgba(163,230,53,0.45); }}
        .card.active {{
          background: {active_bg}; border: 1.5px solid {active_bd};
          box-shadow: 0 0 16px rgba(59,130,246,0.18);
        }}
        .card.flash-up {{ background: rgba(16,185,129,0.20); }}
        .card.flash-dn {{ background: rgba(244,63,94,0.20); }}
        .badge {{
          width: 28px; height: 28px; border-radius: 999px;
          display: flex; align-items: center; justify-content: center;
          font-size: 12px; font-weight: 900; color: #FFFFFF; flex-shrink: 0;
        }}
        .meta {{ display: flex; flex-direction: column; line-height: 1.18; }}
        .sym {{ font-size: 11px; font-weight: 800; color: {txt}; letter-spacing: 0.01em; }}
        .card.active .sym {{ color: #93C5FD; }}
        .row {{ display: flex; align-items: baseline; gap: 6px; margin-top: 1px; }}
        .prc {{ font-size: 11.4px; font-weight: 700; color: {txt}; font-variant-numeric: tabular-nums; }}
        .chg {{ font-size: 10.2px; font-weight: 800; font-variant-numeric: tabular-nums; }}
        .up {{ color: #4ADE80; }}
        .dn {{ color: #FB7185; }}
        .flat {{ color: {muted}; }}
        .clock {{
          flex-shrink: 0; padding-left: 12px; border-left: 1px solid {wrap_bd};
          display: flex; flex-direction: column; align-items: flex-end; line-height: 1.15;
          min-width: 96px;
        }}
        .clk-date {{ font-size: 9.5px; font-weight: 600; color: {muted}; text-transform: lowercase; }}
        .clk-time {{ font-size: 15px; font-weight: 800; color: {txt}; font-variant-numeric: tabular-nums; letter-spacing: -0.02em; }}
        .clk-tz {{ font-size: 8.8px; font-weight: 700; color: {muted}; }}
      </style>
    </head>
    <body>
      <div class="strip">
        <div class="cards" id="cards"></div>
        <div class="clock">
          <span class="clk-date" id="clk-date">—</span>
          <span class="clk-time" id="clk-time">--:--:--</span>
          <span class="clk-tz">UTC-4</span>
        </div>
      </div>
      <script>
        const ASSETS = [
          {{ sym: "BTC/USD", ws: "btcusdt", dec: 2, ico: "₿", bg: "linear-gradient(135deg,#F97316,#F59E0B)" }},
          {{ sym: "ETH/USD", ws: "ethusdt", dec: 2, ico: "Ξ", bg: "linear-gradient(135deg,#6366F1,#818CF8)" }},
          {{ sym: "EUR/USD", fxBase: "EUR", fxQuote: "USD", dec: 4, ico: "€", bg: "linear-gradient(135deg,#1D4ED8,#3B82F6)" }},
          {{ sym: "GBP/USD", fxBase: "GBP", fxQuote: "USD", dec: 4, ico: "£", bg: "linear-gradient(135deg,#0F766E,#14B8A6)" }},
          {{ sym: "USD/JPY", fxBase: "USD", fxQuote: "JPY", dec: 2, ico: "¥", bg: "linear-gradient(135deg,#DC2626,#F43F5E)" }},
          {{ sym: "XAU/USD", ws: "paxgusdt", dec: 2, ico: "Au", bg: "linear-gradient(135deg,#CA8A04,#EAB308)" }},
          {{ sym: "US100", yf: "^NDX", dec: 2, ico: "NDX", bg: "linear-gradient(135deg,#334155,#475569)" }},
          {{ sym: "SOL/USD", ws: "solusdt", dec: 2, ico: "S", bg: "linear-gradient(135deg,#7C3AED,#2DD4BF)" }}
        ];
        let activeKey = "btcusdt";
        const state = {{}};
        const cardsEl = document.getElementById("cards");

        function fmt(v, d) {{
          if (v === undefined || v === null || isNaN(v)) return "—";
          return Number(v).toLocaleString("en-US", {{ minimumFractionDigits: d, maximumFractionDigits: d }});
        }}
        function getKey(a) {{ return a.ws || a.yf || (a.fxBase + a.fxQuote); }}

        function renderAll() {{
          cardsEl.innerHTML = ASSETS.map(a => {{
            const k = getKey(a);
            const st = state[k] || {{}};
            const chg = st.chg;
            const cls = chg > 0 ? "up" : (chg < 0 ? "dn" : "flat");
            const sign = chg > 0 ? "+" : "";
            const isAct = k === activeKey ? "active" : "";
            const fsz = a.ico.length >= 3 ? "9px" : (a.ico.length === 2 ? "10px" : "13px");
            return `<div class="card ${{isAct}}" id="tk_${{k.replace(/[^a-zA-Z0-9]/g,'_')}}" onclick="window.setAct('${{k}}')">
              <div class="badge" style="background:${{a.bg}};font-size:${{fsz}};">${{a.ico}}</div>
              <div class="meta">
                <span class="sym">${{a.sym}}</span>
                <span class="row">
                  <span class="prc">${{st.p ? fmt(st.p, a.dec) : "..."}}</span>
                  <span class="chg ${{cls}}">${{chg !== undefined ? sign + chg.toFixed(2) + " %" : ""}}</span>
                </span>
              </div>
            </div>`;
          }}).join("");
        }}
        window.setAct = (k) => {{
          activeKey = k;
          document.querySelectorAll(".card").forEach(c => c.classList.remove("active"));
          const el = document.getElementById("tk_" + k.replace(/[^a-zA-Z0-9]/g, "_"));
          if (el) el.classList.add("active");
        }};

        function updateTick(key, newPrice, chgPct) {{
          const prev = state[key]?.p;
          let flash = "";
          if (prev !== undefined && newPrice > prev) flash = "flash-up";
          else if (prev !== undefined && newPrice < prev) flash = "flash-dn";
          state[key] = {{ p: newPrice, chg: chgPct !== undefined ? chgPct : state[key]?.chg }};
          const el = document.getElementById("tk_" + key.replace(/[^a-zA-Z0-9]/g, "_"));
          if (!el) {{ renderAll(); return; }}
          const a = ASSETS.find(x => getKey(x) === key);
          el.querySelector(".prc").textContent = fmt(newPrice, a ? a.dec : 2);
          if (state[key].chg !== undefined) {{
            const cEl = el.querySelector(".chg");
            const c = state[key].chg;
            cEl.className = "chg " + (c > 0 ? "up" : (c < 0 ? "dn" : "flat"));
            cEl.textContent = (c > 0 ? "+" : "") + c.toFixed(2) + " %";
          }}
          if (flash) {{
            el.classList.add(flash);
            setTimeout(() => el.classList.remove("flash-up", "flash-dn"), 320);
          }}
        }}

        function tickClock() {{
          const now = new Date();
          const ve = new Date(now.toLocaleString("en-US", {{ timeZone: "America/Caracas" }}));
          const days = ["dom", "lun", "mar", "mié", "jue", "vie", "sáb"];
          const mons = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
          document.getElementById("clk-date").textContent = `${{days[ve.getDay()]}}, ${{ve.getDate()}} ${{mons[ve.getMonth()]}} ${{ve.getFullYear()}}`;
          const hh = String(ve.getHours()).padStart(2, "0");
          const mm = String(ve.getMinutes()).padStart(2, "0");
          const ss = String(ve.getSeconds()).padStart(2, "0");
          document.getElementById("clk-time").textContent = `${{hh}}:${{mm}}:${{ss}}`;
        }}
        renderAll();
        tickClock();
        setInterval(tickClock, 1000);

        // 1) Binance WebSocket
        const streams = ASSETS.filter(a => a.ws).map(a => a.ws + "@miniTicker").join("/");
        function connectWS() {{
          try {{
            const ws = new WebSocket("wss://stream.binance.com:9443/stream?streams=" + streams);
            ws.onmessage = (ev) => {{
              try {{
                const d = JSON.parse(ev.data).data;
                if (!d || !d.s) return;
                const c = parseFloat(d.c), o = parseFloat(d.o);
                updateTick(d.s.toLowerCase(), c, o > 0 ? ((c - o) / o) * 100 : 0);
              }} catch (_) {{}}
            }};
            ws.onclose = () => setTimeout(connectWS, 3000);
          }} catch (_) {{}}
        }}
        connectWS();

        // 2) REST fallback + Forex + Yahoo US100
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
                  updateTick(a.yf, p, prev > 0 ? ((p - prev) / prev) * 100 : 0);
                }}
              }}
            }} catch (_) {{}}
          }}));
        }}
        pollRest();
        setInterval(pollRest, 8000);
      </script>
    </body>
    </html>
    """
    components.html(html, height=64, scrolling=False)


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
        .dot {{ display:none; }}
.atlas-orb-sm {{ position:relative; width:16px; height:16px; border-radius:50%; display:inline-block; flex-shrink:0; background:radial-gradient(circle at 32% 30%, #E0F2FE 0%, #38BDF8 38%, #0EA5E9 68%, #082F49 100%); box-shadow:0 0 10px rgba(56,189,248,0.65), inset 0 0 4px rgba(255,255,255,0.5); animation:atlasPulse 2.4s ease-in-out infinite; }}
.atlas-orb-sm::after {{ content:''; position:absolute; inset:-3px; border-radius:50%; border:1px solid rgba(56,189,248,0.45); animation:atlasSpin 4s linear infinite; border-top-color:transparent; }}
@keyframes atlasPulse {{ 0%,100% {{ transform:scale(0.95); opacity:0.9; }} 50% {{ transform:scale(1.08); opacity:1; }} }}
@keyframes atlasSpin {{ from {{ transform:rotate(0deg); }} to {{ transform:rotate(360deg); }} }}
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
          <span class="badge"><span class="atlas-orb-sm"></span> VIVO</span>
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
          const lbl = CFG.isFut ? "ATLAS Futuros Live" : (CFG.bsym === "paxgusdt" ? "ATLAS Oro Live" : "ATLAS Spot Live");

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
