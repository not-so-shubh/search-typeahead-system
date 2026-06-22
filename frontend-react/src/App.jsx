import { useEffect, useMemo, useRef, useState } from "react";
import { Search, X } from "lucide-react";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";
const DEMO_USER_ID = "react-demo-user";

function normalize(value) {
  return value.trim().toLowerCase().replace(/\s+/g, " ");
}

function highlightPrefix(text, prefix) {
  const cleanPrefix = normalize(prefix);
  if (!cleanPrefix || !text.toLowerCase().startsWith(cleanPrefix)) {
    return text;
  }
  return (
    <>
      <mark>{text.slice(0, cleanPrefix.length)}</mark>
      {text.slice(cleanPrefix.length)}
    </>
  );
}

async function fetchJson(path, options) {
  const response = await fetch(`${API_BASE}${path}`, options);
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }
  return response.json();
}

export default function App() {
  const [query, setQuery] = useState("");
  const [items, setItems] = useState([]);
  const [activeIndex, setActiveIndex] = useState(0);
  const [mode, setMode] = useState("trending");
  const [source, setSource] = useState("");
  const [latencyMs, setLatencyMs] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const requestId = useRef(0);

  const normalizedQuery = useMemo(() => normalize(query), [query]);

  useEffect(() => {
    const currentRequest = requestId.current + 1;
    requestId.current = currentRequest;
    const timer = window.setTimeout(async () => {
      setLoading(true);
      setError("");
      const start = performance.now();
      try {
        let data;
        if (normalizedQuery.length < 2) {
          data = await fetchJson(
            `/trending?prefix=${encodeURIComponent(normalizedQuery)}&limit=5`,
          );
          if (requestId.current !== currentRequest) return;
          setMode("trending");
          setSource("");
          setItems(data.suggestions || []);
        } else {
          data = await fetchJson(
            `/suggest?q=${encodeURIComponent(normalizedQuery)}&limit=5`,
          );
          if (requestId.current !== currentRequest) return;
          setMode("suggestions");
          setSource(data.source || "");
          setItems(data.suggestions || []);
        }
        setActiveIndex(0);
        setLatencyMs(Math.round(performance.now() - start));
      } catch (caught) {
        if (requestId.current !== currentRequest) return;
        setItems([]);
        setError(caught.message);
        setLatencyMs(null);
      } finally {
        if (requestId.current === currentRequest) {
          setLoading(false);
        }
      }
    }, 180);
    return () => window.clearTimeout(timer);
  }, [normalizedQuery]);

  async function selectSuggestion(item) {
    setQuery(item.text);
    setItems([]);
    try {
      await fetchJson("/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          user_id: DEMO_USER_ID,
          query: item.text,
          selected_suggestion: item.text,
        }),
      });
    } catch {
      // Selection logging should not block the user's search interaction.
    }
  }

  function handleKeyDown(event) {
    if (!items.length) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((index) => (index + 1) % items.length);
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((index) => (index - 1 + items.length) % items.length);
    }
    if (event.key === "Enter") {
      event.preventDefault();
      selectSuggestion(items[activeIndex]);
    }
  }

  return (
    <main className="app-shell">
      <section className="search-panel">
        <div className="title-row">
          <h1>Search Typeahead</h1>
          <div className="stats">
            {latencyMs !== null && <span>{latencyMs} ms</span>}
            {source && <span>{source}</span>}
          </div>
        </div>

        <div className="input-wrap">
          <Search size={20} aria-hidden="true" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Search products or ORCAS queries"
            aria-label="Search"
            autoComplete="off"
          />
          {query && (
            <button className="icon-button" type="button" onClick={() => setQuery("")}>
              <X size={18} aria-hidden="true" />
              <span className="sr-only">Clear search</span>
            </button>
          )}
        </div>

        <div className="result-panel">
          <div className="result-header">
            <span>{mode === "trending" ? "Trending" : "Suggestions"}</span>
            {loading && <span>Loading</span>}
          </div>

          {error && <div className="empty-state">Unable to load results</div>}
          {!error && !loading && items.length === 0 && (
            <div className="empty-state">No results found</div>
          )}

          {items.map((item, index) => {
            const metric = mode === "trending" ? item.trend_score : item.score;
            return (
              <button
                className={`suggestion-row ${index === activeIndex ? "active" : ""}`}
                key={`${item.text}-${index}`}
                type="button"
                onMouseEnter={() => setActiveIndex(index)}
                onClick={() => selectSuggestion(item)}
              >
                <span>{highlightPrefix(item.text, query)}</span>
                <span>{Number(metric).toFixed(2)}</span>
              </button>
            );
          })}
        </div>
      </section>
    </main>
  );
}
