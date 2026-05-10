import RiskHeatmap from "../../../components/charts/RiskHeatmap";
import XAIRiskPanel from "../../../components/xai_visualizer/XAIRiskPanel";


export default function RiskSentinelPage() {
  return (
    <section className="page">
      <div>
        <span className="badge">Risk Sentinel</span>
        <h1>AML Risk Overview</h1>
        <p>Monitor escalations, anomaly signals, and oracle-driven alerts.</p>
      </div>
      <div className="card-grid">
        <div className="card">
          <h3>Risk Heatmap</h3>
          <RiskHeatmap />
        </div>
        <div className="card">
          <h3>Analyst Notes</h3>
          <XAIRiskPanel />
        </div>
      </div>
    </section>
  );
}
