import { useEffect, useMemo, useState } from "react";

export default function UniverseModalPro({ isOpen, onClose, apiUrl, apiKey }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");

  useEffect(() => {
    if (!isOpen) return undefined;
    const onKey = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen, onClose]);

  useEffect(() => {
    if (!isOpen) return;
    setLoading(true);
    setError("");
    setSearch("");
    const headers = apiKey ? { "X-Api-Key": apiKey } : {};
    fetch(`${apiUrl}/universe`, { headers, cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error(`Server returned ${res.status}`);
        return res.json();
      })
      .then((json) => {
        setData(json);
        setLoading(false);
      })
      .catch((err) => {
        setError(err.message);
        setLoading(false);
      });
  }, [apiKey, apiUrl, isOpen]);

  const filtered = useMemo(() => {
    if (!data?.tickers) return [];
    if (!search.trim()) return data.tickers;
    const q = search.trim().toUpperCase();
    return data.tickers.filter((ticker) => ticker.includes(q));
  }, [data, search]);

  if (!isOpen) return null;

  return (
    <>
      <style>{`
        .upro-backdrop{position:fixed;inset:0;background:rgba(19,15,11,.62);backdrop-filter:blur(6px);display:flex;align-items:center;justify-content:center;z-index:1000}
        .upro-card{width:min(920px,94vw);max-height:86vh;background:#fcfbf7;border:1px solid #ddd4c2;border-radius:24px;box-shadow:0 30px 80px rgba(0,0,0,.28);display:flex;flex-direction:column;overflow:hidden}
        .upro-head,.upro-info,.upro-foot{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:18px 22px}
        .upro-head{border-bottom:1px solid #e7ddcb}.upro-head h2{margin:0;font:700 28px Georgia,serif;color:#181512}
        .upro-info,.upro-foot{border-top:1px solid #f0e8da;background:#fbf8f2}.upro-badges{display:flex;gap:8px;flex-wrap:wrap}
        .upro-badge{padding:6px 10px;border-radius:999px;font:700 11px ui-monospace,monospace;letter-spacing:.08em;border:1px solid #ddd4c2;background:white;color:#6f6557}
        .upro-body{padding:18px 22px;overflow:auto}.upro-search{width:100%;padding:12px 14px;border-radius:14px;border:1px solid #ddd4c2;background:white;margin-bottom:16px}
        .upro-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(88px,1fr));gap:8px}.upro-chip{padding:10px 6px;border-radius:12px;border:1px solid #e9dfcf;background:white;text-align:center;font:700 13px ui-monospace,monospace;color:#2c251f}
        .upro-empty,.upro-state{padding:42px 18px;text-align:center;color:#6f6557}.upro-close{padding:10px 14px;border-radius:12px;border:1px solid #ddd4c2;background:white;cursor:pointer}
      `}</style>
      <div className="upro-backdrop" onClick={(event) => event.target === event.currentTarget && onClose()}>
        <div className="upro-card" role="dialog" aria-label="Universe">
          <div className="upro-head">
            <h2>Current Universe</h2>
            <button className="upro-close" onClick={onClose}>Close</button>
          </div>

          {loading ? (
            <div className="upro-state">Loading universe...</div>
          ) : error ? (
            <div className="upro-state">Failed to load universe: {error}</div>
          ) : (
            <>
              <div className="upro-info">
                <div className="upro-badges">
                  <span className="upro-badge">{data?.count || 0} tickers</span>
                  <span className="upro-badge">{data?.source === "dynamic_cache" ? "Dynamic cache" : "Static fallback"}</span>
                  {data?.cache_meta?.built_at && <span className="upro-badge">Built {new Date(data.cache_meta.built_at).toLocaleString()}</span>}
                </div>
              </div>
              <div className="upro-body">
                <input className="upro-search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search tickers..." />
                {filtered.length ? (
                  <div className="upro-grid">
                    {filtered.map((ticker) => <div className="upro-chip" key={ticker}>{ticker}</div>)}
                  </div>
                ) : (
                  <div className="upro-empty">No tickers match your search.</div>
                )}
              </div>
              <div className="upro-foot">
                <span>{search.trim() ? `Showing ${filtered.length} of ${data?.count || 0}` : `${data?.count || 0} symbols available`}</span>
                <span>Press Escape to close</span>
              </div>
            </>
          )}
        </div>
      </div>
    </>
  );
}
