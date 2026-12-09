import {describe,expect,it} from "vitest";
import {sourceWindowDiff} from "./source-diff";

describe("bounded source window comparison", () => {
  it.each([
    [[],["new"]], [["old"],[]], [["same"],["same"]],
    [["a","b","a","c"],["a","a","d","c"]],
    [["","<script>literal</script>"],["","+addition","-literal"]],
  ])("reconstructs both versions, including repeated and blank lines", (a,b) => {
    const output=sourceWindowDiff("src/example.ts",{start_line:121,lines:a},{start_line:241,lines:b});
    const body=output.split("\n").slice(3);
    expect(body.filter(line => line[0] !== "+").map(line => line.slice(1))).toEqual(a);
    expect(body.filter(line => line[0] !== "-").map(line => line.slice(1))).toEqual(b);
    expect(output).toContain(`@@ -${a.length ? 121 : 0},${a.length} +${b.length ? 241 : 0},${b.length} @@`);
  });
  it("rejects oversized windows rather than silently implying full coverage", () => {
    expect(() => sourceWindowDiff("large.py",{start_line:1,lines:Array(121).fill("x")},{start_line:1,lines:[]})).toThrow("at most 120");
  });
});
