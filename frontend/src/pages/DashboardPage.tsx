import { Link } from "react-router-dom";
import { ArrowRight, Database, Layers, ShieldCheck } from "lucide-react";

import type { BackendStatusSnapshot } from "@/components/BackendStatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

interface DashboardPageProps {
  statusSnapshot: BackendStatusSnapshot;
}

const pillars = [
  {
    title: "Evidence-Based Competency",
    description:
      "Verifiable student skill profiles backed by repository metadata, assessments, and explicit review workflows.",
    icon: ShieldCheck,
    milestone: "Planned: M2–M4",
  },
  {
    title: "Skill-Gap & Learning Paths",
    description:
      "Deterministic competency gap calculations against target roles with structured milestone tracking.",
    icon: Layers,
    milestone: "Planned: M5–M6",
  },
  {
    title: "Auditable Campus Hiring",
    description:
      "Versioned eligibility rules, consent-gated recruiter discovery, and multi-tenant institutional isolation.",
    icon: Database,
    milestone: "Planned: M7–M8",
  },
];

export function DashboardPage({ statusSnapshot }: DashboardPageProps) {
  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <Badge variant="secondary" className="mb-2">
            Foundation Ready
          </Badge>
          <h1 className="text-2xl font-semibold tracking-tight">
            PlaceME Platform Shell
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Agentic Placement Intelligence Platform — Phase 1 runnable scaffold.
          </p>
        </div>

        <Button asChild variant="outline">
          <Link to="/status">
            Inspect System Health
            <ArrowRight className="h-4 w-4" />
          </Link>
        </Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Environment Connectivity</CardTitle>
          <CardDescription>
            Live status verified against FastAPI readiness and PostgreSQL 16.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
            <div className="rounded-md border p-3.5 bg-background">
              <p className="text-xs text-muted-foreground">API Readiness</p>
              <p className="font-medium mt-1 capitalize">
                {statusSnapshot.state}
              </p>
            </div>
            <div className="rounded-md border p-3.5 bg-background">
              <p className="text-xs text-muted-foreground">PostgreSQL Check</p>
              <p className="font-medium mt-1">
                {statusSnapshot.payload?.checks.database ?? "unavailable"}
              </p>
            </div>
            <div className="rounded-md border p-3.5 bg-background">
              <p className="text-xs text-muted-foreground">Environment</p>
              <p className="font-medium mt-1">
                {statusSnapshot.payload?.environment ?? "unknown"}
              </p>
            </div>
          </div>
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {pillars.map((pillar) => {
          const Icon = pillar.icon;
          return (
            <Card key={pillar.title}>
              <CardHeader>
                <div className="flex items-center justify-between gap-2 mb-1">
                  <Icon className="h-5 w-5 text-primary" />
                  <Badge variant="outline">{pillar.milestone}</Badge>
                </div>
                <CardTitle>{pillar.title}</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm text-muted-foreground leading-relaxed">
                  {pillar.description}
                </p>
              </CardContent>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
