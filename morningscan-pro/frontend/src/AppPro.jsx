import { useCallback, useEffect, useMemo, useState } from "react";
import UniverseModal from "./UniverseModalPro";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

const BASE_DEFAULTS = {
  top_n_per_strategy: 10,
  universe_min_market_cap_b: 3.0,
  universe_min_dollar_vol_m: 75.0,
  universe_min_iv_pct: 20.0,
  universe_min_price: 15.0,
  universe_size: 800,
  long_dte_min: 45,
  long_dte_max: 90,
  short_dte_min: 30,
  short_dte_max: 50,
  long_target_delta_min: 0.55,
  long_target_delta_max: 0.7,
  short_target_delta_min: 0.15,
  short_target_delta_max: 0.3,
  long_option_oi_min: 500,
  short_option_oi_min: 1000,
  support_distance_max: 4.0,
  resistance_distance_max: 4.0,
  sr_min_touches: 1,
  sr_lookback_days: 180,
  bullish_daily_rsi_min: 38.0,
  bullish_daily_rsi_max: 52.0,
  bullish_weekly_rsi_min: 45.0,
  bullish_weekly_rsi_max: 70.0,
  bearish_daily_rsi_min: 48.0,
  bearish_daily_rsi_max: 62.0,
  bearish_weekly_rsi_min: 30.0,
  bearish_weekly_rsi_max: 55.0,
  long_ivr_max: 35.0,
  short_ivr_min: 50.0,
  long_iv_hv_max: 1.1,
  short_iv_hv_min: 1.2,
  adaptive_fill: true,
};

const COLORS = {
  ink: "#181512",
  paper: "#f5f1e8",
  panel: "#fcfbf7",
  border: "#ddd4c2",
  muted: "#6f6557",
  faint: "#9b907f",
  accent: "#1f5f53",
  accentSoft: "#dff1ea",
  bullish: "#1c7a5d",
  bearish: "#9a3f2f",
  put: "#6c55c5",
  call: "#145f82",
  gold: "#8d6219",
  warning: "#a15b18",
};

const STRATEGIES = [
  { key: "long_calls", label: "Long Calls", tag: "BUY CALL", color: COLORS.bullish, level: "support" },
  { key: "short_calls", label: "Short Calls", tag: "SELL CALL", color: COLORS.bearish, level: "resistance" },
  { key: "long_puts", label: "Long Puts", tag: "BUY PUT", color: COLORS.put, level: "resistance" },
  { key: "short_puts", label: "Short Puts", tag: "SELL PUT", color: COLORS.gold, level: "support" },
];

const GROUPS = [
  { label: "Universe", fields: [
    ["top_n_per_strategy", "Top N / strategy", 5, 25, 1, ""],
    ["universe_min_market_cap_b", "Min market cap", 1, 20, 0.5, "$B"],
    ["universe_min_dollar_vol_m", "30D avg dollar volume", 25, 300, 5, "$M"],
    ["universe_min_iv_pct", "Min stock IV", 10, 60, 1, "%"],
    ["universe_min_price", "Min stock price", 5, 50, 1, "$"],
    ["universe_size", "Universe size", 200, 1200, 50, "tickers"],
  ]},
  { label: "Structure", fields: [
    ["support_distance_max", "Support distance max", 2, 10, 0.5, "%"],
    ["resistance_distance_max", "Resistance distance max", 2, 10, 0.5, "%"],
    ["sr_min_touches", "S/R min touches", 1, 4, 1, ""],
    ["sr_lookback_days", "S/R lookback", 60, 365, 5, "days"],
    ["adaptive_fill", "Adaptive fill", 0, 1, 1, "bool"],
  ]},
  { label: "Long Premium", fields: [
    ["long_dte_min", "Long DTE min", 21, 90, 1, "days"],
    ["long_dte_max", "Long DTE max", 30, 150, 1, "days"],
    ["long_target_delta_min", "Long delta min", 0.4, 0.8, 0.01, ""],
    ["long_target_delta_max", "Long delta max", 0.45, 0.85, 0.01, ""],
    ["long_option_oi_min", "Long option OI min", 100, 5000, 50, ""],
    ["long_ivr_max", "Long IVR max", 15, 60, 1, ""],
    ["long_iv_hv_max", "Long IV/HV max", 0.8, 1.6, 0.05, ""],
  ]},
  { label: "Short Premium", fields: [
    ["short_dte_min", "Short DTE min", 21, 60, 1, "days"],
    ["short_dte_max", "Short DTE max", 25, 90, 1, "days"],
    ["short_target_delta_min", "Short delta min", 0.05, 0.35, 0.01, ""],
    ["short_target_delta_max", "Short delta max", 0.1, 0.45, 0.01, ""],
    ["short_option_oi_min", "Short option OI min", 250, 10000, 50, ""],
    ["short_ivr_min", "Short IVR min", 20, 80, 1, ""],
    ["short_iv_hv_min", "Short IV/HV min", 0.8, 2.0, 0.05, ""],
  ]},
  { label: "Bullish Regime", fields: [
    ["bullish_daily_rsi_min", "Daily RSI min", 20, 60, 1, ""],
    ["bullish_daily_rsi_max", "Daily RSI max", 25, 80, 1, ""],
    ["bullish_weekly_rsi_min", "Weekly RSI min", 20, 70, 1, ""],
    ["bullish_weekly_rsi_max", "Weekly RSI max", 30, 85, 1, ""],
  ]},
  { label: "Bearish Regime", fields: [
    ["bearish_daily_rsi_min", "Daily RSI min", 20, 70, 1, ""],
    ["bearish_daily_rsi_max", "Daily RSI max", 30, 85, 1, ""],
    ["bearish_weekly_rsi_min", "Weekly RSI min", 15, 60, 1, ""],
    ["bearish_weekly_rsi_max", "Weekly RSI max", 25, 75, 1, ""],
  ]},
];

