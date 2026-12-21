import {
  Activity,
  Bot,
  Boxes,
  Brain,
  CheckCheck,
  FlaskConical,
  FolderGit2,
  Gauge,
  GitPullRequestArrow,
  Compass,
  LayoutDashboard,
  type LucideIcon,
  Network,
  PackageCheck,
  Rocket,
  Settings,
  ShieldCheck,
  SquareTerminal,
  Workflow,
  Wrench,
} from "lucide-react";

export interface NavItem {
  label: string;
  icon: LucideIcon;
  group?: string;
  /** Global route, or a project sub-route (resolved against the current project). */
  href?: string;
  projectPath?: string;
  description: string;
}

export const GLOBAL_NAV: NavItem[] = [
  { label: "Home", icon: LayoutDashboard, group: "Workspace", href: "/", description: "Ask about a project or choose a task" },
  { label: "Dashboard", icon: Gauge, group: "Workspace", href: "/overview", description: "What is running and what needs attention" },
  { label: "Projects", icon: FolderGit2, group: "Workspace", href: "/projects", description: "All projects in this workspace" },
  { label: "Approvals", icon: CheckCheck, group: "Workspace", href: "/approvals", description: "Decisions waiting for you" },
  { label: "Activity", icon: Activity, group: "Workspace", href: "/activity", description: "Audit history" },
  { label: "Readiness", icon: Gauge, group: "Platform", href: "/readiness", description: "Production readiness of this deployment" },
  { label: "Settings", icon: Settings, group: "Platform", href: "/settings", description: "Workspace, identity and capabilities" },
];

export const PROJECT_NAV: NavItem[] = [
  { label: "Understand Source", icon: Network, group: "Understand", projectPath: "understand", description: "Source evidence and the Intelligence Observatory" },
  { label: "Learn my project", icon: Brain, group: "Understand", projectPath: "learn", description: "Explore source, practise explanations and review progress" },
  { label: "Explore code", icon: SquareTerminal, group: "Understand", projectPath: "code", description: "Read source and inspect symbols" },
  { label: "Intelligence", icon: Brain, group: "Understand", projectPath: "intelligence", description: "Idea to Engineering Brief" },
  { label: "Source & versions", icon: FolderGit2, group: "Understand", projectPath: "repository", description: "Import source and inspect repository analysis" },
  { label: "Project X-Ray", icon: Network, group: "Understand", projectPath: "xray", description: "Evidence-backed project graph" },
  { label: "Workflows", icon: Workflow, group: "Build", projectPath: "workflows", description: "Boom runs and tasks" },
  { label: "Agents", icon: Bot, group: "Build", projectPath: "agents", description: "Agent executions" },
  { label: "Sandbox", icon: SquareTerminal, group: "Build", projectPath: "sandbox", description: "Isolated executions" },
  { label: "Deployment Preview", icon: Rocket, group: "Build", projectPath: "preview", description: "Run a private preview of an imported source version" },
  { label: "Insights", icon: Network, group: "Verify", projectPath: "insights", description: "Evidence maps, prioritized findings and reviewed next actions" },
  { label: "Evolution", icon: GitPullRequestArrow, group: "Verify", projectPath: "evolution", description: "Version timeline, structural changes and verification evidence" },
  { label: "Quality", icon: ShieldCheck, group: "Verify", projectPath: "quality", description: "Quality Guardian runs" },
  { label: "AI User Testing", icon: Bot, group: "Verify", projectPath: "user-testing", description: "Simulated personas and measured browser journeys" },
  { label: "Backend Testing", icon: Bot, group: "Verify", projectPath: "backend-testing", description: "Measured API workflows and contract evidence" },
  { label: "Recovery", icon: Wrench, group: "Verify", projectPath: "recovery", description: "Recovery cases" },
  { label: "Delivery", icon: GitPullRequestArrow, group: "Deliver", projectPath: "delivery", description: "Delivery cases" },
  { label: "Secrets", icon: ShieldCheck, group: "Deliver", projectPath: "secrets", description: "Write-only project secret lifecycle" },
  { label: "Releases", icon: PackageCheck, group: "Deliver", projectPath: "releases", description: "Release artifacts" },
  { label: "Deployments", icon: Rocket, group: "Deliver", projectPath: "deployments", description: "Environments and deployments" },
  { label: "Artifacts", icon: Boxes, group: "Deliver", projectPath: "artifacts", description: "Stored artifacts" },
  { label: "Bench", icon: FlaskConical, group: "Platform", projectPath: "bench", description: "BuildSphere Bench evaluations" },
  { label: "Project activity", icon: Activity, group: "Platform", projectPath: "activity", description: "Project audit history" },
];

export const PROJECT_OBJECTIVES = [
  { label: "Understand", icon: Compass, routes: ["repository", "understand", "xray", "code", "learn", "intelligence"] },
  { label: "Run & test", icon: FlaskConical, routes: ["preview", "user-testing", "backend-testing", "workflows", "agents", "sandbox"] },
  { label: "Improve", icon: GitPullRequestArrow, routes: ["insights", "evolution", "quality", "recovery"] },
  { label: "Release & operate", icon: PackageCheck, routes: ["delivery", "releases", "deployments", "artifacts", "secrets", "bench", "activity"] },
];

export const SECTION_LABELS: Record<string, string> = Object.fromEntries(
  [...PROJECT_NAV.map((n) => [n.projectPath ?? "", n.label]), ["activity", "Activity"], ["settings", "Settings"], ["readiness", "Readiness"], ["compare", "Compare"], ["new", "New"]],
);
