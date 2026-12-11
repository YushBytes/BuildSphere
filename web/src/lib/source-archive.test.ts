import {File as NodeFile} from "node:buffer";
import {expect,it,vi} from "vitest";
import {folderSelection,packageFolder} from "./source-archive";
import {peekAcquisitionDraft,setAcquisitionDraft,takeAcquisitionDraft} from "./api/acquisition";

function selected(path:string,content="123456789"){
 const file=new NodeFile([content],path.split("/").at(-1)!) as unknown as File;
 Object.defineProperty(file,"webkitRelativePath",{value:path});return file;
}

it("writes a real UTF-8 ZIP with matching local and central CRC and source bytes",async()=>{
 vi.stubGlobal("File",NodeFile);
 try{
  const archive=await packageFolder([selected("project/café.ts")],10000,10);
  const bytes=new Uint8Array(await archive.arrayBuffer()),view=new DataView(bytes.buffer);
  expect(view.getUint32(0,true)).toBe(0x04034b50);
  expect(view.getUint16(6,true)).toBe(0x800);
  expect(view.getUint32(14,true)).toBe(0xcbf43926);
  const nameLength=view.getUint16(26,true),offset=30+nameLength+9;
  expect(new TextDecoder().decode(bytes.slice(30,30+nameLength))).toBe("project/café.ts");
  expect(new TextDecoder().decode(bytes.slice(30+nameLength,offset))).toBe("123456789");
  expect(view.getUint32(offset,true)).toBe(0x02014b50);
  expect(view.getUint32(offset+16,true)).toBe(0xcbf43926);
  expect(view.getUint32(bytes.length-22,true)).toBe(0x06054b50);
  expect(view.getUint16(bytes.length-12,true)).toBe(1);
 }finally{vi.unstubAllGlobals();}
});

it("filters dependency directories before reading and refuses traversal or excess source",async()=>{
 const safe=selected("project/main.ts"),dependency=selected("project/node_modules/package/index.js");
 expect(folderSelection([safe,dependency])).toMatchObject({selected:[safe],excluded:1,bytes:9});
 const read=vi.spyOn(safe,"arrayBuffer");
 await expect(packageFolder([safe],1,10)).rejects.toThrow(/limit/);expect(read).not.toHaveBeenCalled();
 await expect(packageFolder([selected("../outside.ts")],10000,10)).rejects.toThrow(/unsafe/);
 await expect(packageFolder([safe,safe],10000,1)).rejects.toThrow(/limit/);
});

it("keeps source handoff in memory and isolates it by user, project and lifetime",()=>{
 vi.useFakeTimers();
 try{
  setAcquisitionDraft("alice","project","github","https://github.com/owner/repo");
  expect(peekAcquisitionDraft("mallory","project")).toBeNull();
  expect(peekAcquisitionDraft("alice","other")).toBeNull();
  expect(takeAcquisitionDraft("alice","project")?.text).toBe("https://github.com/owner/repo");
  expect(takeAcquisitionDraft("alice","project")).toBeNull();
  setAcquisitionDraft("alice","project","api","x");vi.advanceTimersByTime(60001);
  expect(takeAcquisitionDraft("alice","project")).toBeNull();
 }finally{vi.useRealTimers();}
});
