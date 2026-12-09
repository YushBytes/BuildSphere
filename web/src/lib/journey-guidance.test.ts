import {expect,it} from "vitest";
import {suggestedJourneyStage} from "./journey-guidance";
const blank={analysis:false,idea:false,requirements:false,architecture:false,quality:false};

it("guides imported-code projects to exploration without requiring a new idea",() => {
  expect(suggestedJourneyStage({...blank,analysis:true})).toBe("Visualize");
  expect(suggestedJourneyStage({...blank,objective:"understand",analysis:true,idea:true,quality:true,gate:"FAIL"})).toBe("Visualize");
  expect(suggestedJourneyStage({...blank,objective:"build"})).toBe("Plan");
});
it("branches quality and new-build journeys from recorded evidence",() => {
  expect(suggestedJourneyStage({...blank,objective:"improve",analysis:true})).toBe("Test");
  expect(suggestedJourneyStage({...blank,objective:"improve",analysis:true,quality:true})).toBe("Improve");
  expect(suggestedJourneyStage({...blank,objective:"build",idea:true,requirements:true})).toBe("Design");
  expect(suggestedJourneyStage({...blank,objective:"build",idea:true,requirements:true,architecture:true,analysis:true,quality:true,gate:"PASS"})).toBe("Prepare for delivery");
});
