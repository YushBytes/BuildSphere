"use client";

import { useState } from "react";
import { UnderstandingExperience } from "@/components/understanding/experience";
import { LegacyLearningPage } from "@/components/understanding/legacy-learning";
import { Button } from "@/components/ui/primitives";

export default function LearningPage() {
  const [legacy, setLegacy] = useState(false);
  return <>
    <UnderstandingExperience learning />
    <section aria-label="Earlier learning tools" className="mt-6 border-t border-border pt-4">
      <Button aria-expanded={legacy} onClick={() => setLegacy(value => !value)}>Earlier learning and presentation tools</Button>
      {legacy && <LegacyLearningPage />}
    </section>
  </>;
}
