export default function HomePage() {
  return (
    <section className="page">
      <div>
        <span className="badge">MVP Demo</span>
        <h1>ERP Financial Risk Sentinel</h1>
        <p>
          A clean workspace to demo ingest, scoring, analyst review, CFO decision,
          and export workflows with DuckDB as the source of truth.
        </p>
      </div>
      <div className="card-grid">
        <div className="card">
          <h3>Ingest Transactions</h3>
          <p>Manual entry and raw payload capture for demo flow.</p>
        </div>
        <div className="card">
          <h3>Risk Sentinel</h3>
          <p>View AML levels, anomaly scores, and review queues.</p>
        </div>
        <div className="card">
          <h3>Reconciliation</h3>
          <p>Auto-match and monitor ledger integrity.</p>
        </div>
      </div>
    </section>
  );
}
