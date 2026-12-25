import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiUrl, useApi } from "../api";
import { useDataset } from "../context";
import { integer, money, percent } from "../format";
import { Card, ErrorState, Skeleton } from "./ui";

interface Odds { severity: number | null; annual_probability: number; return_period_years: number | null; beyond_max: boolean }
interface ReverseStressData {
  buffer: { provision: number; capital: number; total: number; lgd: number };
  stress_lgd: number;
  expected_loss: number;
  breaking_odds: number | null;
  breaking_mean_pd: number | null;
  baseline_mean_pd: number;
  correlations: ({ label: string; rho: number; worst_year_breaks: boolean } & Odds)[];
  curve: ({ rho: number } & Odds)[];
  worst_year: { year: number; severity: number };
  default_rho: number;
  method: string;
  limits: string[];
}

function years(row: Odds) {
  if (row.return_period_years === null) return "Never in this model";
  return row.beyond_max ? "More than 1,000,000 years" : `${integer(Math.round(row.return_period_years))} years`;
}

export default function ReverseStress({ lgd }: { lgd: number }) {
  const { dataset } = useDataset();
  const safeLgd = lgd > 0 ? lgd : 0.05;
  const { data, error, loading } = useApi<ReverseStressData>(apiUrl("reverse-stress", dataset, { lgd: safeLgd }));
  return (
    <Card title="Reverse stress test: what would use up the buffer?"
      sub="Works backwards from the provision plus capital held before the stress, using the scenario's loss given default">
      {error ? <ErrorState message={error} /> : !data ? <Skeleton height={340} /> : (
        <div className="stack" aria-busy={loading}>
          <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))" }}>
            <div className="card">
              <div className="stat-label">Buffer held</div>
              <div className="stat-value" style={{ fontSize: "1.6rem" }}>{money(data.buffer.total, true)}</div>
              <div className="stat-note">Provision {money(data.buffer.provision, true)} + Basel capital {money(data.buffer.capital, true)}</div>
            </div>
            <div className="card">
              <div className="stat-label">Default shock that uses it up</div>
              <div className="stat-value" style={{ fontSize: "1.6rem" }}>
                {data.breaking_odds === null ? "None" : `×${data.breaking_odds.toFixed(2)} odds`}
              </div>
              <div className="stat-note">
                {data.breaking_odds === null || data.breaking_mean_pd === null
                  ? "Even certain default on every loan falls short"
                  : `Mean default probability ${percent(data.baseline_mean_pd)} → ${percent(data.breaking_mean_pd)}`}
              </div>
            </div>
          </div>
          <p className="small muted">
            Setting the default odds slider to this multiplier, with {percent(data.stress_lgd, 0)} loss given default, gives an
            expected loss equal to the buffer.
          </p>
          <div className="scroll-x" tabIndex={0}>
            <table className="table" aria-label="How bad a year must be to use up the buffer at each correlation">
              <thead>
                <tr>
                  <th scope="col">Correlation used</th><th scope="col" className="right" style={{ textTransform: "none" }}>ρ</th>
                  <th scope="col" className="right">Breaking year (SD below average)</th><th scope="col" className="right">About once every</th>
                  <th scope="col" className="right">A year like {data.worst_year.year}?</th>
                </tr>
              </thead>
              <tbody>
                {data.correlations.map(row => (
                  <tr key={row.label}>
                    <th scope="row" style={{ textTransform: "none" }}>{row.label}</th>
                    <td className="right">{row.rho.toFixed(3)}</td>
                    <td className="right">{row.severity === null ? "—" : `${row.severity.toFixed(2)} SD`}</td>
                    <td className="right">{years(row)}</td>
                    <td className="right">{row.worst_year_breaks ? "Breaks it" : "Survives"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="small muted">
            {data.worst_year.year} was the worst year in U.S. card charge-offs since 1985: about {data.worst_year.severity.toFixed(1)}{" "}
            standard deviations below average on our estimate.
          </p>
          <div style={{ height: 240 }}>
            <ResponsiveContainer>
              <LineChart data={data.curve.filter(point => point.return_period_years !== null && !point.beyond_max)}
                margin={{ top: 8, right: 12, bottom: 0, left: 0 }}
                aria-label="Years between buffer-breaking losses at each correlation">
                <CartesianGrid vertical={false} />
                <XAxis dataKey="rho" type="number" domain={[0, 0.2]} tickFormatter={value => Number(value).toFixed(2)}
                  tickLine={false} axisLine={false} />
                <YAxis dataKey="return_period_years" scale="log" domain={[1, 1_000_000]} allowDataOverflow width={64}
                  tickFormatter={value => integer(Number(value))} tickLine={false} axisLine={false} />
                <Tooltip labelFormatter={value => `ρ = ${Number(value).toFixed(3)}`}
                  formatter={value => [`about once every ${integer(Math.round(Number(value)))} years`, "Buffer used up"]} />
                <ReferenceLine x={data.default_rho} stroke="var(--brand)" strokeDasharray="4 4" />
                <Line dataKey="return_period_years" stroke="var(--text)" dot={false} strokeWidth={2} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <p className="small muted">
            Years between buffer-breaking losses, by correlation (log scale, up to a million years). Dashed line: our estimate. Higher correlation
            makes bad years hit more borrowers at once, so the buffer breaks more often.
          </p>
          <p className="small muted">{data.method}</p>
          <ul className="small muted">{data.limits.map(limit => <li key={limit}>{limit}</li>)}</ul>
        </div>
      )}
    </Card>
  );
}
