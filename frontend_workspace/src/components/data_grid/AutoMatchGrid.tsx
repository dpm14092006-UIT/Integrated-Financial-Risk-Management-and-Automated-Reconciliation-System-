type MatchRow = {
  id: string;
  status: "MATCHED" | "MISMATCH" | "REVIEW";
  amount: number;
  currency: string;
};

const demoRows: MatchRow[] = [
  { id: "TX-1092", status: "MATCHED", amount: 4200, currency: "USD" },
  { id: "TX-1141", status: "REVIEW", amount: 12000, currency: "USD" },
  { id: "TX-1204", status: "MISMATCH", amount: 3300, currency: "EUR" }
];

export default function AutoMatchGrid({ rows = demoRows }: { rows?: MatchRow[] }) {
  return (
    <div className="card">
      <table style={{ width: "100%", borderCollapse: "collapse" }}>
        <thead>
          <tr>
            <th align="left">ID</th>
            <th align="left">Status</th>
            <th align="right">Amount</th>
            <th align="left">Currency</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td>{row.id}</td>
              <td>{row.status}</td>
              <td align="right">{row.amount.toLocaleString()}</td>
              <td>{row.currency}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
