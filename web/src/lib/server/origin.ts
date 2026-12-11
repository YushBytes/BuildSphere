import "server-only";

/** Explicit external origin supports HTTPS termination without trusting forwarded host input. */
export function applicationOrigin(request:Request):string {
  const configured=process.env.BUILDSPHERE_PUBLIC_ORIGIN;
  if(!configured) return new URL(request.url).origin;
  const url=new URL(configured);
  if(url.username||url.password||url.pathname!=="/"||url.search||url.hash||
      (url.protocol!=="https:" && !(process.env.NODE_ENV!=="production" && url.protocol==="http:" && ["localhost","127.0.0.1"].includes(url.hostname)))) {
    throw new Error("Invalid public application origin.");
  }
  return url.origin;
}

export function applicationUrl(request:Request,path:string):URL {
  return new URL(path,applicationOrigin(request));
}

/** Cookie-authenticated browser writes must originate from this application. */
export function sameOrigin(request:Request):boolean {
  return request.headers.get("origin") === applicationOrigin(request);
}
