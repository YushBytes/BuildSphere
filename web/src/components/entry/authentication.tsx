"use client";

import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { Hexagon, ArrowUpRight } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useSession } from "@/components/providers";
import { DevIdentityBanner } from "@/components/shell/app-shell";
import styles from "./entry.module.css";

type Options={configured:boolean;registration?:boolean;methods:string[]};
export function Authentication({registration=false,errorMessage}:{registration?:boolean;errorMessage?:string}) {
  const {session}=useSession();
  const [options,setOptions]=useState<Options>();
  const [busy,setBusy]=useState("");
  useEffect(()=>{
    const controller=new AbortController();
    fetch("/api/auth/options",{cache:"no-store",signal:controller.signal}).then(r=>r.json()).then(setOptions).catch(()=>{
      if(!controller.signal.aborted) setOptions({configured:false,methods:[]});
    });
    return ()=>controller.abort();
  },[]);
  const labels:Record<string,string>={github:"Continue with GitHub",google:"Continue with Google",email:"Continue with email"};
  return <div className={styles.public}><DevIdentityBanner/><div className={styles.authLayout}>
    <aside className={styles.authStory} data-entry-motion>
      <Link className={styles.brand} href="/welcome"><Hexagon aria-hidden/>BuildSphere</Link>
      <h2>Every connection.<br/>Back to the code.</h2>
      <p>Explore the structure of your project, inspect its source and decide with evidence.</p>
      <div className={styles.authDiagram} aria-hidden><i/><span/><i/><span/><i/></div>
      <Link href="/welcome#demo">Explore the public demonstration <ArrowUpRight size={17} aria-hidden/></Link>
    </aside>
    <main id="main" className={styles.authMain}>
      <Link className={styles.back} href="/welcome">Back to BuildSphere</Link>
      <h1>{registration?"Make sense of what you built.":"Welcome back."}</h1>
      <p>{registration?"Create your account through a verified sign-in provider.":"Sign in to return to your projects and source evidence."}</p>
      {errorMessage&&<p role="alert">{errorMessage}</p>}
      <div className={styles.authActions}>
        {!options?<p role="status">Checking sign-in availability...</p>:session?.userId?
          <Link className={styles.primary} href="/onboarding">Continue to your account</Link>:
          options.configured?<>
            {options.methods.map(method=><a key={method} className={styles.authMethod}
              href={`/api/auth/login?return_to=%2Fonboarding&provider=${encodeURIComponent(method)}`}
              aria-disabled={Boolean(busy)} onClick={()=>setBusy(method)}>
              {busy===method?"Opening secure sign-in...":labels[method]??"Continue securely"}<ArrowUpRight size={17} aria-hidden/>
            </a>)}
            {!options.methods.length&&<a className={styles.primary} href="/api/auth/login?return_to=%2Fonboarding">Continue securely <ArrowUpRight size={17} aria-hidden/></a>}
            <p className={styles.small}>Your provider verifies your identity. BuildSphere keeps the session in an httpOnly cookie.</p>
            {registration&&!options.registration&&<p role="status">This instance currently accepts previously linked accounts. New-account registration is unavailable.</p>}
          </>:<div className={styles.unavailable} role="status"><h2>Secure sign-in is unavailable.</h2><p>This instance is not accepting sign-ins yet. You can explore the public demonstration while account access is being configured.</p><Link href="/welcome#demo">Explore the demonstration</Link></div>}
      </div>
      <p className={styles.small}>{registration?"Already have an account?":"New to BuildSphere?"} <Link href={registration?"/sign-in":"/register"}>{registration?"Sign in":"Get started"}</Link></p>
      <p className={styles.small}>Account sign-in and access to private repositories are authorized separately.</p>
    </main>
  </div></div>;
}

export function VerifiedWelcome() {
  const router=useRouter();
  const client=useQueryClient();
  const [name,setName]=useState("");
  const [intent,setIntent]=useState("");
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  useEffect(()=>{
    const controller=new AbortController();
    fetch("/api/bs/platform/users/me",{signal:controller.signal}).then(r=>r.ok?r.json():Promise.reject()).then(user=>setName(user.name??"")).catch(()=>{});
    try {
      const saved=sessionStorage.getItem("bs.entry.intent");
      if(saved) { const url=new URL(saved);if(url.protocol==="https:"&&!url.username&&!url.password) queueMicrotask(()=>{if(!controller.signal.aborted) setIntent(url.href);}); }
    } catch { /* A saved public URL is optional. */ }
    return ()=>controller.abort();
  },[]);
  async function complete(event:FormEvent) {
    event.preventDefault();setError("");setBusy(true);
    try {
      const response=await fetch("/api/auth/onboarding",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name:name.trim()})});
      if(!response.ok) throw new Error("Could not complete your profile. Check your session and try again.");
      await client.invalidateQueries({queryKey:["organizations"]});
      router.replace("/"); router.refresh();
    } catch(e) {setError(e instanceof Error?e.message:"Could not continue.");setBusy(false);}
  }
  return <div className={styles.public}><DevIdentityBanner/><main id="main" className={styles.welcome}>
    <Link className={styles.brand} href="/welcome"><Hexagon aria-hidden/>BuildSphere</Link>
    <h1>A place for your<br/>next discovery.</h1><p>Your identity is verified. Choose the name you would like to use.</p>
    <form onSubmit={complete}><label htmlFor="profile-name">Your name</label><input id="profile-name" value={name} onChange={e=>setName(e.target.value)} autoComplete="name" required minLength={1} maxLength={200}/>
      {intent&&<div className={styles.saved}><p>Your saved project URL</p><code>{intent}</code><small>Kept for your next import. Nothing has been fetched or imported.</small></div>}
      {error&&<p role="alert">{error}</p>}<button className={styles.primary} disabled={busy||!name.trim()}>{busy?"Preparing your account...":"Enter BuildSphere"}</button></form>
  </main></div>;
}
