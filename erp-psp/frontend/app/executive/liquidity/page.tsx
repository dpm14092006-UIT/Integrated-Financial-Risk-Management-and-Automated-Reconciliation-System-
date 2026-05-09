"use client";

import { TrendingUp, DollarSign, ArrowUpRight, ArrowDownLeft } from "lucide-react";
import { AreaChart, Area, LineChart, Line, CartesianGrid, XAxis, YAxis, Tooltip, ResponsiveContainer, ComposedChart, Bar } from "recharts";

import { Panel, PanelHead, PanelTag, PanelTitle } from "../../../components/ui/Panel";

const LIQUIDITY_DATA = [
  { time: "00:00", cashIn: 125, cashOut: 85, net: 40 },
  { time: "02:00", cashIn: 240, cashOut: 110, net: 130 },
  { time: "04:00", cashIn: 180, cashOut: 150, net: 30 },
  { time: "06:00", cashIn: 320, cashOut: 200, net: 120 },
  { time: "08:00", cashIn: 450, cashOut: 280, net: 170 },
  { time: "10:00", cashIn: 580, cashOut: 320, net: 260 },
  { time: "12:00", cashIn: 720, cashOut: 410, net: 310 },
  { time: "14:00", cashIn: 650, cashOut: 380, net: 270 },
  { time: "16:00", cashIn: 480, cashOut: 350, net: 130 },
  { time: "18:00", cashIn: 320, cashOut: 290, net: 30 },
  { time: "20:00", cashIn: 210, cashOut: 180, net: 30 },
  { time: "22:00", cashIn: 140, cashOut: 120, net: 20 },
];

const FORECAST_DATA = [
  { date: "May 09", inflow: 1200, outflow: 890 },
  { date: "May 10", inflow: 1450, outflow: 920 },
  { date: "May 11", inflow: 1680, outflow: 1050 },
  { date: "May 12", inflow: 1520, outflow: 980 },
  { date: "May 13", inflow: 1890, outflow: 1120 },
  { date: "May 14", inflow: 2100, outflow: 1240 },
  { date: "May 15", inflow: 1950, outflow: 1150 },
];

