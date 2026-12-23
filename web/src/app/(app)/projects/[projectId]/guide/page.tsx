import { FocusedUnderstanding } from "@/components/focused/understand";

export default async function Guide({params}:{params:Promise<{projectId:string}>}) {
  const {projectId}=await params;
  return <FocusedUnderstanding projectId={projectId}/>;
}
