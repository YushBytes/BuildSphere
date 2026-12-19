"use client";

import { useState } from "react";

export type LabStep = {title:string;action:string;role:string;name:string;value:string;assertion:string;expected:string};
export type EditablePlan = {persona:string;task:string;steps:LabStep[]};

export function PlanEditor({plan,busy,onSave,onCancel}:{plan:EditablePlan;busy:boolean;onSave:(value:EditablePlan)=>void;onCancel:()=>void}) {
  const [value,setValue] = useState(plan);
  function updateStep(index:number, changes:Partial<LabStep>) {
    setValue(previous=>({...previous,steps:previous.steps.map((step,position)=>position===index?{...step,...changes}:step)}));
  }
  return <form onSubmit={event=>{event.preventDefault();onSave(value);}}>
    <label>Simulated persona<textarea value={value.persona} minLength={24} maxLength={240} required onChange={event=>setValue(previous=>({...previous,persona:event.target.value}))}/></label>
    <label>Application task<textarea value={value.task} minLength={8} maxLength={320} required onChange={event=>setValue(previous=>({...previous,task:event.target.value}))}/></label>
    {value.steps.map((step,index)=><fieldset key={index}>
      <legend>Step {index+1}</legend>
      <label>Step title<input value={step.title} minLength={3} maxLength={100} required onChange={event=>updateStep(index,{title:event.target.value})}/></label>
      <label>Action<select value={step.action} onChange={event=>updateStep(index,{action:event.target.value,
        ...(event.target.value==="press" && !['Enter','Tab','Escape','Space'].includes(step.value) ? {value:"Enter"} : {})})}>
        <option value="assert">Observe and assert</option><option value="click">Click or tap</option><option value="fill">Fill a field</option><option value="press">Press a key</option>
      </select></label>
      <label>Control role<select value={step.role} onChange={event=>updateStep(index,{role:event.target.value})}>
        <option value="button">Button</option><option value="link">Link</option><option value="textbox">Text field</option><option value="checkbox">Checkbox</option><option value="heading">Heading</option>
      </select></label>
      <label>Exact accessible name<input value={step.name} maxLength={120} onChange={event=>updateStep(index,{name:event.target.value})}/></label>
      {step.action==="fill" && <label>Disposable input<input value={step.value} maxLength={200} required onChange={event=>updateStep(index,{value:event.target.value})}/></label>}
      {step.action==="press" && <label>Key<select value={step.value||"Enter"} onChange={event=>updateStep(index,{value:event.target.value})}>
        {['Enter','Tab','Escape','Space'].map(key=><option key={key}>{key}</option>)}</select></label>}
      <label>Deterministic assertion<select value={step.assertion} onChange={event=>updateStep(index,{assertion:event.target.value})}>
        <option value="text_visible">Text is visible</option><option value="path_equals">Path equals</option><option value="control_visible">Control is visible</option>
      </select></label>
      <label>Expected result<input value={step.expected} maxLength={160} required onChange={event=>updateStep(index,{expected:event.target.value})}/></label>
      <button type="button" disabled={busy||value.steps.length===1} onClick={()=>setValue(previous=>({...previous,steps:previous.steps.filter((_,position)=>position!==index)}))}>Remove step</button>
    </fieldset>)}
    <button type="button" disabled={busy||value.steps.length>=8} onClick={()=>setValue(previous=>({...previous,steps:[...previous.steps,{title:"Check application",action:"assert",role:"heading",name:"",value:"",assertion:"text_visible",expected:""}]}))}>Add step</button>
    <button disabled={busy}>Save reviewed plan</button><button type="button" disabled={busy} onClick={onCancel}>Cancel editing</button>
  </form>;
}
