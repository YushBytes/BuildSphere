import { API_BASE } from "./client";
import type { CopilotTurn } from "./types";
import { parseEventStream } from "./sse";

type Snapshot=Pick<CopilotTurn,"id"|"answer"|"status">;
const statuses=new Set(["pending","complete","failed","cancelled"]);

/** A slower history fetch must not roll a streamed response back to an earlier pending snapshot. */
export function mergeCopilotHistory(remote:CopilotTurn[],cached:CopilotTurn[] = []) {
  const previous=new Map(cached.map(turn => [turn.id,turn]));
  return remote.map(turn => {
    const prior=previous.get(turn.id);
    if(turn.status === "pending" && prior) {
      if(prior.status !== "pending") return prior;
      if((prior.answer?.length ?? 0)>(turn.answer?.length ?? 0)) return {...turn,answer:prior.answer};
    }
    return turn;
  });
}

/** Private cumulative snapshots. Reconnection never repeats provider work or appends duplicate text. */
export function subscribeCopilotTurn(projectId:string,turnId:string,onUpdate:(turn:Snapshot) => void,onEnd:() => void,onError:() => void) {
  const controller=new AbortController();
  const follow=async () => {
    for(let attempt=0;attempt<12 && !controller.signal.aborted;attempt++) {
      try {
        const response=await fetch(`${API_BASE}/v1/projects/${projectId}/copilot/turns/${turnId}/events`,{
          headers:{Accept:"text/event-stream"},signal:controller.signal,cache:"no-store",
        });
        if(!response.ok || !response.body) {onError();return;}
        const reader=response.body.getReader(),decoder=new TextDecoder();
        let buffer="";
        try {
          for(;;) {
            const {value,done}=await reader.read();
            if(done) break;
            buffer+=decoder.decode(value,{stream:true});
            if(buffer.length>262144) throw new Error("Stream frame exceeded its bound");
            const cut=buffer.lastIndexOf("\n\n");
            if(cut<0) continue;
            const complete=buffer.slice(0,cut);buffer=buffer.slice(cut+2);
            for(const event of parseEventStream(complete)) {
              if(event.type === "STREAM_END") {onEnd();return;}
              const data=event.data;
              if(event.type === "TURN" && data.id === turnId && typeof data.status === "string" && statuses.has(data.status)
                && (data.answer === null || (typeof data.answer === "string" && data.answer.length<=24000))) {
                onUpdate({id:turnId,status:data.status as CopilotTurn["status"],answer:data.answer as string|null});
              }
            }
          }
        } finally {await reader.cancel().catch(() => undefined);reader.releaseLock();}
      } catch {if(controller.signal.aborted) return;}
      if(!controller.signal.aborted) await new Promise<void>(resolve => {
        const done=() => {clearTimeout(timer);controller.signal.removeEventListener("abort",done);resolve();};
        const timer=setTimeout(done,1000);
        controller.signal.addEventListener("abort",done,{once:true});
      });
    }
    if(!controller.signal.aborted) onError();
  };
  void follow();
  return () => controller.abort();
}
