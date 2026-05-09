import { BookOpen, Coins, Landmark } from "lucide-react";

import { Panel, PanelHead, PanelTitle } from "../../../components/ui/Panel";

const cards = [
  { title: "Counterparties", desc: "Merchant and bank settlement profiles", icon: Landmark },
  { title: "Chart of accounts", desc: "PSP ledger account mapping", icon: Coins },
  { title: "Journal entries", desc: "Posted ledger and audit trail", icon: BookOpen },
];

export default function FinanceMasterData() {
  return (
    <>
      <div className="px-5 pt-3.5 pb-2.5 bg-fin-bg1 border-b border-fin-border">
        <div className="font-display text-[15px] font-medium text-fin-text0">Master Data</div>
        <div className="text-[10px] text-fin-text2 mt-0.5">Merchant, bank, and accounting configuration</div>
      </div>
      <div className="p-5 grid grid-cols-3 gap-3">
        {cards.map(({ title, desc, icon: Icon }) => (
          <Panel key={title}>
            <PanelHead>
              <Icon size={14} className="text-fin-green-md" />
              <PanelTitle>{title}</PanelTitle>
            </PanelHead>
            <div className="p-3.5 text-[11px] text-fin-text2">{desc}</div>
          </Panel>
        ))}
      </div>
    </>
  );
}
