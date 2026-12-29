import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Download } from "lucide-react";
import { apiUrl, useApi, type Band, type StressSettings } from "../api";
import { useDataset } from "../context";
import { integer, money, percent } from "../format";
import { Card, ErrorState, Notice, PageHead, Segmented, Skeleton, Slider, Stat } from "../components/ui";
import HousingStress from "../components/HousingStress";
import CorrelatedLosses from "../components/CorrelatedLosses";
import CorrelationEstimate from "../components/CorrelationEstimate";
import LossMeasures from "../components/LossMeasures";
import ReverseStress from "../components/ReverseStress";

interface StressSegment {
  segment: string;
  applicants: number;
  baseline_expected_loss: number;
  scenario_expected_loss: number;
  change: number;
  exposure_share: number;
  share_of_increases: number | null;
}

interface ScenarioData {
  baseline: { expected_loss: number; mean_pd: number; exposure: number };
  scenario: { expected_loss: number; mean_pd: number; exposure: number };
  change: number;
  bands: (Band & { baseline: number; scenario: number })[];
  assumptions: StressSettings;
  attribution: {
    by: string;
    options: { key: string; label: string }[];
    rows: StressSegment[];
    method: string;
    share_note: string;
    no_increase: string;
  };
}

function lossChange(value: number) {
  return value > 0 ? `+${money(value)}` : money(value);
}

