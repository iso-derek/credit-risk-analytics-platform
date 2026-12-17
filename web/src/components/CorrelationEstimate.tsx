import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApi } from "../api";
import { percent } from "../format";
import { Card, ErrorState, Skeleton } from "./ui";

interface Estimate {
  rho: number; low: number; high: number; persistence: number; lgd: number; basel_rho: number;
  first_year: number; last_year: number; years: number;
  annual: { year: number; charge_off_rate: number; factor: number }[];
  lgd_sensitivity: { lgd: number; rho: number; low: number; high: number }[];
  crisis: { years: number[]; all_years: number; excluded: number };
  method: string; limits: string[]; source: string; source_url: string;
}

export default function CorrelationEstimate() {
  const { data, error } = useApi<Estimate>("/api/correlation-estimate");
  return (
    <Card title="What correlation does history imply?"
      sub="Estimated from how much U.S. credit-card losses swing between good and bad years">
      {error ? <ErrorState message={error} /> : !data ? <Skeleton height={320} /> : (
        <div className="stack">
          <p>
            Card charge-offs from {data.first_year} to {data.last_year} imply <strong>ρ ≈ {data.rho.toFixed(3)}</strong> (95%
            interval {data.low.toFixed(3)} to {data.high.toFixed(3)}). Basel's {data.basel_rho.toFixed(2)} for credit cards{" "}
            {data.basel_rho > data.low && data.basel_rho < data.high ? "lies inside that interval" : "lies outside that interval"}.
          </p>
          <div style={{ height: 240 }}>
            <ResponsiveContainer>
              <BarChart data={data.annual} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}
                aria-label="Annual U.S. credit-card charge-off rate by year">
                <CartesianGrid vertical={false} />
                <XAxis dataKey="year" tickLine={false} axisLine={false} minTickGap={24} />
                <YAxis width={44} ticks={[0, 0.02, 0.04, 0.06, 0.08, 0.1]} domain={[0, 0.1]} tickFormatter={value => percent(value, 0)} tickLine={false} axisLine={false} />
                <Tooltip formatter={value => [percent(Number(value), 2), "Charge-off rate"]} />
                <Bar dataKey="charge_off_rate" isAnimationActive={false}>
                  {data.annual.map(row => (
                    <Cell key={row.year} fill={data.crisis.years.includes(row.year) ? "var(--brand)" : "var(--faint)"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="small muted">
            Share of card balances written off each year, net of recoveries. Highlighted: {data.crisis.years.join(" and ")}.
            They matter a lot: on a simpler estimate that ignores how good and bad years cluster, leaving them out lowers ρ from{" "}
            {data.crisis.all_years.toFixed(3)} to {data.crisis.excluded.toFixed(3)}.
          </p>
          <div className="scroll-x" tabIndex={0}>
            <table className="table" aria-label="Estimated correlation by assumed loss given default">
              <thead>
                <tr>
                  <th scope="col">Assumed loss given default</th>
                  <th scope="col" className="right" style={{ textTransform: "none" }}>Estimated ρ</th>
                  <th scope="col" className="right">95% interval</th>
                </tr>
              </thead>
              <tbody>
                {data.lgd_sensitivity.map(row => (
                  <tr key={row.lgd}>
                    <th scope="row" style={{ textTransform: "none" }}>{percent(row.lgd, 0)}{row.lgd === data.lgd ? " (used above)" : ""}</th>
                    <td className="right">{row.rho.toFixed(3)}</td>
                    <td className="right">{row.low.toFixed(3)} to {row.high.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="small muted">{data.method}</p>
          <ul className="small muted">{data.limits.map(limit => <li key={limit}>{limit}</li>)}</ul>
          <p className="small muted">Source: <a href={data.source_url} target="_blank" rel="noreferrer">{data.source}</a></p>
        </div>
      )}
    </Card>
  );
}
