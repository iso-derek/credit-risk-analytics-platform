import { apiUrl, useApi, type StressSettings } from "../api";
import { useDataset } from "../context";
import { integer, money, percent } from "../format";
import { Card, ErrorState, Skeleton } from "./ui";

interface Step { label: string; change: number | null; total: number }
interface LossMeasuresData {
  measures: { key: string; label: string; question: string; value: number; share_of_exposure: number }[];
  exposure: number;
  risk_weighted_assets: number;
  has_arrears: boolean;
  basel_class: string;
  rho: number;
  confidence: number;
  stages: { stage: number; label: string; borrowers: number; exposure: number; provision: number }[];
  provision_bridge: Step[];
  capital_bridge: Step[];
  sensitivity: { label: string; ifrs9: number; basel: number; economic: number }[];
  limits: string[];
}

function signed(value: number) {
  return value > 0 ? `+${money(value)}` : money(value);
}

function Bridge({ title, steps }: { title: string; steps: Step[] }) {
  return (
    <div className="scroll-x" tabIndex={0}>
      <table className="table" aria-label={title}>
        <caption className="small muted" style={{ textAlign: "left", paddingBottom: 6 }}>{title}</caption>
        <thead>
          <tr><th scope="col">Step</th><th scope="col" className="right">Change</th><th scope="col" className="right">Running total</th></tr>
        </thead>
        <tbody>
          {steps.map((step, index) => (
            <tr key={step.label}>
              <th scope="row" style={{ textTransform: "none", fontWeight: index === 0 || index === steps.length - 1 ? 700 : 400 }}>{step.label}</th>
              <td className="right">{step.change === null ? "" : signed(step.change)}</td>
              <td className="right">{money(step.total)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function LossMeasures({ settings }: { settings: StressSettings }) {
  const { dataset } = useDataset();
  const { data, error, loading } = useApi<LossMeasuresData>(apiUrl("loss-measures", dataset, { ...settings }));
  return (
    <Card title="One portfolio, three loss numbers"
      sub="Same borrowers, default probabilities and loss given default as the scenario above, measured three ways">
      {error ? <ErrorState message={error} /> : !data ? <Skeleton height={360} /> : (
        <div className="stack" aria-busy={loading}>
          <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))" }}>
            {data.measures.map(measure => (
              <div className="card" key={measure.key}>
                <div className="stat-label">{measure.label}</div>
                <div className="stat-value" style={{ fontSize: "1.6rem" }}>{money(measure.value, true)}</div>
                <div className="stat-note">{percent(measure.share_of_exposure)} of exposure</div>
                <p className="small muted" style={{ marginTop: 8 }}>{measure.question}</p>
              </div>
            ))}
          </div>
          <p className="small muted">
            Basel risk-weighted assets: {money(data.risk_weighted_assets, true)}. Both capital figures cover unexpected losses at{" "}
            {percent(data.confidence, 1)} confidence. Basel treats these loans as {data.basel_class}.
          </p>
          {data.has_arrears && (
            <div className="scroll-x" tabIndex={0}>
              <table className="table" aria-label="IFRS 9 stages by months past due">
                <thead>
                  <tr>
                    <th scope="col">IFRS 9 stage</th><th scope="col" className="right">Borrowers</th>
                    <th scope="col" className="right">Exposure</th><th scope="col" className="right">Provision</th>
                  </tr>
                </thead>
                <tbody>
                  {data.stages.map(row => (
                    <tr key={row.stage}>
                      <th scope="row" style={{ textTransform: "none" }}>Stage {row.stage}<div className="small muted" style={{ fontWeight: 400 }}>{row.label}</div></th>
                      <td className="right">{integer(row.borrowers)}</td>
                      <td className="right">{money(row.exposure)}</td>
                      <td className="right">{money(row.provision)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <Bridge title="From expected loss to the IFRS 9 provision" steps={data.provision_bridge} />
          <Bridge title="From Basel capital to economic capital" steps={data.capital_bridge} />
          <div className="scroll-x" tabIndex={0}>
            <table className="table" aria-label="How the three loss numbers change with each assumption">
              <thead>
                <tr>
                  <th scope="col">Assumption</th><th scope="col" className="right">Provision</th>
                  <th scope="col" className="right">Basel capital</th><th scope="col" className="right">Economic capital</th>
                </tr>
              </thead>
              <tbody>
                {data.sensitivity.map(row => (
                  <tr key={row.label}>
                    <th scope="row" style={{ textTransform: "none" }}>{row.label}</th>
                    <td className="right">{money(row.ifrs9, true)}</td>
                    <td className="right">{money(row.basel, true)}</td>
                    <td className="right">{money(row.economic, true)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="small muted">{data.limits.map(limit => <li key={limit}>{limit}</li>)}</ul>
        </div>
      )}
    </Card>
  );
}
