import {
  Activity, BarChart3, Bot, Camera, ClipboardCheck, FileStack, FlaskConical, LayoutDashboard, LayoutTemplate, Network, Plug,
  ScrollText, Search, ShieldAlert, Workflow, type LucideIcon,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  description: string;
  permission?: string;
}

export const NAV_GROUPS: { title: string; items: NavItem[] }[] = [
  {
    title: "Overview",
    items: [
      { href: "/", label: "Dashboard", icon: LayoutDashboard, description: "KPIs, pipeline and review queue" },
      { href: "/analytics", label: "Analytics", icon: BarChart3, description: "Volume, spend, risk trends and processing times" },
      { href: "/graph", label: "Knowledge graph", icon: Network, description: "Documents, companies and people, linked" },
    ],
  },
  {
    title: "Workspace",
    items: [
      { href: "/documents", label: "Documents", icon: FileStack, description: "Ingest, OCR, review and manage documents" },
      { href: "/scan", label: "Scan", icon: Camera, description: "Capture pages with your phone camera" },
      { href: "/chat", label: "AI Chat", icon: Bot, description: "Ask questions with cited answers" },
      { href: "/search", label: "Search", icon: Search, description: "Hybrid semantic + keyword search" },
    ],
  },
  {
    title: "Intelligence",
    items: [
      { href: "/approvals", label: "Approvals", icon: ClipboardCheck, description: "Multi-step reviews with due dates" },
      { href: "/risk", label: "Risk & Compliance", icon: ShieldAlert, description: "Findings, regulations and PII exposure" },
      { href: "/workflows", label: "Workflows", icon: Workflow, description: "Automation rules and n8n integration" },
    ],
  },
  {
    title: "Admin",
    items: [
      { href: "/integrations", label: "Integrations", icon: Plug, description: "Slack, Teams, connectors, API keys, exports", permission: "integrations:manage" },
      { href: "/document-types", label: "Document types", icon: LayoutTemplate, description: "Custom types and their fields — no code" },
      { href: "/evaluation", label: "Evaluation", icon: FlaskConical, description: "Ragas + DeepEval RAG quality", permission: "eval:run" },
      { href: "/audit", label: "Audit log", icon: ScrollText, description: "Who did what, when", permission: "audit:read" },
      { href: "/system", label: "System health", icon: Activity, description: "Service status and consoles" },
    ],
  },
];

export const NAV_ITEMS = NAV_GROUPS.flatMap((g) => g.items);

export function navFor(pathname: string): NavItem | undefined {
  return NAV_ITEMS.filter((n) => (n.href === "/" ? pathname === "/" : pathname.startsWith(n.href))).sort(
    (a, b) => b.href.length - a.href.length,
  )[0];
}
