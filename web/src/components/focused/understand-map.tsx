import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { repository } from "@/lib/api/endpoints";
import { sharedIntelligence } from "@/lib/api/shared-intelligence";
import { sceneFromGraph, type SceneEdge, type SceneNode } from "@/lib/observatory/scene";
import { Explain, Sources, type Scope } from "./understand-evidence";
import styles from "./understand.module.css";

type Branch = { edge: SceneEdge; other: SceneNode; incoming: boolean };
export function branches(nodes: SceneNode[], edges: SceneEdge[], id: string) {
  const index = new Map(nodes.map(n => [n.id, n]));
  const choices: Branch[] = [];
  for (const edge of edges) {
    if (edge.from !== id && edge.to !== id) continue;
    const incoming = edge.from !== id;
    const other = index.get(incoming ? edge.from : edge.to);
    if (other) choices.push({ edge, other, incoming });
  }
  return choices.sort((a,b) => Number(a.edge.kind === "CONTAINS") - Number(b.edge.kind === "CONTAINS"));
}

function Search({ scope, select }: { scope: Scope; select: (id: string) => void }) {
  const [q, setQ] = useState("");
  const results = useQuery({
    queryKey: ["guide-search", scope.project, scope.analysis, q],
    queryFn: ({ signal }) => repository.graphSearch(scope.project, scope.analysis, q, signal),
    enabled: !!q,
  });
  const matches = results.data?.items as { id: string; name: string; path?: string }[] | undefined;
  return <search>
    <form className={styles.bar} onSubmit={event => {
      event.preventDefault();
      setQ(String(new FormData(event.currentTarget).get("source") ?? "").trim());
    }}>
      <input aria-label="Find a file or symbol" name="source" placeholder="Find a file or symbol" required maxLength={200} />
      <button className="fc-secondary">Search</button>
    </form>
    {results.isFetching && <p role="status">Searching…</p>}
    {results.isError && <p role="alert">Search failed. Try a different query.</p>}
    {matches && <div className={styles.scroll}>
      <p>{matches.length} matches shown. Refine the search for other results.</p>
      {matches.map(m => <button key={m.id} onClick={() => { setQ(""); select(m.id); }}>{m.name} · {m.path}</button>)}
    </div>}
  </search>;
}

function describe(kind: string) {
  const names: Record<string,string> = {
    CALLS: "calls", IMPORTS: "imports", IMPLEMENTS: "implements", CONTAINS: "contains",
    DEFINES: "defines", DEPENDS_ON: "depends on", REFERENCES: "references",
  };
  return names[kind] ?? kind.toLowerCase().replaceAll("_", " ");
}

export function MapView({ scope, start }: { scope: Scope; start: string }) {
  const [trail, setTrail] = useState([start]);
  const focus = trail.at(-1) ?? start;
  const [count,setCount] = useState(4);
  const [selected, setSelected] = useState("");
  const graph = useQuery({
    queryKey: ["guide-near", scope.project, scope.version, scope.analysis, focus],
    queryFn: ({signal}) => sharedIntelligence.semantics(scope.project,scope.version,scope.analysis,signal,focus || undefined),
  });
  const scene = sceneFromGraph(graph.data,scope);
  const node = focus ? scene?.nodes.find(n => n.id === focus) : scene?.nodes.find(n => n.source);
  const neighbors = node && scene ? branches(scene.nodes,scene.edges,node.id) : [];
  const branch = neighbors.find(n => n.edge.id === selected) ?? neighbors[0];
  const other = branch?.other;
  const source = other?.source ? other : node;
  const item = source?.source && { path: source.source.path, line: source.source.line ?? null, symbol_id: source.id };
  function move(next: string[]) {
    setCount(4);
    setSelected("");
    setTrail(next.slice(-30));
    document.getElementById("connection-title")?.focus();
  }
  return <section>
    <div className={styles.bar}>
      <h2 id="connection-title" tabIndex={-1}>Explore connections</h2>
      {trail.length > 1 && <button onClick={() => move(trail.slice(0,-1))}>← Previous symbol</button>}
      <Search scope={scope} select={id => move([...trail,id])} />
    </div>
    {graph.isPending && <p role="status">Reading nearby connections…</p>}
    {graph.isError && <button onClick={() => void graph.refetch()}>Retry connections</button>}
    {graph.isSuccess && !scene && <p role="alert">Could not verify the graph for this version.</p>}
    {scene && !node && <p>No matching symbol in this excerpt. Try a source search.</p>}
    {node && scene && <>
      <p>Static source links. These arrows show the recorded direction, not execution order.</p>
      <div className={styles.rail}>
        <div className={styles.node}><small>{node.kind}</small><h3>{node.label}</h3>{node.source?.path}</div>
        {branch && <div key={branch.edge.id} className={styles.edge} data-incoming={branch.incoming}>
          <span>{describe(branch.edge.kind)}</span>
          {branch.incoming ? <ArrowLeft aria-label="Incoming" /> : <ArrowRight aria-label="Outgoing" />}
        </div>}
        {other && <div className={styles.node}><small>{other.kind}</small><h3>{other.label}</h3>{other.source?.path}</div>}
      </div>
      <div className={styles.split}>
        <section>
          <h3>{neighbors.length ? "Choose a connection" : "No adjacent links in this excerpt"}</h3>
          <div className={styles.scroll}>
            {neighbors.slice(0,count).map(n => <button key={n.edge.id} aria-pressed={branch?.edge.id === n.edge.id}
              onClick={() => { setSelected(n.edge.id); document.getElementById("edge-detail")?.focus(); }}>
              {n.incoming ? "←" : "→"} {describe(n.edge.kind)} · {n.other.label}
            </button>)}
          </div>
          {neighbors.length > count && <button onClick={() => setCount(count+6)}>More connections</button>}
          {scene.truncated && <p>Partial graph. Search the full analysis above.</p>}
          {node.source && <Sources key={node.id} scope={scope} items={[{symbol_id:node.id,path:node.source.path,line:node.source.line??null}]} />}
        </section>
        <section id="edge-detail" className={styles.panel} tabIndex={-1} aria-live="polite">
          {branch && <>
            <small>{branch.edge.provenance === "static" ? "Static analysis" : branch.edge.provenance === "unknown" ? "Unverified relationship" : "Inferred relationship"}</small>
            <h3>{branch.incoming ? other?.label : node.label} {describe(branch.edge.kind)} {branch.incoming ? node.label : other?.label}</h3>
            {branch.edge.source && <p>{branch.edge.source.path}{branch.edge.source.line && ":" + branch.edge.source.line}</p>}
            {other && other.id !== node.id && <button className="fc-primary" onClick={() => move([...trail,other.id])}>Explore {other.label} →</button>}
          </>}
          {item && <div key={item.symbol_id}>
            {other?.source && <Sources scope={scope} items={[item]}/>}
            <Explain scope={scope} item={item}/>
          </div>}
        </section>
      </div>
    </>}
  </section>;
}
