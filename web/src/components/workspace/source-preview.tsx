import { Folder } from "lucide-react";
import type { WorkspaceEntry } from "@/lib/api/workspace";
import styles from "./workspace.module.css";

/** Source containment from a bounded real file inventory, not inferred dependencies. */
export function SourcePreview({entry,compact=false}:{entry:Pick<WorkspaceEntry,"preview"|"source">&{project:Pick<WorkspaceEntry["project"],"id"|"name">};compact?:boolean}) {
  const directories = entry.preview.map(file => file.path.split("/").slice(0, -1));
  const commonRoot = directories[0]?.[0];
  const showSubdirectories = Boolean(commonRoot && directories.every(path => path[0] === commonRoot) && directories.some(path => path.length > 1));
  const groups=new Map<string,number>();
  for(const path of directories) {
    const name=(showSubdirectories ? path.slice(0, 2).join("/") : path[0]) || "root";
    groups.set(name,(groups.get(name)??0)+1);
  }
  if(!entry.source||!groups.size) return <div className={styles.neutralPreview}><Folder aria-hidden size={compact?25:48}/>{!compact&&<p>No analyzed source preview yet.</p>}</div>;
  const visibleGroups = [...groups].slice(0, 6);
  const diagramWidth = visibleGroups.length === 1 ? 320 : visibleGroups.length === 2 ? 410 : 520;
  const diagramHeight = visibleGroups.length > 3 ? 300 : 180;
  return <svg className={compact?styles.compactPreview:styles.preview} viewBox={`0 0 ${diagramWidth} ${diagramHeight}`} role="img" aria-label={`Source inventory preview for ${entry.project.name}: up to six directory groups from ${entry.preview.length} sampled paths across ${entry.source.file_count} files`}>
    {visibleGroups.map(([name,count],i)=>{
      const row = Math.floor(i / 3);
      const rowSize = Math.min(3, visibleGroups.length - row * 3);
      const x = (diagramWidth - (130 + (rowSize - 1) * 155)) / 2 + (i % 3) * 155;
      const y = 30 + row * 125;
      return <g key={name} transform={`translate(${x} ${y})`}>
        <path d="M0 35 65 0 130 35 65 70Z" fill="#354667" stroke="#8197c2"/>
        <path d="M0 35v8l65 35v-8M65 78l65-35v-8" fill="#24324e" stroke="#627593"/>
        {Array.from({length:Math.min(count,6)},(_,n)=>{
          const bx=32+(n%3)*23-(Math.floor(n/3)*9),by=25+Math.floor(n/3)*14;
          return <g key={n} transform={`translate(${bx} ${by})`}><path d="M0 0 10-5 20 0 10 5Z" fill="#f5cf92"/><path d="M0 0v-20l10-5 10 5v20l-10 5Z" fill="#e6b478"/><path d="M0-20 10-25 20-20 10-15Z" fill="#ffe2ae"/><path d="M10-15v20l10-5v-20Z" fill="#a36d43"/></g>;
        })}
        {!compact&&<text x="65" y="104" textAnchor="middle" fill="currentColor" fontSize="13">{name.length>16?name.slice(0,15)+"…":name}/</text>}
      </g>;
    })}
  </svg>;
}
