// Feed this script to node inside the production image. No host ports, API or provider are required.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { readdirSync } from "node:fs";

assert.notEqual(process.getuid(), 0, "The production image must run without root");
assert(!readdirSync(".").some(name => name.startsWith(".env")), "Environment files must not ship in the image");
const sentinel="container-runtime-check-not-a-secret";
const server=spawn(process.execPath,["server.js"],{env:{...process.env,HOSTNAME:"127.0.0.1",PORT:"3000",BUILDSPHERE_AUTH_MODE:"none",BUILDSPHERE_ALLOW_DEV_IDENTITY:"false",BUILDSPHERE_API_URL:"http://127.0.0.1:9",BUILDSPHERE_API_KEY:sentinel},stdio:["ignore","inherit","inherit"]});
const base="http://127.0.0.1:3000";
try {
 let ready=false;
 for(let attempt=0;attempt<60;attempt++){
  try{const response=await fetch(base+"/api/session",{signal:AbortSignal.timeout(1000)});if(response.ok){ready=true;break;}}catch{}
  await new Promise(resolve=>setTimeout(resolve,250));
 }
 assert(ready,"Standalone server did not start");
 const session=await (await fetch(base+"/api/session")).json();
 assert.equal(session.mode,"none");assert.equal(session.userId,null);assert.equal(session.development,false);
 const page=await fetch(base+"/onboarding");assert.equal(page.status,200);
 assert.equal(page.headers.get("x-frame-options"),"DENY");
 assert.equal(page.headers.get("x-content-type-options"),"nosniff");
 const html=await page.text();assert(!html.includes(sentinel));
 const assets=[...new Set([...html.matchAll(/(?:src|href)="(\/_next\/static\/[^"?]+)(?:\?[^\"]*)?"/g)].map(match=>match[1]))];
 assert(assets.length>0,"Static browser assets must be included");
 for(const asset of assets){const response=await fetch(base+asset);assert.equal(response.status,200,asset);assert(!(await response.text()).includes(sentinel),"Runtime API key reached a browser asset");}
 const font=await fetch(base+"/fonts/manrope/Manrope-Variable.ttf");assert.equal(font.status,200);
 assert.equal(createHash("sha256").update(Buffer.from(await font.arrayBuffer())).digest("hex"),"3ae11c49db0455a3cc33e37d380f20fdb8c7f8b41dc07625c177e3d87a9d6ae6");
 for(const file of ["/fonts/manrope/OFL.txt"]){assert.equal((await fetch(base+file)).status,200);}
 console.log(JSON.stringify({non_root:true,environment_files_absent:true,production_identity_refused:true,security_headers:true,static_assets:assets.length,self_hosted_font_hash:true,runtime_key_not_in_browser_assets:true}));
} finally {
 server.kill("SIGTERM");
 await new Promise(resolve=>{server.once("exit",resolve);setTimeout(()=>{server.kill("SIGKILL");resolve();},3000).unref();});
}