function fmt(value, digits = 1) {
  return value == null || Number.isNaN(Number(value)) ? "-" : Number(value).toFixed(digits);
}

function money(value, compact = false) {
  if (value == null || Number.isNaN(Number(value))) return "-";
  return new Intl.NumberFormat("en-US", {
    notation: compact ? "compact" : "standard",
    maximumFractionDigits: compact ? 1 : 2,
  }).format(Number(value));
}

function timeLabel(value) {
  if (!value) return "-";
  return new Date(value).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" });
}

function changedCount(a, b) {
  return Object.keys(a).filter((key) => a[key] !== b[key]).length;
}

async function fetchJson(path, options = {}) {
  const res = await fetch(`${API_URL}${path}`, { cache: "no-store", ...options });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(body?.detail || body?.message || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return body;
}

function ProgressBar({ title, progress, color }) {
  const percent = Math.max(0, Math.min(100, progress?.percent || 0));
  return (
    <div className="progress">
      <div className="progress-head">
        <strong>{title}</strong>
        <span>{percent}%</span>
      </div>
      <div className="progress-track"><div className="progress-fill" style={{ width: `${percent}%`, background: color }} /></div>
      <div className="progress-copy">{progress?.message || "Queued"}</div>
    </div>
  );
}

function Field({ spec, value, savedValue, onChange }) {
  const [key, label, min, max, step, unit] = spec;
  const modified = value !== savedValue;
  if (key === "adaptive_fill") {
    return (
      <button className={`toggle ${value ? "on" : ""}`} onClick={() => onChange(key, !value)} type="button">
        <span>{label}</span>
        <span>{value ? "On" : "Off"}</span>
      </button>
    );
  }
  return (
    <label className={`field ${modified ? "modified" : ""}`}>
      <div className="field-head"><span>{label}</span><em>{unit}</em></div>
      <div className="field-body">
        <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(key, Number(e.target.value))} />
        <input type="number" min={min} max={max} step={step} value={value} onChange={(e) => onChange(key, Number(e.target.value))} />
      </div>
    </label>
  );
}

