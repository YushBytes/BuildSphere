export type SourceWindow = { start_line: number; lines: string[] };

/** Longest-common-subsequence diff of two bounded source windows, never a full-file patch. */
export function sourceWindowDiff(path: string, before: SourceWindow, after: SourceWindow): string {
  const a = before.lines, b = after.lines;
  if (a.length > 120 || b.length > 120) throw new Error("Source windows must contain at most 120 lines");
  const lengths = Array.from({length:a.length+1}, () => new Uint16Array(b.length+1));
  const at=(i:number,j:number) => lengths[i]?.[j] ?? 0;
  for (let i=a.length-1;i>=0;i--) for (let j=b.length-1;j>=0;j--) {
    lengths[i]![j] = a[i] === b[j] ? at(i+1,j+1)+1 : Math.max(at(i+1,j),at(i,j+1));
  }
  const result = [`--- before/${path}`,`+++ after/${path}`,
    `@@ -${a.length ? before.start_line : 0},${a.length} +${b.length ? after.start_line : 0},${b.length} @@`];
  let i=0,j=0;
  while (i<a.length || j<b.length) {
    if (i<a.length && j<b.length && a[i] === b[j]) {result.push(` ${a[i]}`);i++;j++;}
    else if (i<a.length && (j===b.length || at(i+1,j)>=at(i,j+1))) result.push(`-${a[i++]}`);
    else result.push(`+${b[j++]}`);
  }
  return result.join("\n");
}
