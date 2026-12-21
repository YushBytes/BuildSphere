"use client";

import dynamic from "next/dynamic";
import { useMemo, useState } from "react";
import { layoutScene, sceneFromGraph } from "@/lib/observatory/scene";

import styles from "./entry.module.css";

const Canvas = dynamic(()=>import("@/components/observatory/canvas"),{ssr:false,loading:()=> <p role="status">Preparing the architecture...</p>});
const Observatory = dynamic(() => import("@/components/observatory/observatory").then(m => m.Observatory), {
  ssr:false, loading:() => <p role="status">Preparing the public source map...</p>,
});
const files = [
  {id:"checkout",name:"checkout",kind:"function",path:"checkout/flow.py",line:4},
  {id:"subtotal",name:"subtotal",kind:"function",path:"cart/prices.py",line:1},
  {id:"price-file",name:"prices.py",kind:"file",path:"cart/prices.py",line:1},
  {id:"flow-file",name:"flow.py",kind:"file",path:"checkout/flow.py",line:1},
  {id:"fee",name:"shipping_fee",kind:"function",path:"shipping/quote.py",line:1},
  {id:"quote-file",name:"quote.py",kind:"file",path:"shipping/quote.py",line:1},
  {id:"ready",name:"GET /ready",kind:"endpoint",path:"api/routes.py",line:1},
  {id:"routes-file",name:"routes.py",kind:"file",path:"api/routes.py",line:1},
];
const scene = sceneFromGraph({
  version_id:"public-v1",analysis_id:"public-analysis",truncated:false,entities:files,
  relationships:[
    {id:"call-price",source_id:"checkout",target_id:"subtotal",kind:"CALLS",method:"python_ast"},
    {id:"call-fee",source_id:"checkout",target_id:"fee",kind:"CALLS",method:"python_ast"},
    {id:"price-def",source_id:"price-file",target_id:"subtotal",kind:"IMPLEMENTS",method:"python_ast"},
    {id:"flow-def",source_id:"flow-file",target_id:"checkout",kind:"IMPLEMENTS",method:"python_ast"},
    {id:"fee-def",source_id:"quote-file",target_id:"fee",kind:"IMPLEMENTS",method:"python_ast"},
    {id:"route-def",source_id:"routes-file",target_id:"ready",kind:"EXPOSES",method:"python_ast"},
  ],
},{project:"public-relay",version:"public-v1",analysis:"public-analysis"})!;
const excerpts:Record<string,string> = {
  checkout:`from cart.prices import subtotal
from shipping.quote import shipping_fee

def checkout(prices, distance):
    return subtotal(prices) + shipping_fee(distance)`,
  subtotal:`def subtotal(prices):
    return sum(prices)`,
  fee:`def shipping_fee(distance):
    return distance * 2`,
  ready:`@app.get('/ready')
def ready():
    return {'status': 'ok'}`,
};
export default function PublicDemo() {
  const [selected,setSelected]=useState("checkout");
  const node=scene.nodes.find(n=>n.id===selected)!;
  const source=excerpts[selected] ?? (selected==="price-file"?excerpts.subtotal:selected==="quote-file"?excerpts.fee:selected==="routes-file"?excerpts.ready:excerpts.checkout);
  return <div>
    <Observatory scene={scene} selected={selected} onSelect={setSelected}/>
    <div className="entry-demo-source" aria-live="polite">
      <p>{node.source?.path} <span>Public demonstration source</span></p>
      <pre tabIndex={0} aria-label="Demonstration source excerpt">{source}</pre>
    </div>
  </div>;
}


export function HeroScene() {
  const [selected,setSelected]=useState("checkout");
  const [spatial,setSpatial]=useState(false);
  const [failed,setFailed]=useState(false);
  const layout=useMemo(()=>spatial && !failed ? layoutScene(scene,selected,"overview","balanced") : null,[failed,selected,spatial]);
  const node=scene.nodes.find(n=>n.id===selected)!;
  const calls=scene.edges.filter(edge=>edge.kind==="CALLS" && edge.from===selected);
  return <div className={styles.liveHero}>
    <p className={styles.demoLabel}>Public Relay source map</p>
    <div className={styles.traceHeader}>
      <h2>Trace a function</h2>
      {!failed && <button type="button" aria-pressed={spatial} onClick={()=>setSpatial(value=>!value)}>3D view</button>}
    </div>
    {layout && <Canvas layout={layout} selected={selected} quality="balanced" overviewOnResize pick={setSelected}
      hover={()=>{}} fault={()=>setFailed(true)} measure={()=>{}}/>}
    {failed && <p className={styles.heroFallback} role="status">3D is unavailable. The call trace and source are available below.</p>}
    <div className={styles.heroSelection} role="group" aria-label="Demonstration entities">
      {scene.nodes.filter(n=>n.kind==="function").map(n=><button key={n.id} type="button" aria-pressed={selected===n.id} onClick={()=>setSelected(n.id)}>{n.label}</button>)}
    </div>
    <div className={styles.trace} aria-live="polite">
      <span>{node.label}</span>
      {calls.length > 0 ? <ul aria-label="Calls in the sample source">{calls.map(edge=>{
        const target=scene.nodes.find(item=>item.id===edge.to);
        return target && <li key={edge.id}><span>calls</span><button type="button" onClick={()=>setSelected(target.id)}>{target.label}</button></li>;
      })}</ul> : <p>No outgoing calls in this sample map.</p>}
    </div>
    <div className={styles.heroEvidence} aria-live="polite"><p>{node.source?.path}</p><pre>{excerpts[selected]??"Select a function to inspect its public source."}</pre></div>
  </div>;
}
