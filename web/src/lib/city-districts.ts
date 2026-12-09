/** Pack real directory groups into a square footprint; no repository facts are synthesized. */
export function cityDistrictPositions(nodes:{id:string;path:string|null}[]) {
  const groups=new Map<string,{id:string;path:string|null}[]>();
  for(const node of nodes) {
    const directory=node.path?.split("/").slice(0,-1).join("/") || "/";
    const members=groups.get(directory) ?? [];
    members.push(node);groups.set(directory,members);
  }
  const directories=[...groups.keys()].sort();
  const columns=Math.max(1,Math.ceil(Math.sqrt(directories.length)));
  const width=Math.max(1,Math.ceil(Math.sqrt(Math.max(0,...[...groups.values()].map(group => group.length)))));
  const stride=(width+3)*1.6;
  const positions=new Map<string,{x:number;z:number}>();
  directories.forEach((directory,index) => {
    const members=groups.get(directory)!;
    members.sort((a,b) => (a.path ?? "").localeCompare(b.path ?? "") || a.id.localeCompare(b.id));
    members.forEach((node,local) => positions.set(node.id,{
      x:(index%columns)*stride+(local%width)*1.6,
      z:Math.floor(index/columns)*stride+Math.floor(local/width)*1.6,
    }));
  });
  return positions;
}
