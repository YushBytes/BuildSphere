"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowUpRight, Hexagon, Menu, X } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useSession } from "@/components/providers";
import { DevIdentityBanner } from "@/components/shell/app-shell";
import styles from "./entry.module.css";

const Hero=dynamic(()=>import("./public-demo").then(m=>m.HeroScene),{ssr:false,loading:()=> <p role="status">Preparing the public source map...</p>});
const Demo=dynamic(()=>import("./public-demo"),{ssr:false,loading:()=><p role="status">Open the demonstration to explore the source map.</p>});
export function Landing() {
  const {session}=useSession();
  const router=useRouter();
  const [menu,setMenu]=useState(false);
  const [demo,setDemo]=useState(false);
  const [url,setUrl]=useState("");
  const [error,setError]=useState("");
  function begin(event:FormEvent) {
    event.preventDefault();
    try {
      const parsed=new URL(url);
      if(parsed.protocol!=="https:" || parsed.username || parsed.password) throw new Error();
      sessionStorage.setItem("bs.entry.intent",parsed.href);
      router.push("/register");
    } catch { setError("Enter an HTTPS repository or website URL without embedded credentials."); }
  }
  return <div className={styles.public}>
    <DevIdentityBanner/>
    <header className={styles.nav}>
      <Link href="/welcome" className={styles.brand}><Hexagon aria-hidden/>BuildSphere</Link>
      <button className={styles.menu} aria-label={menu?"Close navigation":"Open navigation"} aria-expanded={menu} onClick={()=>setMenu(!menu)}>{menu?<X/>:<Menu/>}</button>
      <nav aria-label="Public navigation" data-open={menu}>
        <a href="#product" onClick={()=>setMenu(false)}>Product</a><a href="#how-it-works" onClick={()=>setMenu(false)}>How it works</a><a href="#security" onClick={()=>setMenu(false)}>Security</a>
        <Link href="/sign-in">Sign in</Link><Link className={styles.primary} href={session?.userId?"/":"/register"}>{session?.userId?"Enter workspace":"Get started"}</Link>
      </nav>
    </header>
    <main id="main">
      <section className={styles.hero}>
        <div className={styles.intro}>
          <p className={styles.kicker}>Software intelligence, grounded in your source.</p>
          <h1>You built it.<br/>Now truly<br/>understand it.</h1>
          <p className={styles.lead}>For developers building with AI. Find your way through the architecture, follow its connections, and bring every explanation back to the code.</p>
          <form onSubmit={begin} className={styles.import}>
            <label htmlFor="entry-url">Start with a GitHub repository or website</label>
            <div><input id="entry-url" type="url" required maxLength={1000} placeholder="https://github.com/you/project" value={url} onChange={e=>setUrl(e.target.value)} aria-describedby={error?"url-error":undefined}/><button className={styles.primary}>Continue <ArrowUpRight size={17} aria-hidden/></button></div>
            {error&&<p id="url-error" role="alert">{error}</p>}
          </form>
          <a className={styles.textLink} href="#demo" onClick={()=>setDemo(true)}>Explore the public demonstration <ArrowUpRight size={17} aria-hidden/></a>
        </div>
        <div className={styles.heroVisual}><Hero/></div>
      </section>
      <section id="product" className={styles.editorial}>
        <p className={styles.kicker}>From files to understanding</p>
        <h2>See the system<br/>behind the source.</h2>
        <div className={styles.capabilities}>
          <article><h3>Architecture you can explore</h3><p>Navigate directory districts, distinguish software entities, and inspect extracted relationships in the Intelligence Observatory.</p></article>
          <article><h3>Answers you can check</h3><p>Ask about selected source with the configured local Qwen model. Inspect the cited lines and keep interpretation separate from source-confirmed facts.</p></article>
          <article><h3>Versions that stay in context</h3><p>Explore an immutable source snapshot. Selection, relationships and citations stay bound to the version you chose.</p></article>
        </div>
      </section>
      <section id="demo" className={styles.demo}>
        <div className={styles.sectionHeading}><div><p className={styles.kicker}>Public Relay demonstration</p><h2>Choose a component.<br/>Meet its source.</h2></div><p>A small, curated sample. No private repository access, account creation, or automatic AI inference.</p></div>
        {demo?<Demo/>:<button className={styles.demoStart} onClick={()=>setDemo(true)}><Hexagon size={50} aria-hidden/><span>Open the interactive Observatory</span><small>3D exploration with an accessible entity list</small></button>}
      </section>
      <section id="how-it-works" className={styles.workflow}>
        <h2>A path through<br/>your project.</h2>
        <ol>
          <li><h3>Bring the source</h3><p>Import a repository or archive. Private repository access requires separate authorization.</p></li>
          <li><h3>Explore the structure</h3><p>Open an immutable source snapshot. Follow a feature from X-Ray into its code and ask the project guide about the evidence.</p></li>
          <li><h3>Validate a change</h3><p>Run a supported application in a configured private preview, review browser and API test evidence, and compare findings across versions.</p></li>
        </ol>
      </section>
      <section id="security" className={styles.security}>
        <Hexagon size={42} aria-hidden/><h2>Your project.<br/>Your authority.</h2><div><p>Private project APIs enforce account and workspace membership. Signing in does not grant access to another developer&apos;s source.</p><p>Local intelligence is available through the configured local model. Execution capabilities use separate authorization and configured isolation. Source analysis does not execute imported code.</p><Link href="/sign-in">Continue to secure sign-in <ArrowUpRight size={17} aria-hidden/></Link></div>
      </section>
      <section className={styles.final}><h2>Understand what you built.<br/>Validate what you ship.</h2><Link className={styles.primary} href="/register">Get started <ArrowUpRight size={18} aria-hidden/></Link></section>
    </main>
    <footer className={styles.footer}><Link className={styles.brand} href="/welcome"><Hexagon aria-hidden/>BuildSphere</Link><p>Software intelligence with source evidence.</p><a href="#security">Security & privacy</a><Link href="/sign-in">Sign in</Link></footer>
  </div>;
}
