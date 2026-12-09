export function suggestedJourneyStage(facts:{objective?:string|null;analysis:boolean;idea:boolean;requirements:boolean;architecture:boolean;quality:boolean;gate?:string|null}) {
  const objective=facts.objective || (facts.idea ? "build" : "understand");
  if(objective === "understand") return facts.analysis ? "Visualize" : "Understand";
  if(objective === "improve") return !facts.analysis ? "Understand" : !facts.quality ? "Test" : "Improve";
  if(!facts.idea || !facts.requirements) return "Plan";
  if(!facts.architecture) return "Design";
  if(!facts.analysis) return "Build";
  if(!facts.quality) return "Test";
  return facts.gate === "PASS" ? "Prepare for delivery" : "Improve";
}
