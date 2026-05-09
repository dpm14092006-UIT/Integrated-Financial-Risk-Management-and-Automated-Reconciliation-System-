import { formatVND, formatUSD } from "../../lib/formatters";

export default function AmountDisplay({ amount, currency = "VND" }: { amount: number | string; currency?: string }) {
  if (currency === "USD") return <span>{formatUSD(amount)}</span>;
  if (currency === "USDT") {
    return (
      <span>
        {new Intl.NumberFormat("vi-VN", {
          minimumFractionDigits: 2,
          maximumFractionDigits: 6,
        }).format(Number(amount))}{" "}
        USDT
      </span>
    );
  }
  return <span>{formatVND(amount)}</span>;
}
