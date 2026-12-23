"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { useSession } from "@/components/providers";
import { DevIdentityBanner } from "@/components/shell/app-shell";
import { Brand } from "@/components/focused/frame";

const steps=[
  {name:"checkout",title:"Checkout",description:"Checkout combines the item total with a delivery fee.",path:"checkout/flow.py",code:"from cart.prices import subtotal\nfrom shipping.quote import shipping_fee\n\ndef checkout(prices, distance):\n    return subtotal(prices) + shipping_fee(distance)"},
  {name:"subtotal",title:"Items",description:"The cart adds the prices together.",path:"cart/prices.py",code:"def subtotal(prices):\n    return sum(prices)"},
  {name:"shipping_fee",title:"Delivery",description:"Delivery costs two units per unit of distance.",path:"shipping/quote.py",code:"def shipping_fee(distance):\n    return distance * 2"},
];
const colors=["#70f1cf","#9dbdff","#c6acff"];
function Trace({step}:{step:number}){
  return <svg className="fc-stack" viewBox="0 0 590 510" role="img" aria-label="Checkout calls two functions, subtotal and shipping fee">
    <defs>{colors.map((color,j)=><linearGradient id={"plate"+j} key={color} x2="1" y2="1">
      <stop stopColor="#172536"/><stop offset="1" stopColor={color} stopOpacity={step===j?0.52:0.2}/>
    </linearGradient>)}</defs>
    {[2,1,0].map(j=><g key={j} transform={"translate(226 "+(110+j*142)+")"} stroke={colors[j]}>
      <path d="M-199 0L0 90 199 0V12L0 102 -199 12Z" fill="#132434"/>
      <path d="M-199 0L0 -90 199 0 0 90Z" fill={"url(#plate"+j+")"} strokeWidth={step===j?3:1}/>
      <path d="M-176 0L0 -79 176 0 0 79Z" opacity=".3" fill="none"/>
      <g transform="matrix(.95 -.43 .95 .43 0 0)" strokeWidth="6" fill="none" strokeLinecap="round" strokeLinejoin="round">
        {j===0?<path d="M-86 -45h30l17 65h89l19-47H-50M-21 44h1M36 44h1"/>:
        j===1?<path d="M-80 -37h99m22 0h23M-80 0h99m22 0h23M-80 37h99m22 0h23"/>:
        <path d="M-72 -40H23V23H-72ZM23 -20H55L78 5V23H23M-38 38a8 8 0 1 0 1 0M53 38a8 8 0 1 0 1 0"/>}
      </g>
      <path d="M150 -22l38 -31h52" fill="none"/><circle cx="150" cy="-22" r="4" fill={colors[j]}/>
      <text x="246" y="-47" fill={colors[j]} stroke="none" fontSize="20" fontWeight="700">{steps[j]!.title}</text>
    </g>)}
    {step>0&&<path key={step} className="fc-flow" d={"M62 135H12V"+(110+step*142)+"H33"} fill="none" stroke={colors[step]} strokeWidth="3" pathLength="1" strokeDasharray="1"/>}
  </svg>;
}

export function Landing(){
  const {session}=useSession();
  const [step,setStep]=useState(0);
  const [distance,setDistance]=useState(3);
  const item=steps[step]!;
  const signed=!!session?.userId;
  return <div className="fc-root" data-theme="dark">
    <DevIdentityBanner/>
    <header className="fc-top"><Brand/><nav aria-label="Account">
      <Link href={signed?"/projects":"/sign-in"}>{signed?"My projects":"Sign in"}</Link>
      {!signed&&<Link className="fc-secondary" href="/register">Get started</Link>}
    </nav></header>
    <main id="main" className="fc-body fc-hero">
      <section>
        <div className="fc-eyebrow">Interactive project guides</div>
        <h1>You built it. <em>Now understand&nbsp;it.</em></h1>
        <p>Start with what your project does. Follow a feature through its architecture, then open the code behind each step.</p>
        <div className="fc-actions">
          <Link className="fc-primary" href={signed?"/import":"/register"}>Import project <ArrowRight size={18} aria-hidden/></Link>
          <a className="fc-secondary" href="#example">Explore example</a>
        </div>
        <div className="fc-muted">GitHub · ZIP · Local folder</div>
      </section>
      <section aria-label="Illustrative checkout example">
        <Trace step={step}/>
        <div id="example" tabIndex={-1}>
          <div className="fc-between"><span className="fc-eyebrow">Teaching example · Python</span>
            <button onClick={()=>setStep(0)} aria-pressed={step===0}>checkout</button></div>
          <ul aria-label="Calls in the sample source">{steps.slice(1).map((s,j)=><li key={s.name}><button aria-pressed={j+1===step} onClick={()=>setStep(j+1)}>{s.name}</button></li>)}</ul>
          <div className="fc-distance">
            <label htmlFor="distance">Distance · {distance} km</label>
            <input id="distance" type="range" min="1" max="10" value={distance}
              aria-valuetext={distance+" km"} onChange={event=>{setDistance(Number(event.target.value));setStep(2);}}/>
            <output htmlFor="distance">Items 12 + 8 · Delivery {distance*2} · Total {20+distance*2}</output>
          </div>
          <div aria-live="polite">
            <p>{item.description}</p>
            {step!==0&&<p className="fc-muted">No outgoing calls in this sample map.</p>}
            <div className="fc-muted">{item.path}</div>
            <pre>{item.code}</pre>
          </div>
        </div>
      </section>
    </main>
  </div>;
}