function StrategyPanel({ strategy, rows, diagnostics }) {
  return (
    <section className="panel strategy-panel" style={{ borderTop: `3px solid ${strategy.color}` }}>
      <div className="strategy-head">
        <div><span className="tag" style={{ color: strategy.color, borderColor: strategy.color }}>{strategy.tag}</span><h3>{strategy.label}</h3></div>
        <div className="strategy-meta">
          <span>{rows.length} ranked</span>
          <span>{diagnostics?.contract_available || 0} contracts found</span>
          <span>Top score {fmt(diagnostics?.top_score, 0)}</span>
        </div>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>#</th><th>Ticker</th><th>Price</th><th>RSI D/W</th><th>IVR</th><th>IV/HV</th><th>Level</th><th>Contract</th><th>Flags</th><th>Score</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr><td className="empty-row" colSpan="10">No ranked candidates yet.</td></tr>
            ) : rows.map((row) => {
              const level = row[strategy.level];
              const contract = row.contract || {};
              return (
                <tr key={`${strategy.key}-${row.ticker}`}>
                  <td>{row.rank}</td>
                  <td><strong>{row.ticker}</strong><small>{row.name || row.ticker}</small></td>
                  <td>${fmt(row.price, 2)}<small>{fmt(row.change_pct, 2)}%</small></td>
                  <td>{fmt(row.daily_rsi, 1)} / {fmt(row.weekly_rsi, 1)}</td>
                  <td>{fmt(row.iv_rank, 0)}<small>ATM {fmt(row.atm_iv, 1)}%</small></td>
                  <td>{fmt(row.iv_hv_ratio, 2)}<small>RS20 {fmt(row.relative_strength_20d, 1)}%</small></td>
                  <td>{level ? `${fmt(level.distance_pct, 1)}%` : "-"}<small>{level ? `${strategy.level} ${fmt(level.price, 2)} / ${level.touches}x` : "no level"}</small></td>
                  <td>{contract.ticker ? `${contract.dte}d / ${fmt(contract.delta, 2)}` : "-"}<small>{contract.ticker ? `OI ${money(contract.open_interest)} / Vol ${money(contract.volume)}` : "no contract"}</small></td>
                  <td>
                    <div className="flags">
                      {row.unusual_activity && <span>UOA</span>}
                      {row.call_oi_skewed_at_res && <span>OI skew</span>}
                    </div>
                  </td>
                  <td className="score">{fmt(row.score, 1)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export default function AppPro() {
  const [savedParams, setSavedParams] = useState(BASE_DEFAULTS);
  const [params, setParams] = useState(BASE_DEFAULTS);
  const [status, setStatus] = useState(null);
  const [data, setData] = useState(null);
  const [apiKey, setApiKey] = useState("");
  const [showKeyInput, setShowKeyInput] = useState(false);
  const [showUniverse, setShowUniverse] = useState(false);
  const [error, setError] = useState("");
  const [paramsOpen, setParamsOpen] = useState(true);

  const modified = useMemo(() => changedCount(params, savedParams), [params, savedParams]);
  const customDefaults = useMemo(() => changedCount(savedParams, BASE_DEFAULTS), [savedParams]);

  const handleAuthError = useCallback((err) => {
    if (err?.status === 401) {
      setShowKeyInput(true);
      setError("Enter a valid SCAN_API_KEY to run admin actions.");
      return true;
    }
    return false;
  }, []);

  const loadDefaults = useCallback(async () => {
    const json = await fetchJson("/defaults");
    setSavedParams(json.defaults);
    setParams((current) => (changedCount(current, BASE_DEFAULTS) === 0 ? json.defaults : current));
  }, []);

  const loadStatus = useCallback(async () => {
    const json = await fetchJson("/status");
    setStatus(json);
    return json;
  }, []);

  const loadResults = useCallback(async () => {
    const json = await fetchJson("/results");
    if (json.status === "ok") setData(json);
    return json;
  }, []);

  useEffect(() => {
    Promise.all([loadDefaults(), loadStatus(), loadResults()]).catch((err) => setError(err.message));
  }, [loadDefaults, loadResults, loadStatus]);

  useEffect(() => {
    if (!status?.is_scanning && !status?.is_refreshing) return undefined;
    const id = setInterval(async () => {
      try {
        const latest = await loadStatus();
        if (latest?.is_scanning || latest?.has_data) await loadResults();
      } catch (err) {
        setError(err.message);
      }
    }, 4000);
    return () => clearInterval(id);
  }, [status?.is_scanning, status?.is_refreshing, loadResults, loadStatus]);

  const updateParam = (key, value) => setParams((current) => ({ ...current, [key]: value }));

  const withKey = apiKey ? { "X-Api-Key": apiKey } : {};

  const runScan = async () => {
    setError("");
    try {
      await fetchJson("/scan", { method: "POST", headers: { "Content-Type": "application/json", ...withKey }, body: JSON.stringify(params) });
      await loadStatus();
    } catch (err) {
      if (!handleAuthError(err)) setError(err.message);
    }
  };

  const cancelScan = async () => {
    setError("");
    try {
      await fetchJson("/cancel-scan", { method: "POST", headers: withKey });
      await loadStatus();
      await loadResults();
    } catch (err) {
      if (!handleAuthError(err)) setError(err.message);
    }
  };

  const refreshUniverse = async () => {
    setError("");
    try {
      await fetchJson("/refresh-universe", { method: "POST", headers: { "Content-Type": "application/json", ...withKey }, body: JSON.stringify(params) });
      await loadStatus();
    } catch (err) {
      if (!handleAuthError(err)) setError(err.message);
    }
  };

  const saveDefaults = async () => {
    setError("");
    try {
      const json = await fetchJson("/defaults", { method: "POST", headers: { "Content-Type": "application/json", ...withKey }, body: JSON.stringify(params) });
      setSavedParams(json.defaults);
    } catch (err) {
      if (!handleAuthError(err)) setError(err.message);
    }
  };

  const totalRanked = STRATEGIES.reduce((sum, strategy) => sum + (data?.[strategy.key]?.length || 0), 0);

  return (
    <div className="app-shell">
      <style>{`
        *{box-sizing:border-box} body{margin:0;font-family:ui-sans-serif,system-ui,sans-serif;background:${COLORS.paper};color:${COLORS.ink}}
        .app-shell{min-height:100vh;background:radial-gradient(circle at top right,#efe5d0,transparent 25%),linear-gradient(180deg,#f8f4ec 0%,#f1eadf 100%)}
        .frame{max-width:1260px;margin:0 auto;padding:24px 20px 40px}.topbar,.hero,.panel{background:${COLORS.panel};border:1px solid ${COLORS.border};border-radius:20px;box-shadow:0 10px 30px rgba(43,32,17,.05)}
        .topbar{display:flex;justify-content:space-between;align-items:center;padding:16px 20px;gap:16px;flex-wrap:wrap}.brand strong{display:block;font:700 28px Georgia,serif}.brand span{color:${COLORS.muted};font-size:12px;letter-spacing:.12em;text-transform:uppercase}
        .actions,.panel-actions,.summary-grid,.diagnostic-grid,.strategy-meta,.progress-head,.field-head,.field-body{display:flex;align-items:center}.actions,.panel-actions,.strategy-meta{gap:10px;flex-wrap:wrap}
        button{font:600 12px/1 ui-monospace,monospace;border-radius:12px;padding:12px 16px;border:1px solid ${COLORS.border};background:white;cursor:pointer} button.primary{background:${COLORS.ink};color:#fff;border-color:${COLORS.ink}} button.alert{background:#fff4f0;color:${COLORS.bearish};border-color:#efc9bf}
        .hero{margin-top:18px;padding:24px}.hero-grid{display:grid;grid-template-columns:1.3fr .9fr;gap:16px}.hero h1{margin:0 0 8px;font:700 38px/1.02 Georgia,serif}.hero p,.muted{color:${COLORS.muted}}
        .summary-grid,.diagnostic-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-top:16px}.summary-grid,.diagnostic-grid{align-items:stretch}
        .stat,.diag{padding:16px;border:1px solid ${COLORS.border};border-radius:16px;background:#fff}.stat strong,.diag strong{display:block;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:${COLORS.faint}}
        .stat span,.diag span{display:block;margin-top:10px;font:700 28px/1 ui-monospace,monospace}.stat small,.diag small,.strategy-meta,.table-wrap small,.progress-copy,.field-head em{color:${COLORS.muted}}
        .panel{margin-top:18px;padding:18px}.panel-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap}.panel-head h2{margin:0;font:700 24px Georgia,serif}
        .progress{min-width:290px;flex:1;background:#fff;border:1px solid ${COLORS.border};border-radius:14px;padding:12px}.progress-track{height:10px;background:#ece2d2;border-radius:999px;overflow:hidden;margin:8px 0}.progress-fill{height:100%;border-radius:999px;transition:width .35s ease}
        .progress-head{justify-content:space-between;font:600 12px ui-monospace,monospace}.progress-copy{font-size:11px;line-height:1.35}
        .settings-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px;margin-top:16px}.group{border:1px solid ${COLORS.border};border-radius:18px;padding:14px;background:#fff}.group h3{margin:0 0 12px;font:700 16px Georgia,serif}
        .field,.toggle{display:block;width:100%;margin:0 0 10px;border:1px solid ${COLORS.border};border-radius:14px;background:#fbf8f2;padding:12px}.field.modified{border-color:#d7ab6b}.field-head{justify-content:space-between;margin-bottom:8px;font-size:11px;text-transform:uppercase;letter-spacing:.08em}
        .field-body{gap:10px}.field input[type=range]{flex:1;accent-color:${COLORS.accent}}.field input[type=number]{width:92px;padding:8px;border:1px solid ${COLORS.border};border-radius:10px;font:600 13px ui-monospace,monospace;background:white}
        .toggle{display:flex;justify-content:space-between;align-items:center}.toggle.on{background:${COLORS.accentSoft};border-color:#9ccbbb}
        .banner{margin-top:14px;padding:14px 16px;border-radius:16px;border:1px solid #e0bb84;background:#fff5e8}.banner-row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:10px}.banner input{flex:1;min-width:220px;padding:10px 12px;border:1px solid ${COLORS.border};border-radius:12px}
        .strategy-panel{padding:0;overflow:hidden}.strategy-head{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;padding:16px 18px;border-bottom:1px solid ${COLORS.border};flex-wrap:wrap}.strategy-head h3{display:inline-block;margin:0 0 0 10px;font:700 22px Georgia,serif}
        .tag{display:inline-block;padding:6px 10px;border:1px solid;border-radius:999px;font:700 11px ui-monospace,monospace;letter-spacing:.08em;background:#fff}.table-wrap{overflow:auto} table{width:100%;border-collapse:collapse;min-width:1040px}
        th,td{padding:12px 10px;text-align:left;border-bottom:1px solid #efe6d8;vertical-align:top} th{font:600 11px ui-monospace,monospace;letter-spacing:.08em;text-transform:uppercase;color:${COLORS.faint};background:#fbf8f2}
        td strong,td small{display:block} .score{font:700 16px ui-monospace,monospace} .flags{display:flex;flex-wrap:wrap;gap:6px}.flags span{padding:3px 6px;border-radius:999px;background:#f1ebff;color:#5d45b6;font:700 10px ui-monospace,monospace}
        .empty-row{text-align:center;color:${COLORS.muted};padding:18px}.footer-note{margin-top:18px;color:${COLORS.muted};font-size:12px}
        @media (max-width:980px){.hero-grid,.summary-grid,.diagnostic-grid{grid-template-columns:1fr 1fr}} @media (max-width:720px){.hero-grid,.summary-grid,.diagnostic-grid{grid-template-columns:1fr}.topbar{align-items:flex-start}}
      `}</style>
      <div className="frame">
        <div className="topbar">
          <div className="brand"><strong>MorningScan Pro</strong><span>adaptive options radar for US equities</span></div>
          <div className="actions">
            <button className="alert" onClick={cancelScan} disabled={!status?.is_scanning}>Cancel Scan</button>
            <button className="primary" onClick={runScan} disabled={status?.is_scanning}>Run Scan</button>
          </div>
        </div>

        <div className="hero">
          <div className="hero-grid">
            <div>
              <h1>Rank the best short-term options setups instead of filtering everything away.</h1>
              <p className="muted">This new app uses stable universe building, persisted defaults, live progress, and ranked option selection around DTE, delta, liquidity, volatility regime, and timing.</p>
            </div>
            <div className="panel" style={{ marginTop: 0, padding: 14 }}>
              <div className="panel-actions">
                <button onClick={refreshUniverse} disabled={status?.is_refreshing}>Refresh Universe</button>
                <button onClick={() => setShowUniverse(true)}>View Universe</button>
                <button onClick={() => setParams(savedParams)} disabled={modified === 0}>Revert</button>
                <button onClick={() => setParams(BASE_DEFAULTS)}>Factory Reset</button>
                <button className="primary" onClick={saveDefaults}>Save as Default</button>
              </div>
              {status?.is_refreshing && <ProgressBar title="Universe refresh" progress={status.refresh_progress} color={COLORS.call} />}
            </div>
          </div>

          {showKeyInput && (
            <div className="banner">
              <strong>Admin key required</strong>
              <div className="muted">Enter your SCAN_API_KEY once. The app will not auto-run anything after you save it.</div>
              <div className="banner-row">
                <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="SCAN_API_KEY" />
                <button className="primary" onClick={() => { setShowKeyInput(false); setError(""); }}>Use Key</button>
              </div>
            </div>
          )}

          {error && <div className="banner" style={{ borderColor: "#dfb4a8", background: "#fff1ed" }}>{error}</div>}

          <div className="summary-grid">
            <div className="stat"><strong>Universe</strong><span>{status?.universe_size || data?.universe_size || "-"}</span><small>{status?.universe_cache?.count || 0} cached tickers</small></div>
            <div className="stat"><strong>Total Ranked</strong><span>{totalRanked}</span><small>Across all 4 strategies</small></div>
            <div className="stat"><strong>Last Scan</strong><span>{timeLabel(data?.scan_time || status?.last_scan_time)}</span><small>{data?.scanned || 0} processed snapshots</small></div>
            <div className="stat"><strong>Defaults</strong><span>{customDefaults ? "Custom" : "Factory"}</span><small>{modified} unsaved changes</small></div>
          </div>

          {status?.is_scanning && <ProgressBar title="Scan progress" progress={status.scan_progress} color={COLORS.accent} />}

          <div className="panel" style={{ marginTop: 18 }}>
            <div className="panel-head">
              <div><h2>Strategy Parameters</h2><div className="muted">Backend-persisted defaults drive scheduled scans. Manual runs use whatever is currently in this form.</div></div>
              <button onClick={() => setParamsOpen((open) => !open)}>{paramsOpen ? "Collapse" : "Expand"}</button>
            </div>
            {paramsOpen && <div className="settings-grid">{GROUPS.map((group) => <div className="group" key={group.label}><h3>{group.label}</h3>{group.fields.map((spec) => <Field key={spec[0]} spec={spec} value={params[spec[0]]} savedValue={savedParams[spec[0]]} onChange={updateParam} />)}</div>)}</div>}
          </div>

          {data?.rsi_diagnostics && (
            <div className="diagnostic-grid">
              <div className="diag"><strong>Weekly RSI</strong><span>{fmt(data.rsi_diagnostics.weekly_rsi_min, 1)} - {fmt(data.rsi_diagnostics.weekly_rsi_max, 1)}</span><small>Median {fmt(data.rsi_diagnostics.weekly_rsi_median, 1)} across {data.rsi_diagnostics.weekly_rsi_available || 0} names</small></div>
              <div className="diag"><strong>Daily RSI</strong><span>{fmt(data.rsi_diagnostics.daily_rsi_min, 1)} - {fmt(data.rsi_diagnostics.daily_rsi_max, 1)}</span><small>Median {fmt(data.rsi_diagnostics.daily_rsi_median, 1)}</small></div>
              <div className="diag"><strong>Levels Found</strong><span>{data.diagnostics?.support_found || 0} / {data.diagnostics?.resistance_found || 0}</span><small>Support / resistance candidates</small></div>
              <div className="diag"><strong>Contracts Found</strong><span>{data.diagnostics?.long_call_contracts || 0} / {data.diagnostics?.short_put_contracts || 0}</span><small>Long call / short put coverage</small></div>
            </div>
          )}
        </div>

        {STRATEGIES.map((strategy) => (
          <StrategyPanel
            key={strategy.key}
            strategy={strategy}
            rows={data?.[strategy.key] || []}
            diagnostics={data?.strategy_diagnostics?.[strategy.key]}
          />
        ))}

        <div className="footer-note">
          Last scan used DTE bands from the backend payload itself. Results are ranked, not hard-filtered into extinction, and the current objective is to surface roughly {params.top_n_per_strategy} names per strategy whenever the market offers them.
        </div>
      </div>

      <UniverseModal isOpen={showUniverse} onClose={() => setShowUniverse(false)} apiUrl={API_URL} apiKey={apiKey} />
    </div>
  );
}
