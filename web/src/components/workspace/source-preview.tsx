import { Folder } from "lucide-react";
import type { WorkspaceEntry } from "@/lib/api/workspace";
import styles from "./workspace.module.css";

/** Source containment from a bounded real file inventory, not inferred dependencies. */
export function SourcePreview({entry,compact=false}:{entry:Pick<WorkspaceEntry,"preview"|"source">&{project:Pick<WorkspaceEntry["project"],"id"|"name">};compact?:boolean}) {
  const groups=new Map<string,number>();
  for(const file of entry.preview) {
    const name=file.path.includes("/")?file.path.split("/")[0]??"root":"root";
    groups.set(name,(groups.get(name)??0)+1);
  }
  if(!entry.source||!groups.size) return <div className={styles.neutralPreview}><Folder aria-hidden size={compact?25:48}/>{!compact&&<p>No analyzed source preview yet.</p>}</div>;
  return <svg className={compact?styles.compactPreview:styles.preview} viewBox="0 0 520 300" role="img" aria-label={`Source inventory preview for ${entry.project.name}: up to six directory groups from ${entry.preview.length} sampled paths across ${entry.source.file_count} files`}>
    <defs><linearGradient id={`ground-${entry.project.id}-${compact}`} x1="0" x2="1" y2="1"><stop stopColor="#387b72"/><stop offset="1" stopColor="#203d38"/></linearGradient></defs>
    {[...groups].slice(0,6).map(([name,count],i)=>{
      const x=70+(i%3)*155;const y=60+Math.floor(i/3)*125;
      return <g key={name} transform={`translate(${x} ${y})`}>
        <path d="M0 35 65 0 130 35 65 70Z" fill={`url(#ground-${entry.project.id}-${compact})`} stroke="#5c9c8b"/>
        <path d="M0 35v8l65 35v-8M65 78l65-35v-8" fill="#183a32" stroke="#467864"/>
        {Array.from({length:Math.min(count,6)},(_,n)=>{
          const bx=32+(n%3)*23-(Math.floor(n/3)*9),by=25+Math.floor(n/3)*14;
          return <g key={n} transform={`translate(${bx} ${by})`}><path d="M0 0 10-5 20 0 10 5Z" fill="#b9dbc6"/><path d="M0 0v-20l10-5 10 5v20l-10 5Z" fill="#83b8a6"/><path d="M0-20 10-25 20-20 10-15Z" fill="#d3e7c6"/><path d="M10-15v20l10-5v-20Z" fill="#487f72"/></g>;
        })}
        {!compact&&<text x="65" y="104" textAnchor="middle" fill="currentColor" fontSize="13">{name.length>16?name.slice(0,15)+"…":name}/</text>}
      </g>;
    })}
  </svg>;
}