function SegmentAttribution({ attribution, by, onChange }: {
  attribution: ScenarioData["attribution"]; by: string | undefined; onChange: (key: string) => void;
}) {
  const largest = attribution.rows[0];
  return (
    <Card title="Loss drivers by borrower segment" sub="Ranked by change in expected loss from the baseline">
      <div className="stack">
        <label className="row">
          <span className="small">Group by</span>
          <select className="input" value={by ?? attribution.by} onChange={event => onChange(event.target.value)}>
            {attribution.options.map(option => <option key={option.key} value={option.key}>{option.label}</option>)}
          </select>
        </label>
        <p className="small muted" aria-live="polite">
          {largest?.change > 0 ? (
            <><strong>{largest.segment}</strong> has the largest increase of {money(largest.change)}.
              It accounts for {percent(largest.share_of_increases)} of increases and {percent(largest.exposure_share)} of baseline exposure.</>
          ) : attribution.no_increase}
        </p>
        <div className="scroll-x" tabIndex={0}>
          <table className="table" aria-label="Baseline and scenario expected loss by borrower segment">
            <thead>
              <tr>
                <th scope="col">Segment</th><th scope="col" className="right">Borrowers</th>
                <th scope="col" className="right">Baseline loss</th><th scope="col" className="right">Scenario loss</th>
                <th scope="col" className="right">Loss change</th><th scope="col" className="right">Share of increases</th>
                <th scope="col" className="right">Baseline exposure share</th>
              </tr>
            </thead>
            <tbody>
              {attribution.rows.map(row => (
                <tr key={row.segment}>
                  <th scope="row">{row.segment}</th><td className="right">{integer(row.applicants)}</td>
                  <td className="right">{money(row.baseline_expected_loss)}</td>
                  <td className="right">{money(row.scenario_expected_loss)}</td>
                  <td className="right">{lossChange(row.change)}</td>
                  <td className="right">{percent(row.share_of_increases)}</td>
                  <td className="right">{percent(row.exposure_share)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="small muted">{attribution.share_note}</p>
      </div>
    </Card>
  );
}

export default function Scenarios() {
  const { meta, metaError } = useDataset();
  return (
    <>
      <PageHead title="What-if scenarios" />
      <div className="stack">
        {meta?.period && (
          <Notice>
            <strong>Stressing a stressed period.</strong> {meta.period.implication}{" "}
            <a href={meta.period.source_url} target="_blank" rel="noreferrer">Source for the 2005–06 boom and bust: BIS (2007)</a>
          </Notice>
        )}
        <section className="stack" aria-label="Portfolio stress testing">
          <h2>Portfolio stress testing</h2>
          {metaError ? <ErrorState message={metaError} /> : meta ? (
            <PortfolioScenarios key={meta.dataset} downturn={meta.illustrative_downturn} baselineLgd={meta.lgd} />
          ) : <Skeleton height={320} />}
        </section>
        <HousingStress />
      </div>
    </>
  );
}

function PortfolioScenarios({ downturn, baselineLgd }: { downturn: StressSettings; baselineLgd: number }) {
  const { dataset } = useDataset();
  const presets = [
    { key: "today", label: "Baseline", settings: { odds: 1, lgd: baselineLgd, exposure: 1 } },
    { key: "mild", label: "Illustrative downturn", settings: downturn },
    { key: "severe", label: "Severe recession", settings: { odds: 3, lgd: 0.6, exposure: 1.1 } },
    { key: "boom", label: "Strong economy", settings: { odds: 0.75, lgd: 0.4, exposure: 1 } },
  ];
  const [settings, setSettings] = useState(downturn);
  const [by, setBy] = useState<string>();
  const [debounced, setDebounced] = useState(settings);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(settings), 120);
    return () => clearTimeout(timer);
  }, [settings]);
  const { data, error, loading } = useApi<ScenarioData>(apiUrl("scenario", dataset, { ...debounced, by }));
  const preset = presets.find(({ settings: item }) => item.odds === settings.odds && item.lgd === settings.lgd && item.exposure === settings.exposure)?.key ?? "";
  const update = (key: keyof StressSettings) => (value: number) => setSettings((previous) => ({ ...previous, [key]: value }));

  return (
    <>
      <div className="grid cols-3">
        <Card title="Scenario assumptions" sub="Apply a shared shock to the held-out borrower cohort.">
          <div className="stack">
            <Segmented label="Preset" value={preset} onChange={(key) => {
              const chosen = presets.find((item) => item.key === key);
              if (chosen) setSettings(chosen.settings);
            }} options={presets.map(({ key, label }) => ({ key, label }))} />
            <Slider label="Default odds multiplier" value={settings.odds} min={0.25} max={4} step={0.25}
              display={`×${settings.odds.toFixed(2)}`} onChange={update("odds")}
              help="Multiplies each applicant's odds of default. ×2 roughly doubles risk for low-risk applicants." />
            <Slider label="Loss given default" value={settings.lgd} min={0} max={1} step={0.05}
              display={percent(settings.lgd, 0)} onChange={update("lgd")}
              help="Share of a defaulted loan that is never recovered." />
            <Slider label="Exposure" value={settings.exposure} min={0} max={2} step={0.1}
              display={`${settings.exposure >= 1 ? "+" : "−"}${Math.abs((settings.exposure - 1) * 100).toFixed(0)}%`}
              onChange={update("exposure")} help="Scales each borrower's exposure proxy." />
          </div>
        </Card>

        <div className="span-2 stack" style={{ minWidth: 0 }} aria-busy={loading}>
          {error ? <ErrorState message={error} /> : !data ? <Skeleton height={380} /> : (
            <>
              <div className="grid cols-3">
                <Stat label="Baseline expected loss" value={money(data.baseline.expected_loss)}
                  note={`${percent(baselineLgd, 0)} assumed loss given default`} />
                <Stat label="Scenario expected loss" value={money(data.scenario.expected_loss)}
                  note={`Mean default probability ${percent(data.scenario.mean_pd)}`} />
                <Stat label="Loss change" tone={data.change > 0 ? "up" : data.change < 0 ? "down" : undefined}
                  value={lossChange(data.change)}
                  note={data.baseline.expected_loss > 0 ? `${percent(data.change / data.baseline.expected_loss)} vs. baseline` : undefined} />
              </div>
              <p className="small muted">
                Applied assumptions · {data.assumptions.odds.toFixed(2)}× default odds · {percent(data.assumptions.lgd, 0)} loss given default · {data.assumptions.exposure.toFixed(2)}× exposure
              </p>
              <SegmentAttribution attribution={data.attribution} by={by} onChange={setBy} />
              <LossMeasures settings={data.assumptions} />
              <ReverseStress lgd={data.assumptions.lgd} />
              <CorrelatedLosses settings={data.assumptions} />
              <CorrelationEstimate />
              <Card title="How applicants move between risk bands" sub="Number of applicants in each band at baseline and under the scenario">
                <div style={{ height: 260 }}>
                  <ResponsiveContainer>
                    <BarChart data={data.bands.map((band) => ({ ...band, label: band.name }))} margin={{ top: 8, right: 8, bottom: 0, left: -12 }}>
                      <CartesianGrid vertical={false} />
                      <XAxis dataKey="label" tickLine={false} axisLine={false} />
                      <YAxis allowDecimals={false} tickLine={false} axisLine={false} />
                      <Tooltip cursor={{ fill: "var(--surface-2)" }} formatter={(value) => [integer(Number(value)), undefined]} />
                      <Legend />
                      <Bar dataKey="baseline" name="Baseline" fill="var(--faint)" radius={[6, 6, 0, 0]} />
                      <Bar dataKey="scenario" name="Scenario" fill="var(--brand)" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </Card>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <p className="small muted">{data.attribution.method}</p>
                <a className="button" href={apiUrl("downloads/scenario", dataset, { ...data.assumptions })}>
                  <Download size={16} aria-hidden /> Download scenario
                </a>
              </div>
            </>
          )}
        </div>
      </div>
    </>
  );
}
