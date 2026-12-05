import React, { useEffect, useState } from "react";

const SCI_BUTTONS = [
  { label: "sin", token: "sin(" },
  { label: "cos", token: "cos(" },
  { label: "tan", token: "tan(" },
  { label: "sqrt", token: "sqrt(" },
  { label: "log", token: "log(" },
  { label: "ln", token: "ln(" },
  { label: "pi", token: "pi" },
  { label: "e", token: "e" },
];

const KEYPAD_BUTTONS = [
  "7", "8", "9", "/",
  "4", "5", "6", "*",
  "1", "2", "3", "-",
  "0", ".", "(", ")",
  "+",
];

export default function App() {
  const [expression, setExpression] = useState("");
  const [result, setResult] = useState("");
  const [error, setError] = useState("");
  const [history, setHistory] = useState([]);

  async function loadHistory() {
    try {
      const res = await fetch("/api/history");
      if (res.ok) {
        const data = await res.json();
        setHistory(Array.isArray(data.items) ? data.items : []);
      }
    } catch {
      // ignore initial fetch failure
    }
  }

  useEffect(() => {
    loadHistory();
  }, []);

  function appendToken(token) {
    setError("");
    setExpression((prev) => prev + token);
  }

  async function handleEvaluate(e) {
    e.preventDefault();
    setError("");
    const res = await fetch("/api/eval", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expression }),
    });
    const data = await res.json();
    if (res.ok) {
      setResult(String(data.result));
      await loadHistory();
    } else {
      setResult("");
      setError(data.error || "invalid_expression");
    }
  }

  async function handleClearHistory() {
    await fetch("/reset", { method: "POST" });
    setExpression("");
    setResult("");
    setError("");
    setHistory([]);
  }

  return (
    <main className="calc-shell">
      <h1>Scientific Calculator</h1>

      <form className="calc-form" onSubmit={handleEvaluate}>
        <label htmlFor="expr-input">Expression</label>
        <input
          id="expr-input"
          type="text"
          value={expression}
          onChange={(e) => setExpression(e.target.value)}
          placeholder="e.g. 2 + 3 * 4 or sin(0)"
        />
        <div className="display-row">
          {error ? (
            <div className="status error" role="alert">{error}</div>
          ) : (
            <div className="status result">{result !== "" ? `= ${result}` : "Ready"}</div>
          )}
        </div>

        <div role="group" aria-label="Scientific Functions" className="sci-grid">
          {SCI_BUTTONS.map((btn) => (
            <button
              key={btn.label}
              type="button"
              className="btn sci"
              onClick={() => appendToken(btn.token)}
            >
              {btn.label}
            </button>
          ))}
        </div>

        <div role="group" aria-label="Keypad" className="keypad-grid">
          {KEYPAD_BUTTONS.map((key) => (
            <button
              key={key}
              type="button"
              className="btn key"
              onClick={() => appendToken(key)}
            >
              {key}
            </button>
          ))}
          <button type="submit" className="btn primary">
            Evaluate
          </button>
          <button
            type="button"
            className="btn secondary"
            onClick={handleClearHistory}
          >
            Clear History
          </button>
        </div>
      </form>

      <section className="history-panel">
        <h2>History</h2>
        {history.length === 0 ? (
          <p className="empty">No history</p>
        ) : (
          <ul>
            {history.map((item, idx) => (
              <li key={idx}>
                <span>{item.expression}</span>
                <strong>= {item.result}</strong>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
