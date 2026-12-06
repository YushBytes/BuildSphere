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
  /** Global route, or a project sub-route (resolved against the current project). */
  href?: string;
  projectPath?: string;
  description: string;
}

export const GLOBAL_NAV: NavItem[] = [
  { label: "Dashboard", icon: LayoutDashboard, href: "/", description: "What is running and what needs attention" },
  { label: "Projects", icon: FolderGit2, href: "/projects", description: "All projects in this workspace" },
  { label: "Approvals", icon: CheckCheck, href: "/approvals", description: "Decisions waiting for you" },
  { label: "Activity", icon: Activity, href: "/activity", description: "Audit history" },
  { label: "Readiness", icon: Gauge, href: "/readiness", description: "Production readiness of this deployment" },
  { label: "Settings", icon: Settings, href: "/settings", description: "Workspace, identity and capabilities" },
];

export const PROJECT_NAV: NavItem[] = [
  { label: "Intelligence", icon: Brain, projectPath: "intelligence", description: "Idea to Engineering Brief" },
  { label: "Project Intelligence", icon: FolderGit2, projectPath: "repository", description: "Repository analysis" },
  { label: "Project X-Ray", icon: Network, projectPath: "xray", description: "Evidence-backed project graph" },
  { label: "Workflows", icon: Workflow, projectPath: "workflows", description: "Boom runs and tasks" },
  { label: "Agents", icon: Bot, projectPath: "agents", description: "Agent executions" },
  { label: "Sandbox", icon: SquareTerminal, projectPath: "sandbox", description: "Isolated executions" },
  { label: "Quality", icon: ShieldCheck, projectPath: "quality", description: "Quality Guardian runs" },
  { label: "Recovery", icon: Wrench, projectPath: "recovery", description: "Recovery cases" },
  { label: "Delivery", icon: GitPullRequestArrow, projectPath: "delivery", description: "Delivery cases" },
  { label: "Releases", icon: PackageCheck, projectPath: "releases", description: "Release artifacts" },
  { label: "Deployments", icon: Rocket, projectPath: "deployments", description: "Environments and deployments" },
  { label: "Artifacts", icon: Boxes, projectPath: "artifacts", description: "Stored artifacts" },
  { label: "Bench", icon: FlaskConical, projectPath: "bench", description: "BuildSphere Bench evaluations" },
];

export const SECTION_LABELS: Record<string, string> = Object.fromEntries(
  [...PROJECT_NAV.map((n) => [n.projectPath ?? "", n.label]), ["activity", "Activity"], ["settings", "Settings"], ["readiness", "Readiness"], ["compare", "Compare"], ["new", "New"]],
);
