/** Package explicitly chosen browser files as ZIP/STORED. No server filesystem path is accepted. */
const excluded=new Set([".git","node_modules",".next","dist","build","target","vendor",".venv","venv","__pycache__",".cache"]);
const crcTable=Uint32Array.from({length:256},(_,n)=>{let value=n;for(let bit=0;bit<8;bit++)value=value&1?0xedb88320^(value>>>1):value>>>1;return value>>>0;});
function crc(bytes:Uint8Array){let value=0xffffffff;for(const byte of bytes)value=crcTable[(value^byte)&255]!^(value>>>8);return (value^0xffffffff)>>>0;}
export function folderSelection(files:File[]){const selected=files.filter(file=>!(file.webkitRelativePath||file.name).split("/").slice(0,-1).some(part=>excluded.has(part)));return {selected,excluded:files.length-selected.length,bytes:selected.reduce((sum,file)=>sum+file.size,0)};}
export async function packageFolder(files:File[],maxBytes:number,maxFiles:number):Promise<File>{
 const selection=folderSelection(files),chosen=selection.selected;
 if(!chosen.length)throw new Error("Choose a folder containing supported source files.");
 if(chosen.length>maxFiles||selection.bytes>maxBytes)throw new Error("The selected folder exceeds this installation's file or upload limit. Use a smaller explicitly selected folder or a compressed archive.");
 const encoder=new TextEncoder(),parts:Uint8Array<ArrayBuffer>[]=[],central:Uint8Array<ArrayBuffer>[]=[];let offset=0;
 for(const file of chosen){const path=file.webkitRelativePath||file.name;if(path.length>500||path.split("/").some(part=>part==="..")||path.startsWith("/")||/[\\\u0000-\u001f]/.test(path))throw new Error("The selected source contains an unsafe relative path.");
  const name=encoder.encode(path),data=new Uint8Array(await file.arrayBuffer()),checksum=crc(data),header=new Uint8Array(30+name.length),view=new DataView(header.buffer);
  view.setUint32(0,0x04034b50,true);view.setUint16(4,20,true);view.setUint16(6,0x800,true);view.setUint16(12,33,true);view.setUint32(14,checksum,true);view.setUint32(18,data.length,true);view.setUint32(22,data.length,true);view.setUint16(26,name.length,true);header.set(name,30);parts.push(header,data);
  const entry=new Uint8Array(46+name.length),index=new DataView(entry.buffer);index.setUint32(0,0x02014b50,true);index.setUint16(4,20,true);index.setUint16(6,20,true);index.setUint16(8,0x800,true);index.setUint16(14,33,true);index.setUint32(16,checksum,true);index.setUint32(20,data.length,true);index.setUint32(24,data.length,true);index.setUint16(28,name.length,true);index.setUint32(42,offset,true);entry.set(name,46);central.push(entry);offset+=header.length+data.length;
 }
 const size=central.reduce((sum,item)=>sum+item.length,0),end=new Uint8Array(22),view=new DataView(end.buffer);view.setUint32(0,0x06054b50,true);view.setUint16(8,chosen.length,true);view.setUint16(10,chosen.length,true);view.setUint32(12,size,true);view.setUint32(16,offset,true);
 if(offset+size+22>maxBytes)throw new Error("The packaged folder exceeds the upload limit. Choose a smaller folder or a compressed archive.");
 return new File([...parts,...central,end],"selected-source.zip",{type:"application/zip"});
}
