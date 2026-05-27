const METRICS = [
  ["Inventory updates", "Measured"],
  ["Restock recovery", "Measured"],
  ["Forecast MAPE", "Measured"],
  ["API latency", "Measured"],
  ["Event throughput", "Measured"],
  ["Cache hit ratio", "Measured"]
];

export function ResumeMetrics() {
  return (
    <section className="resume-metrics">
      <h2>System metrics</h2>
      <div className="metric-grid">
        {METRICS.map(([label, value]) => (
          <article className="metric-tile" key={label}>
            <span>{label}</span>
            <strong>{value}</strong>
          </article>
        ))}
      </div>
    </section>
  );
}
