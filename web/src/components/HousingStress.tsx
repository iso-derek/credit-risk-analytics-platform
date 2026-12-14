import { useState, type FormEvent } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApi } from "../api";
import { percent } from "../format";
import { Card, ErrorState, Notice, Skeleton, Stat } from "./ui";

interface Snapshot {
  monthly_payment: number;
  home_value: number;
  ltv: number;
  equity: number;
}

interface HousingResult {
  before: Snapshot;
  after: Snapshot;
  change: Snapshot;
  assumptions: string;
  inputs: { key: string; label: string; default: number; minimum: number; maximum: number }[];
}

const endpoint = "/api/housing-stress";
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const wholeUsd = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", maximumFractionDigits: 0,
});
const usdChange = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", signDisplay: "exceptZero",
});
const percentagePoints = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: "exceptZero",
});

function ComparisonChart({ before, after, label, format }: {
  before: number; after: number; label: string; format: (value: number) => string;
}) {
  const comparisons = [{ scenario: "Before", value: before }, { scenario: "After", value: after }];

  return (
    <div style={{ height: 172 }}>
      <ResponsiveContainer>
        <BarChart data={comparisons} aria-label={label} margin={{ top: 6, right: 8, bottom: 0, left: 6 }}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="scenario" tickLine={false} axisLine={false} />
          <YAxis width="auto" tickLine={false} axisLine={false} tickFormatter={(value) => format(value)} />
          <Tooltip cursor={{ fill: "var(--surface-2)" }} formatter={(value) => [format(Number(value)), label]} />
          <Bar dataKey="value" fill="var(--brand)" radius={[6, 6, 0, 0]} maxBarSize={72} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export default function HousingStress() {
  const [url, setUrl] = useState(endpoint);
  const { data, error, loading } = useApi<HousingResult>(url);

  function calculate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const query = new URLSearchParams();
    for (const [key, value] of new FormData(event.currentTarget)) {
      query.set(key, String(value));
    }
    setUrl(`${endpoint}?${query}`);
  }

  return (
    <Card title="Housing Stress Lab" sub="Compare monthly payments and loan-to-value for one hypothetical mortgage.">
      <div className="stack">
        {data && (
          <form className="stack" onSubmit={calculate}>
            <div className="grid cols-3">
              {data.inputs.map((field) => (
                <label key={field.key} className="grid" style={{ gap: 6 }}>
                  <span className="stat-label">{field.label}</span>
                  <input
                    type="number" className="input" name={field.key}
                    defaultValue={field.default} min={field.minimum} max={field.maximum}
                    step={field.key === "remaining_months" ? 1 : "any"} required
                  />
                </label>
              ))}
            </div>
            <div className="row">
              <button type="submit" className="button button-primary">Calculate scenario</button>
            </div>
          </form>
        )}
        <div className="stack" aria-busy={loading} aria-live="polite">
          {error ? <ErrorState message={error} /> : loading || !data ? <Skeleton height={250} /> : (
            <>
              <div className="grid cols-2">
                <div className="stack">
                  <Stat label="Monthly principal & interest after reset" value={usd.format(data.after.monthly_payment)}
                    note={`Before: ${usd.format(data.before.monthly_payment)} · Change: ${usdChange.format(data.change.monthly_payment)} per month`} />
                  <ComparisonChart before={data.before.monthly_payment} after={data.after.monthly_payment}
                    label="Monthly principal and interest" format={wholeUsd.format} />
                </div>
                <div className="stack">
                  <Stat label="Loan-to-value after price decline" value={percent(data.after.ltv)}
                    note={`Before: ${percent(data.before.ltv)} · Change: ${percentagePoints.format(data.change.ltv * 100)} percentage points`} />
                  <ComparisonChart before={data.before.ltv} after={data.after.ltv}
                    label="Loan-to-value" format={percent} />
                </div>
              </div>
              <div className="grid cols-2">
                <Stat label="Home value" value={wholeUsd.format(data.after.home_value)}
                  note={`Before: ${wholeUsd.format(data.before.home_value)}`} />
                <Stat label="Home equity" value={wholeUsd.format(data.after.equity)}
                  note={`Before: ${wholeUsd.format(data.before.equity)}`} />
              </div>
              {data.after.equity < 0 && <Notice tone="warn">The outstanding balance exceeds the stressed home value.</Notice>}
              <div className="small muted">{data.assumptions}</div>
            </>
          )}
        </div>
      </div>
    </Card>
  );
}
