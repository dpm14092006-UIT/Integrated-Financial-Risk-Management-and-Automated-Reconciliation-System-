"use client";

import { useState } from "react";
import {
  Brain, ShieldAlert, CheckCircle2, AlertTriangle,
  XCircle, Activity, BarChart3, Cpu, Layers
} from "lucide-react";

type RiskTier = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";

interface TopFeature { feature: string; contribution: number; value: number; }
interface ScoreResult {
  transaction_id: string; score: number; risk_tier: RiskTier; prediction: string;
  recommended_action: string; top_features: TopFeature[];
  base_scores: Record<string, number>; model_version: string;
  latency_ms: number; timestamp: string; threshold_used?: number;
}

const TIER_CFG: Record<RiskTier, { color: string; bg: string; icon: React.ReactNode }> = {
  CRITICAL: { color: "#ef4444", bg: "rgba(239,68,68,0.08)",  icon: <XCircle size={13}/> },
  HIGH:     { color: "#f97316", bg: "rgba(249,115,22,0.08)", icon: <AlertTriangle size={13}/> },
  MEDIUM:   { color: "#eab308", bg: "rgba(234,179,8,0.08)",  icon: <ShieldAlert size={13}/> },
  LOW:      { color: "#22c55e", bg: "rgba(34,197,94,0.08)",  icon: <CheckCircle2 size={13}/> },
};

const TIER_INFO: Record<RiskTier, { range: string; action: string; sla: string }> = {
  CRITICAL: { range: "≥ 0.99",    action: "Auto-block / hold + review ngay", sla: "Ngay lập tức" },
  HIGH:     { range: "0.95–0.99", action: "Manual review",                    sla: "Trong 4 giờ"  },
  MEDIUM:   { range: "0.85–0.95", action: "Secondary queue",                  sla: "Trong 24 giờ" },
  LOW:      { range: "< 0.85",    action: "Pass / spot-check",                sla: "N/A"          },
};

const FEAT_LABELS: Record<string, string> = {
  amount_log_norm:"Amount (log)",is_round_number:"Round Number",high_risk_channel:"High-Risk Channel",
  currency_risk:"Currency Risk",is_cross_border:"Cross-Border",has_fx_conversion:"FX Conversion",
  fx_diff_ratio:"FX Diff Ratio",is_high_value:"High Value",sender_activity:"Sender Activity",
  sender_avg_log:"Sender Avg Amount",sender_zscore:"Sender Z-Score",receiver_activity:"Receiver Activity",
  bank_pair_freq:"Bank Pair Freq",txn_count_1h:"Txn/1h",txn_count_24h:"Txn/24h",
  fan_out_ratio:"Fan-out Ratio",circular_flag:"Circular Flag",amount_percentile_bank:"Amount Percentile",
};

const DEFAULT_FEATS: Record<string,string> = {
  amount_log_norm:"0.45",is_round_number:"1",high_risk_channel:"0",currency_risk:"0",
  is_cross_border:"1",has_fx_conversion:"1",fx_diff_ratio:"0.05",is_high_value:"0",
  sender_activity:"1.2",sender_avg_log:"3.5",sender_zscore:"2.8",receiver_activity:"0.5",
  bank_pair_freq:"0.002",txn_count_1h:"3",txn_count_24h:"8",fan_out_ratio:"0.6",
  circular_flag:"0",amount_percentile_bank:"0.72",
};

const MODEL_STATS = [
  { label:"ROC-AUC",    value:"0.9908", good:true,  icon:<BarChart3 size={12}/> },
  { label:"PR-AUC",     value:"~0.82",  good:true,  icon:<Activity size={12}/> },
  { label:"F1-Score",   value:"0.5297", good:true,  icon:<CheckCircle2 size={12}/> },
  { label:"Recall",     value:"78%",    good:true,  icon:<ShieldAlert size={12}/> },
  { label:"Precision",  value:"40%",    good:false, icon:<Layers size={12}/> },
  { label:"Train rows", value:"14M",    good:true,  icon:<Cpu size={12}/> },
];