export default function ExecutiveLiquidity() {
  const totalInflow = LIQUIDITY_DATA.reduce((sum, d) => sum + d.cashIn, 0);
  const totalOutflow = LIQUIDITY_DATA.reduce((sum, d) => sum + d.cashOut, 0);
  const netFlow = totalInflow - totalOutflow;
  const forecastNet = FORECAST_DATA.reduce((sum, d) => sum + (d.inflow - d.outflow), 0);

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border">
        <div className="font-display text-[16px] font-medium text-cfo-text0">Liquidity</div>
        <div className="text-[11px] text-cfo-text2 mt-0.5">Cash inflow/outflow movement and 7-day forecast</div>
      </div>
      <div className="p-5 grid gap-3">
        <div className="grid grid-cols-4 gap-3">
          <Metric icon={<DollarSign size={15} />} label="Total Inflow 24h" value={`$${(totalInflow).toFixed(0)}M`} tone="teal" />
          <Metric icon={<ArrowDownLeft size={15} />} label="Total Outflow 24h" value={`$${(totalOutflow).toFixed(0)}M`} tone="red" />
          <Metric icon={<ArrowUpRight size={15} />} label="Net Position" value={`$${(netFlow).toFixed(0)}M`} tone={netFlow >= 0 ? "green" : "red"} />
          <Metric icon={<TrendingUp size={15} />} label="7-day Forecast" value={`$${(forecastNet).toFixed(0)}M`} tone="blue" />
        </div>

        <Panel theme="dark">
          <PanelHead theme="dark">
            <TrendingUp size={14} className="text-cfo-teal" />
            <PanelTitle theme="dark">24h Cash flow movement</PanelTitle>
            <PanelTag variant="live">REALTIME</PanelTag>
          </PanelHead>
          <div className="h-[360px] p-3">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={LIQUIDITY_DATA}>
                <defs>
                  <linearGradient id="cashInGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#00d4a8" stopOpacity={0.3} />
                    <stop offset="95%" stopColor="#00d4a8" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#1e304844" />
                <XAxis dataKey="time" tick={{ fill: "#4a6880", fontSize: 10 }} />
                <YAxis tickFormatter={(v) => `$${v}M`} tick={{ fill: "#4a6880", fontSize: 10 }} />
                <Tooltip
                  contentStyle={{ background: "#0d1520", border: "1px solid #1e3048", color: "#e8f0f8" }}
                  formatter={(value) => [`$${Number(value).toFixed(0)}M`, ""]}
                />
                <Area type="monotone" dataKey="cashIn" stackId="1" stroke="#00d4a8" fill="url(#cashInGrad)" name="Cash in" />
                <Line type="monotone" dataKey="cashOut" stroke="#ff4a4a" strokeWidth={2} name="Cash out" dot={false} />
                <Line type="monotone" dataKey="net" stroke="#1e90ff" strokeWidth={2} strokeDasharray="5 5" name="Net" dot={false} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <Panel theme="dark">
          <PanelHead theme="dark">
            <PanelTitle theme="dark">7-day settlement forecast</PanelTitle>
            <PanelTag variant="live">FORECAST</PanelTag>
          </PanelHead>
          <div className="h-[280px] p-3">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={FORECAST_DATA}>
                <CartesianGrid stroke="#1e304844" />
                <XAxis dataKey="date" tick={{ fill: "#4a6880", fontSize: 10 }} />
                <YAxis tickFormatter={(v) => `$${v}M`} tick={{ fill: "#4a6880", fontSize: 10 }} />
                <Tooltip contentStyle={{ background: "#0d1520", border: "1px solid #1e3048", color: "#e8f0f8" }} />
                <Bar dataKey="inflow" fill="#00d4a8" name="Expected inflow" />
                <Line type="monotone" dataKey="outflow" stroke="#ff4a4a" strokeWidth={2} name="Expected outflow" dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <Panel theme="dark">
          <PanelHead theme="dark"><PanelTitle theme="dark">Settlement accounts</PanelTitle></PanelHead>
          <table className="w-full text-[11px]">
            <thead>
              <tr className="bg-cfo-bg0">
                <th className="tbl-head text-cfo-text2">Bank</th>
                <th className="tbl-head text-cfo-text2">Account</th>
                <th className="tbl-head text-cfo-text2">Balance</th>
                <th className="tbl-head text-cfo-text2">Currency</th>
                <th className="tbl-head text-cfo-text2">Last Update</th>
              </tr>
            </thead>
            <tbody>
              {[
                { bank: "VCB", account: "1111...*****", balance: "$18.5M", currency: "VND", time: "22:34 UTC" },
                { bank: "Citibank", account: "****5892", balance: "$8.2M", currency: "USD", time: "22:31 UTC" },
                { bank: "Binance", account: "psp.bnx", balance: "42,500 USDT", currency: "USDT", time: "22:29 UTC" },
              ].map((row, i) => (
                <tr key={i} className="border-t border-cfo-border hover:bg-cfo-bg2">
                  <td className="tbl-cell text-cfo-text0">{row.bank}</td>
                  <td className="tbl-cell text-cfo-text2 font-mono text-[10px]">{row.account}</td>
                  <td className="tbl-cell text-cfo-teal tabular-nums">{row.balance}</td>
                  <td className="tbl-cell text-cfo-text1">{row.currency}</td>
                  <td className="tbl-cell text-cfo-text2 text-[10px]">{row.time}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>
    </>
  );
}

function Metric({ icon, label, value, tone }: { icon: React.ReactNode; label: string; value: string; tone: "teal" | "red" | "green" | "blue" }) {
  const toneMap = {
    teal: "bg-cfo-teal-dim border-cfo-teal text-cfo-teal",
    red: "bg-cfo-red-dim border-cfo-red text-cfo-red",
    green: "bg-cfo-green-dim border-cfo-green text-cfo-green",
    blue: "bg-cfo-blue-dim border-cfo-blue text-cfo-blue",
  };
  return (
    <div className={`border rounded px-3.5 py-3 ${toneMap[tone]}`}>
      <div className="flex items-center gap-2 text-[10px] opacity-90">{icon}{label}</div>
      <div className="text-[22px] font-medium tabular-nums mt-1">{value}</div>
    </div>
  );
}
