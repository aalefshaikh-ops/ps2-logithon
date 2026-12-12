"use client";
import {api} from "@/lib/api";
import {dateLabel} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {Badge, Card, docName, EmptyState, ErrorState, Skeleton, Table} from "@/components/ui";

const loadRules = () => api.getRules();

export default function RulesPage() {
  const state = useData(loadRules);
  const rules = state.data?.rodtep;
  const docs = state.data?.cargo_requirements;
  return <>
    <header className="page-head"><div><h1>Rules</h1><p>Review incentive rules and mandatory documentation by cargo type.</p></div></header>
    <div className="stack">
      {state.loading ? <Card><Skeleton/></Card> : state.error ? <Card><ErrorState message={state.error} retry={state.reload}/></Card> : <>
        <Card><div className="card-head"><h2>Incentive rule versions</h2></div>
          {!rules?.length ? <EmptyState title="No rules available"/>
          : <Table label="Incentive rule versions" wide="tight-table"><thead><tr>{["Scheme","HS prefix","Rate","Effective from","Effective to","Source"].map(h => <th scope="col" key={h}>{h}</th>)}</tr></thead>
            <tbody>{rules.map(r => <tr key={r.id}><td><strong>{r.scheme}</strong></td><td className="num">{r.hs_prefix}</td><td><span className="num">{Number(r.rate_pct).toFixed(2)}%</span>{r.note ? <p className="subtle rate-note">{r.note}</p> : null}</td>
              <td className="num">{dateLabel(r.effective_from)}</td><td className="num">{dateLabel(r.effective_to)}</td><td>{r.source_ref ?? "—"}</td></tr>)}</tbody></Table>}
        </Card>
        <Card><div className="card-head"><h2>Required documents</h2></div>
          {!docs?.length ? <EmptyState title="No cargo requirements available"/>
          : <Table label="Cargo requirements"><thead><tr><th scope="col">Cargo type</th><th scope="col">Required documents</th></tr></thead>
            <tbody>{[...new Set(docs.map(d => d.cargo_type))].map(cargo => <tr key={cargo}>
              <td><strong>{cargo}</strong></td><td><div className="actions">{docs.filter(d => d.cargo_type === cargo).map(d =>
                <Badge key={d.required_doc_type} tone={d.regulatory ? "warning" : "neutral"}>{docName(d.required_doc_type)}{d.regulatory ? " · regulatory" : ""}</Badge>)}</div></td>
            </tr>)}</tbody>
          </Table>}
        </Card>
      </>}
    </div>
  </>;
}