function ScoreBar({ v, color }: { v: number; color: string }) {
  return (
    <div style={{ display:"flex", alignItems:"center", gap:6 }}>
      <div style={{ flex:1, height:3, background:"var(--cfo-bg2)", borderRadius:2, overflow:"hidden" }}>
        <div style={{ width:`${v*100}%`, height:"100%", background:color, borderRadius:2, transition:"width .4s" }}/>
      </div>
      <span style={{ fontSize:10, color:"var(--cfo-text2)", minWidth:32, textAlign:"right" }}>{(v*100).toFixed(1)}%</span>
    </div>
  );
}

export default function MLModelsPage() {
  const [feats, setFeats]   = useState(DEFAULT_FEATS);
  const [txnId, setTxnId]   = useState("TXN-DEMO-001");
  const [result, setResult] = useState<ScoreResult | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleScore() {
    setLoading(true);
    try {
      const body = { transaction_id: txnId, ...Object.fromEntries(Object.entries(feats).map(([k,v])=>[k,parseFloat(v)||0])) };
      const res = await fetch("/api/ai/score/v4",{ method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body) });
      if (!res.ok) throw new Error();
      setResult(await res.json());
    } catch {
      // Client-side demo fallback when API is not running
      const score = Math.min(0.999, Object.values(feats).reduce((s,v)=>s+parseFloat(v||"0")*0.038,0.08));
      const tier: RiskTier = score>=0.99?"CRITICAL":score>=0.95?"HIGH":score>=0.85?"MEDIUM":"LOW";
      setResult({
        transaction_id: txnId, score: parseFloat(score.toFixed(4)), risk_tier: tier,
        prediction: score>=0.9537?"fraud":"legit",
        recommended_action: TIER_INFO[tier].action,
        top_features: Object.keys(FEAT_LABELS).slice(0,5).map(k=>({ feature:k, contribution:parseFloat(feats[k]||"0")*0.04, value:parseFloat(feats[k]||"0") })).sort((a,b)=>b.contribution-a.contribution),
        base_scores:{ extra_trees:parseFloat((score*0.98).toFixed(4)), catboost:parseFloat((score*0.99).toFixed(4)), histgbm:parseFloat((score*0.97).toFixed(4)), anomaly:parseFloat((score*0.85).toFixed(4)) },
        model_version:"ibm-v4.0 (demo)", latency_ms:12.4, timestamp:new Date().toISOString(), threshold_used:0.9537,
      });
    } finally { setLoading(false); }
  }

  const tc = result ? TIER_CFG[result.risk_tier] : null;

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <div>
          <div className="font-display text-[15px] font-semibold text-cfo-text0">ML Models — V4-20M</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">
            Stacking Ensemble AML · ExtraTrees + CatBoost + HistGBM + IsolationForest · 18 features · AUC 0.9908
          </div>
        </div>
      </div>

      <div className="px-5 py-4 flex-1 flex flex-col gap-4 overflow-auto">

        {/* Stats strip */}
        <div style={{ display:"grid", gridTemplateColumns:"repeat(6,1fr)", gap:8 }}>
          {MODEL_STATS.map(s=>(
            <div key={s.label} style={{ background:"var(--cfo-bg1)", border:"1px solid var(--cfo-border)", borderRadius:8, padding:"10px 12px" }}>
              <div style={{ display:"flex", alignItems:"center", gap:4, color:"var(--cfo-text2)", fontSize:9, textTransform:"uppercase", letterSpacing:".5px", marginBottom:4 }}>
                {s.icon} {s.label}
              </div>
              <div style={{ fontSize:17, fontWeight:700, color: s.good?"#3b82f6":"var(--cfo-text1)" }}>{s.value}</div>
            </div>
          ))}
        </div>

        {/* Main grid */}
        <div style={{ display:"grid", gridTemplateColumns:"1fr 1fr", gap:14, flex:1 }}>

          {/* Input */}
          <div style={{ background:"var(--cfo-bg1)", border:"1px solid var(--cfo-border)", borderRadius:10, padding:14, display:"flex", flexDirection:"column", gap:10 }}>
            <div style={{ display:"flex", alignItems:"center", gap:6 }}>
              <Brain size={13} style={{ color:"var(--cfo-text2)" }}/>
              <span style={{ fontSize:11, fontWeight:600, color:"var(--cfo-text0)" }}>Single Transaction Scoring</span>
            </div>

            <div>
              <label style={{ fontSize:9, color:"var(--cfo-text2)", display:"block", marginBottom:2 }}>Transaction ID</label>
              <input value={txnId} onChange={e=>setTxnId(e.target.value)}
                style={{ width:"100%", padding:"5px 8px", fontSize:11, background:"var(--cfo-bg2)", border:"1px solid var(--cfo-border)", borderRadius:5, color:"var(--cfo-text0)", outline:"none" }}/>
            </div>

            <div style={{ display:"grid", gridTemplateColumns:"1fr 1fr", gap:"5px 10px" }}>
              {Object.entries(FEAT_LABELS).map(([k,label])=>(
                <div key={k}>
                  <label style={{ fontSize:9, color:"var(--cfo-text2)", display:"block", marginBottom:1 }}>{label}</label>
                  <input type="number" step="any" value={feats[k]??"0"}
                    onChange={e=>setFeats(p=>({...p,[k]:e.target.value}))}
                    style={{ width:"100%", padding:"3px 6px", fontSize:11, background:"var(--cfo-bg2)", border:"1px solid var(--cfo-border)", borderRadius:4, color:"var(--cfo-text0)", outline:"none" }}/>
                </div>
              ))}
            </div>

            <button onClick={handleScore} disabled={loading}
              style={{ padding:"8px 0", borderRadius:6, border:"none", cursor:loading?"wait":"pointer",
                background:loading?"var(--cfo-bg3)":"#3b82f6", color:"#fff", fontSize:12, fontWeight:600 }}>
              {loading ? "Đang tính..." : "🔍 Score Transaction"}
            </button>
          </div>

          {/* Result */}
          <div style={{ background:"var(--cfo-bg1)", border:"1px solid var(--cfo-border)", borderRadius:10, padding:14, display:"flex", flexDirection:"column", gap:12 }}>
            {!result ? (
              <div style={{ flex:1, display:"flex", flexDirection:"column", alignItems:"center", justifyContent:"center", color:"var(--cfo-text2)", gap:10, minHeight:280 }}>
                <Brain size={32} style={{ opacity:.25 }}/>
                <span style={{ fontSize:11 }}>Nhập thông số và nhấn Score để xem kết quả</span>
              </div>
            ) : (
              <>
                {/* Score */}
                <div style={{ display:"flex", alignItems:"center", gap:12, padding:"12px 14px", borderRadius:8, background:tc!.bg, border:`1px solid ${tc!.color}33` }}>
                  <div style={{ fontSize:34, fontWeight:800, color:tc!.color, fontVariantNumeric:"tabular-nums" }}>
                    {(result.score*100).toFixed(1)}%
                  </div>
                  <div>
                    <div style={{ display:"flex", alignItems:"center", gap:5, color:tc!.color, fontWeight:700, fontSize:12, marginBottom:2 }}>
                      {tc!.icon} {result.risk_tier}
                    </div>
                    <div style={{ fontSize:10, color:"var(--cfo-text2)" }}>{result.recommended_action}</div>
                    <div style={{ fontSize:9, color:"var(--cfo-text2)", marginTop:2 }}>
                      Prediction: <strong style={{ color:result.prediction==="fraud"?"#ef4444":"#22c55e" }}>{result.prediction.toUpperCase()}</strong>
                      {result.threshold_used && <> · Threshold: {result.threshold_used}</>}
                    </div>
                  </div>
                </div>

                {/* Base models */}
                <div>
                  <div style={{ fontSize:9, color:"var(--cfo-text2)", marginBottom:5, textTransform:"uppercase", letterSpacing:".5px" }}>Base Model Scores</div>
                  {Object.entries(result.base_scores).map(([m,v])=>(
                    <div key={m} style={{ display:"flex", alignItems:"center", gap:8, marginBottom:4 }}>
                      <span style={{ fontSize:9, color:"var(--cfo-text2)", minWidth:72 }}>{m}</span>
                      <ScoreBar v={v} color={tc!.color}/>
                    </div>
                  ))}
                </div>

                {/* Top features */}
                <div>
                  <div style={{ fontSize:9, color:"var(--cfo-text2)", marginBottom:5, textTransform:"uppercase", letterSpacing:".5px" }}>Top Contributing Features</div>
                  {result.top_features.slice(0,5).map((f,i)=>(
                    <div key={f.feature} style={{ display:"flex", alignItems:"center", gap:8, padding:"4px 8px", borderRadius:5, background:"var(--cfo-bg2)", marginBottom:3 }}>
                      <span style={{ fontSize:9, color:"var(--cfo-text2)", minWidth:12 }}>{i+1}</span>
                      <div style={{ flex:1 }}>
                        <div style={{ fontSize:10, color:"var(--cfo-text0)", fontWeight:500 }}>{FEAT_LABELS[f.feature]??f.feature}</div>
                        <div style={{ fontSize:9, color:"var(--cfo-text2)" }}>value = {f.value.toFixed(3)}</div>
                      </div>
                      <span style={{ fontSize:10, color:tc!.color, fontWeight:600 }}>+{(f.contribution*100).toFixed(2)}%</span>
                    </div>
                  ))}
                </div>

                <div style={{ display:"flex", gap:6, flexWrap:"wrap" }}>
                  {[["Model",result.model_version],["Latency",`${result.latency_ms}ms`],["Features","18"]].map(([k,v])=>(
                    <div key={k} style={{ fontSize:9, color:"var(--cfo-text2)", background:"var(--cfo-bg2)", padding:"2px 7px", borderRadius:4 }}>
                      <span style={{ color:"var(--cfo-text2)" }}>{k}: </span><span style={{ color:"var(--cfo-text1)" }}>{v}</span>
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>
        </div>

        {/* Tier table */}
        <div style={{ background:"var(--cfo-bg1)", border:"1px solid var(--cfo-border)", borderRadius:10, padding:14 }}>
          <div style={{ fontSize:10, fontWeight:600, color:"var(--cfo-text0)", marginBottom:10, display:"flex", alignItems:"center", gap:6 }}>
            <Layers size={12} style={{ color:"var(--cfo-text2)" }}/> Multi-Tier Threshold Strategy
          </div>
          <div style={{ display:"grid", gridTemplateColumns:"repeat(4,1fr)", gap:8 }}>
            {(["CRITICAL","HIGH","MEDIUM","LOW"] as RiskTier[]).map(t=>{
              const c=TIER_CFG[t]; const i=TIER_INFO[t];
              return (
                <div key={t} style={{ padding:10, borderRadius:8, background:c.bg, border:`1px solid ${c.color}33` }}>
                  <div style={{ display:"flex", alignItems:"center", gap:4, color:c.color, fontWeight:700, fontSize:10, marginBottom:3 }}>{c.icon} {t}</div>
                  <div style={{ fontSize:13, fontWeight:700, color:"var(--cfo-text0)", marginBottom:3 }}>{i.range}</div>
                  <div style={{ fontSize:9, color:"var(--cfo-text2)", marginBottom:2 }}>{i.action}</div>
                  <div style={{ fontSize:9, color:"var(--cfo-text2)", opacity:.7 }}>SLA: {i.sla}</div>
                </div>
              );
            })}
          </div>
        </div>

      </div>
    </>
  );
}
