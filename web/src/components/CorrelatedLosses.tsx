import { useEffect, useState } from "react";
import { Area, AreaChart, CartesianGrid, Legend, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiUrl, useApi, type StressSettings } from "../api";
import { useDataset } from "../context";
import { integer, money, percent } from "../format";
import { Card, ErrorState, Skeleton, Slider } from "./ui";

interface LossSummary { mean: number; p99: number; p99_minus_mean: number; std: number; mean_standard_error: number }

interface CorrelatedData {
  rho: number;
  simulations: number;
  seed: number;
  borrowers: number;
  expected_loss: number;
  independent: LossSummary;
  correlated: LossSummary;
  references: { label: string; rho: number; p99: number }[];
  histogram: { from: number; to: number; independent: number; correlated: number }[];
  dependence_note: string;
  method: string;
}

const CASES = [
  { key: "independent", label: "Independent defaults", color: "var(--faint)" },
  { key: "correlated", label: "Correlated defaults", color: "var(--brand)" },
] as const;

export default function CorrelatedLosses({ settings }: { settings: StressSettings }) {
  const { dataset } = useDataset();
  const [rho, setRho] = useState(0.025);
  const [debouncedRho, setDebouncedRho] = useState(rho);
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedRho(rho), 200);
    return () => clearTimeout(timer);
  }, [rho]);
  const { data, error, loading } = useApi<CorrelatedData>(apiUrl("correlated-losses", dataset, { ...settings, rho: debouncedRho }));

  return (
    <Card title="Losses when borrowers default together"
      sub="Same default probabilities, loss given default and exposures as the scenario above. Only the dependence between defaults changes.">
      <div className="stack" aria-busy={loading}>
        <Slider label="Asset correlation (ρ)" value={rho} min={0} max={0.5} step={0.005} display={rho.toFixed(3)}
          onChange={setRho} help="Share of each borrower's credit quality driven by one shared economic factor. 0 means independent defaults." />
        {error ? <ErrorState message={error} /> : !data ? <Skeleton height={300} /> : (
          <>
            <div className="scroll-x" tabIndex={0}>
              <table className="table" aria-label="Simulated loss summary for independent and correlated defaults">
                <thead>
                  <tr>
                    <th scope="col">Default dependence</th><th scope="col" className="right">Mean loss</th>
                    <th scope="col" className="right">99th-percentile loss</th><th scope="col" className="right">99th percentile − mean</th>
                  </tr>
                </thead>
                <tbody>
                  {CASES.map(({ key, label }) => (
                    <tr key={key}>
                      <th scope="row" style={{ textTransform: "none" }}>{key === "correlated" ? `${label} (ρ = ${data.rho.toFixed(3)})` : label}</th>
                      <td className="right">{money(data[key].mean)}</td>
                      <td className="right">{money(data[key].p99)}</td>
                      <td className="right">{money(data[key].p99_minus_mean)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="small muted">
              Expected loss (sum of PD × LGD × exposure): <strong>{money(data.expected_loss)}</strong>. Both simulated means
              estimate it; the gap is Monte Carlo noise (standard error {money(data.correlated.mean_standard_error)} for the
              correlated case). The 99th percentile is {data.independent.p99_minus_mean > 0
                ? `${(data.correlated.p99_minus_mean / data.independent.p99_minus_mean).toFixed(1)}× further above the mean`
                : "further above the mean"} when defaults are correlated.
            </p>
            <div style={{ height: 280 }}>
              <ResponsiveContainer>
                <AreaChart data={data.histogram.map(bin => ({ ...bin, mid: (bin.from + bin.to) / 2 }))}
                  aria-label="Distribution of simulated portfolio losses for independent and correlated defaults"
                  margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
                  <CartesianGrid vertical={false} />
                  <XAxis dataKey="mid" type="number" domain={["dataMin", "dataMax"]} tickFormatter={value => money(value, true)}
                    tickLine={false} axisLine={false} />
                  <YAxis width={48} tickFormatter={value => percent(value, 0)} tickLine={false} axisLine={false} />
                  <Tooltip labelFormatter={value => `Loss ≈ ${money(Number(value))}`}
                    formatter={(value, name) => [`${percent(Number(value), 1)} of simulated periods`, name]} />
                  <Legend />
                  {CASES.map(({ key, label, color }) => (
                    <Area key={key} dataKey={key} name={label} type="stepAfter" stroke={color} fill={color}
                      fillOpacity={key === "correlated" ? 0.35 : 0.25} strokeWidth={2} isAnimationActive={false} />
                  ))}
                  <ReferenceLine x={data.expected_loss} stroke="var(--text)" strokeDasharray="4 4" />
                  <ReferenceLine x={data.correlated.p99} stroke="var(--brand)" strokeDasharray="1 3" strokeWidth={2} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
            <p className="small muted">Dashed line: expected loss. Dotted line: 99th-percentile loss with correlated defaults.</p>
            <div className="scroll-x" tabIndex={0}>
              <table className="table" aria-label="99th-percentile loss at the estimated and Basel correlations">
                <thead>
                  <tr>
                    <th scope="col">Correlation used</th><th scope="col" className="right" style={{ textTransform: "none" }}>ρ</th>
                    <th scope="col" className="right">99th-percentile loss</th>
                  </tr>
                </thead>
                <tbody>
                  {data.references.map(row => (
                    <tr key={row.label}>
                      <th scope="row" style={{ textTransform: "none" }}>{row.label}</th>
                      <td className="right">{row.rho.toFixed(3)}</td>
                      <td className="right">{money(row.p99)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="small muted">
              This table uses the large-portfolio formula, so it leaves out the small effect of individual borrowers' luck.
            </p>
            <p className="small muted">{data.dependence_note}</p>
            <p className="small muted">
              {data.method} {integer(data.simulations)} simulated periods · {integer(data.borrowers)} borrowers · seed {data.seed}.
            </p>
          </>
        )}
      </div>
    </Card>
  );
}
