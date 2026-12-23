"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Settings } from "lucide-react";
import type { ReactNode } from "react";

export function Brand() {
  return <Link href="/" className="fc-brand">
    <svg aria-hidden viewBox="0 0 40 40" width="34" height="34">
      <path d="M3 12L20 3 37 12 20 21Z" fill="var(--fc-mint)"/>
      <path d="M3 19l17 9 17-9M3 27l17 9 17-9" stroke="var(--fc-mint)" strokeWidth="3.5" fill="none"/>
    </svg>BuildSphere
  </Link>;
}

export function FocusedFrame({children,banner}:{children:ReactNode;banner:ReactNode}) {
  const path=usePathname();
  return <div className="fc-root" data-theme="dark">
    {banner}
    <header className="fc-top">
      <Brand/>
      <nav aria-label="Project navigation">
        <Link href="/projects" aria-current={["/","/projects"].includes(path)?"page":undefined}>My projects</Link>
        <Link href="/import" aria-current={path==="/import"?"page":undefined}>Import project</Link>
        <Link href="/settings" aria-label="Account settings"><Settings size={18} aria-hidden/></Link>
      </nav>
    </header>
    <main id="main" className="fc-body">{children}</main>
    <footer className="fc-foot"><Link href="/operations">Operations</Link><Link href="/operations/projects">Manage projects</Link></footer>
  </div>;
}
