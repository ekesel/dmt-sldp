"use client";
import React, { useEffect, useState, use, useRef } from "react";
import { Card } from "@dmt/ui";
import {
  User,
  TrendingUp,
  ArrowLeft,
  Code,
  CheckCircle2,
  AlertCircle,
  Clock,
  Briefcase,
  Activity,
  ShieldCheck,
  LineChart as ChartIcon,
  Cpu,
  ChevronDown,
  Sparkles,
  HelpCircle,
  Download,
} from "lucide-react";
import * as XLSX from "xlsx";
import { developers, Developer } from "@dmt/api";
import { useRouter } from "next/navigation";
import { TrendingChart } from "../../../../components/charts/TrendingChart";
import { SprintSelector } from "../../../../components/SprintSelector";
import { HelpSidebar } from "../../../../components/HelpSidebar";

function getWorkloadStatusBadge(status?: string | null) {
  if (!status) return null;
  const s = status.toLowerCase();
  if (s === 'overloaded') {
    return { label: status, className: 'bg-destructive/10 text-destructive border-destructive/20' };
  }
  if (s === 'balanced') {
    return { label: status, className: 'bg-green-500/10 text-green-500 border-green-500/20' };
  }
  // AI GENERATED CODE START
  // No allocation on the project in the selected sprint and no items: neutral, not a load problem.
  if (s === 'not allocated') {
    return { label: status, className: 'bg-muted text-muted-foreground border-border' };
  }
  // AI GENERATED CODE END
  return { label: status, className: 'bg-warning/10 text-warning border-warning/20' };
}

export default function DeveloperDetailsPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id: developerEmail } = use(params);
  const router = useRouter();
  const [developer, setDeveloper] = useState<Developer | null>(null);
  const [metrics, setMetrics] = useState<any[]>([]);
  const [comparison, setComparison] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("all");
  const [selectedSprintId, setSelectedSprintId] = useState<number | null>(null);
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);

  const [isHelpOpen, setIsHelpOpen] = useState(false);
  const [activeHelpId, setActiveHelpId] = useState<string | null>(null);

  const handleHelpClick = (id: string) => {
    setActiveHelpId(id);
    setIsHelpOpen(true);
  };

  const buildRows = () =>
    metrics.map((m: any) => ({
      "Project Name": m.project_names ? m.project_names.join(", ") : (m.project_name || ""),
      "Sprint Name": m.sprint_name ?? "",
      "Sprint End Date": m.sprint_end_date ?? "",
      "Story Points": m.story_points_completed ?? 0,
      "Items Completed": m.items_completed ?? 0,
      "Commits": m.commits_count ?? 0,
      "PRs Authored": m.prs_authored ?? 0,
      "PRs Merged": m.prs_merged ?? 0,
      "PRs Reviewed": m.prs_reviewed ?? 0,
      "Avg Review Time (hrs)": m.avg_review_time_hours ?? "",
      "Defects Attributed": m.defects_attributed ?? 0,
      "Coverage %": m.coverage_avg_percent ?? "",
      "DMT Compliance %": m.dmt_compliance_rate ?? 0,
      "AI Usage % (Custom)": m.ai_usage_percent ?? 0,
      "Objective AI % (PR)": m.code_ai_usage_percent ?? 0,
    }));

  const fileName = (ext: string) => {
    const name = (developer?.developer_name || developerEmail).replace(/\s+/g, "_");
    return `${name}_metrics.${ext}`;
  };

  const exportCSV = () => {
    const rows = buildRows();
    if (!rows.length) return;
    const headers = Object.keys(rows[0]);
    const csv = [
      headers.join(","),
      ...rows.map((r) =>
        headers.map((h) => {
          const v = String((r as any)[h]).replace(/"/g, '""');
          return v.includes(",") || v.includes('"') || v.includes("\n") ? `"${v}"` : v;
        }).join(",")
      ),
    ].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = fileName("csv");
    a.click();
    URL.revokeObjectURL(url);
  };

  const exportExcel = () => {
    const rows = buildRows();
    if (!rows.length) return;
    const ws = XLSX.utils.json_to_sheet(rows);
    const colWidths = Object.keys(rows[0]).map((h) => ({ wch: Math.max(h.length, 14) }));
    ws["!cols"] = colWidths;
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, "Metrics");
    XLSX.writeFile(wb, fileName("xlsx"));
  };
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(e.target as Node)
      ) {
        setDropdownOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  useEffect(() => {
    let isCurrent = true;

    const fetchData = async () => {
      setLoading(true);
      try {
        // Fetch dev list to find this specific developer's meta (like project list)
        const devList = await developers.list();
        const currentDev = devList.find(
          (d) => d.id === decodeURIComponent(developerEmail),
        );
        if (!isCurrent) return;
        setDeveloper(currentDev || null);

        // Fetch metrics (limit 10 for trends) & comparison
        const normalizedProjectId = selectedProjectId === "all" ? null : selectedProjectId;
        const [metricsData, comparisonData] = await Promise.all([
          developers.getMetrics(
            developerEmail,
            normalizedProjectId,
            selectedSprintId,
          ),
          developers.getComparison(
            developerEmail,
            normalizedProjectId,
            selectedSprintId,
          ),
        ]);

        if (!isCurrent) return;
        setMetrics(metricsData || []);
        setComparison(comparisonData);
      } catch (error) {
        if (isCurrent) {
          console.error("Failed to fetch developer details", error);
        }
      } finally {
        if (isCurrent) {
          setLoading(false);
        }
      }
    };

    fetchData();

    return () => {
      isCurrent = false;
    };
  }, [developerEmail, selectedProjectId, selectedSprintId]);

  if (loading && !developer) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <div className="flex flex-col items-center gap-4">
          <div className="w-12 h-12 border-4 border-primary/20 border-t-primary rounded-full animate-spin" />
          <p className="text-muted-foreground font-medium animate-pulse">
            Loading developer performance data...
          </p>
        </div>
      </div>
    );
  }

  if (!developer && !loading) {
    return <div className="p-8 text-foreground">Developer not found.</div>;
  }

  const latestMetrics =
    metrics.find((m: any) => m.is_selected) || metrics[0] || {};
  // The combined current snapshot is useful for the KPI cards, but it is not a
  // sprint trend point. Keep the five most recent sprint rows for the charts.
  const trendMetrics = metrics
    .filter((metric: any) => metric.sprint_name !== "All Projects (Current)")
    .slice(0, 5);

  return (
    <div className="relative min-h-full bg-background p-2.5 sm:p-6 lg:p-8 pb-16 sm:pb-20 selection:bg-primary/30 overflow-x-hidden w-full" aria-busy={loading}>
      {loading && developer && (
        <div className="absolute inset-0 z-40 flex items-start justify-center bg-background/70 pt-24 backdrop-blur-sm" role="status" aria-live="polite">
          <div className="flex items-center gap-3 rounded-xl border border-border bg-card px-5 py-3 shadow-lg">
            <div className="h-6 w-6 animate-spin rounded-full border-4 border-primary/20 border-t-primary" />
            <span className="text-sm font-medium text-muted-foreground">Updating developer performance data...</span>
          </div>
        </div>
      )}
      <div className="max-w-7xl mx-auto space-y-5 sm:space-y-10 lg:space-y-12 text-foreground w-full">
        <header className="space-y-4 sm:space-y-6">
          <button
            onClick={() => router.back()}
            className="group inline-flex items-center gap-1.5 sm:gap-2 text-muted-foreground hover:text-foreground transition-all text-xs sm:text-sm font-bold bg-accent px-3 sm:px-4 py-1.5 sm:py-2 rounded-full border border-border hover:border-border/80 cursor-pointer"
          >
            <ArrowLeft
              size={14}
              className="group-hover:-translate-x-1 transition-transform"
            />
            Back to Team
          </button>

          <div className="flex flex-col items-start justify-between gap-5 py-2 sm:gap-8 sm:py-4 xl:flex-row">
            <div className="flex w-full min-w-0 flex-1 items-start gap-3 sm:gap-6 lg:gap-8">
              <div className="relative group shrink-0">
                <div className="absolute -inset-1 bg-gradient-to-tr from-primary to-blue-600 rounded-2xl sm:rounded-3xl blur opacity-25 group-hover:opacity-50 transition duration-1000 group-hover:duration-200"></div>
                <div className="relative flex h-12 w-12 items-center justify-center rounded-2xl border border-border bg-card text-lg font-black text-primary sm:h-20 sm:w-20 sm:rounded-3xl sm:text-3xl md:h-24 md:w-24 md:text-4xl">
                  {(developer?.developer_name as string)?.charAt(0)}
                </div>
              </div>
              <div className="min-w-0 flex-1">
                <h1 className="break-words text-lg font-black leading-tight tracking-tight text-foreground sm:text-3xl md:text-4xl">
                  {developer?.developer_name}
                </h1>
                <div className="mt-1 flex items-center gap-2 sm:mt-2">
                  <span className="break-all text-xs font-bold text-muted-foreground sm:text-base md:text-lg">
                    {developer?.developer_email}
                  </span>
                </div>
              </div>
            </div>

            <div className="flex w-full min-w-0 flex-col gap-2 xl:w-xl xl:shrink-0">
              <label className="ml-1 text-xs font-black uppercase tracking-widest text-muted-foreground">
                Current Context
              </label>
              <div
                className={
                  selectedProjectId === "all"
                    ? "grid w-full grid-cols-1 gap-3"
                    : "grid w-full grid-cols-1 items-stretch gap-3 sm:grid-cols-2"
                }
              >
                <div className="relative min-w-0" ref={dropdownRef}>
                  <button
                    onClick={() => setDropdownOpen((o) => !o)}
                    className="flex h-full min-h-14 w-full cursor-pointer items-center gap-2 rounded-2xl border border-border bg-card p-2 pr-3 text-left shadow-none transition-all duration-300 hover:border-primary/40"
                  >
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-primary/20 bg-primary/10 text-primary sm:h-10 sm:w-10">
                      <Briefcase size={16} className="sm:h-5 sm:w-5" />
                    </div>
                    <div className="flex min-w-0 flex-1 flex-col text-left">
                      <span className="mb-1 text-xs font-black uppercase leading-none tracking-widest text-muted-foreground">
                        Project
                      </span>
                      <span className="flex flex-wrap items-center gap-1.5 break-words text-xs font-bold leading-snug text-foreground sm:text-sm">
                        {selectedProjectId === "all"
                          ? "All Projects Combined"
                          : (() => {
                              const proj = developer?.projects?.find(
                                (p) => String(p.id) === selectedProjectId,
                              );
                              return proj ? (
                                <>
                                  <span className={`break-words ${proj.active === false ? "text-gray-400 dark:text-gray-500" : ""}`}>
                                    {proj.name}
                                  </span>
                                  {proj.active && (
                                    <span className="shrink-0 rounded-md bg-[var(--color-green)]/10 px-1.5 py-0.5 text-xs font-bold uppercase tracking-wider text-[var(--color-green)]">
                                      Active
                                    </span>
                                  )}
                                </>
                              ) : (
                                "Project"
                              );
                            })()}
                      </span>
                    </div>
                    <ChevronDown
                      size={16}
                      className={`shrink-0 text-muted-foreground transition-transform duration-300 ${dropdownOpen ? "rotate-180" : ""}`}
                    />
                  </button>

                  {dropdownOpen && (
                    <div className="absolute left-0 z-50 mt-2 w-full overflow-hidden rounded-xl border border-border bg-popover/95 shadow-xl backdrop-blur-xl animate-in fade-in slide-in-from-top-2 duration-200 sm:rounded-2xl">
                      <div className="p-1.5 space-y-0.5 max-h-64 overflow-y-auto">
                        {[
                          { id: "all", name: "All Projects Combined" },
                          ...(developer?.projects ?? []),
                        ].map((p) => {
                          const isSelected = String(p.id) === selectedProjectId;
                          const isInactive = 'active' in p && p.active === false;
                          return (
                            <button
                              key={p.id}
                              onClick={() => {
                                setSelectedProjectId(String(p.id));
                                setSelectedSprintId(null);
                                setDropdownOpen(false);
                              }}
                              className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-left transition-all duration-200 group ${
                                isSelected
                                  ? isInactive
                                    ? "bg-primary/15 text-gray-400 dark:text-gray-500"
                                    : "bg-primary/15 text-primary-foreground"
                                  : isInactive
                                    ? "text-gray-400 dark:text-gray-500 hover:bg-accent/40 hover:text-gray-400"
                                    : "text-muted-foreground hover:bg-accent hover:text-accent-foreground"
                              }`}
                            >
                              <div
                                className={`w-1.5 h-1.5 rounded-full shrink-0 transition-all duration-200 ${
                                  isSelected
                                    ? isInactive
                                      ? "bg-gray-400 dark:bg-gray-500"
                                      : "bg-primary shadow-[0_0_6px_var(--color-primary)]"
                                    : isInactive
                                      ? "bg-gray-300 dark:bg-gray-600"
                                      : "bg-muted group-hover:bg-muted-foreground"
                                }`}
                              />
                              <span className="font-semibold text-sm flex items-center gap-2 overflow-hidden">
                                <span className={`truncate ${isInactive ? "text-gray-400 dark:text-gray-500" : ""}`}>
                                  {p.name}
                                </span>
                                {'active' in p && p.active && (
                                  <span className="px-1.5 py-0.5 rounded-md bg-[var(--color-green)]/10 text-[var(--color-green)] text-[10px] font-bold uppercase tracking-wider shrink-0">
                                    Active
                                  </span>
                                )}
                              </span>
                              {isSelected && (
                                <span className={`ml-auto shrink-0 ${isInactive ? "text-gray-400 dark:text-gray-500" : "text-primary"}`}>
                                  <CheckCircle2 size={14} />
                                </span>
                              )}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
                {selectedProjectId !== "all" && (
                  <div className="h-full min-w-0">
                    <SprintSelector
                      projectId={parseInt(selectedProjectId)}
                      selectedSprintId={selectedSprintId}
                      onSelect={setSelectedSprintId}
                      className="h-full min-h-14 w-full rounded-2xl sm:w-full sm:rounded-2xl"
                      wrapperClassName="h-full w-full sm:w-full"
                      popoverAlign="left"
                    />
                  </div>
                )}
              </div>
            </div>
          </div>
        </header>

        {/* KPI Cards */}
        <div className="grid grid-cols-1 items-stretch gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3 lg:gap-6 xl:grid-cols-5">
          <Card className="p-3.5 sm:p-5 lg:p-6 bg-card border-border hover:border-primary/10 transition-all duration-500 group relative flex h-full min-w-0 flex-col overflow-hidden rounded-xl sm:rounded-2xl">
            <div className="pointer-events-none absolute -right-4 -top-4 z-0 text-primary/5 transition-colors group-hover:text-primary/5">
              <TrendingUp size={120} strokeWidth={3} />
            </div>
            <div className="relative z-10 mb-3 flex items-start justify-between gap-2 sm:mb-4">
              <div className="flex min-w-0 items-start gap-2 text-primary">
                <div className="w-8 h-8 sm:w-10 sm:h-10 rounded-xl bg-primary/10 flex items-center justify-center border border-primary/20 shrink-0">
                  <TrendingUp size={16} className="sm:w-5 sm:h-5" />
                </div>
                <span className="min-w-0 break-words text-xs font-black uppercase leading-tight tracking-wide text-muted-foreground">
                  Velocity
                </span>
              </div>
              <button
                onClick={(e) => { e.stopPropagation(); handleHelpClick('velocity'); }}
                className="shrink-0 cursor-pointer p-1 text-muted-foreground/50 transition-colors hover:text-primary focus:outline-none"
                title="Learn more about this metric"
              >
                <HelpCircle size={15} />
              </button>
            </div>
            <div className="relative z-10">
              <div className="break-words text-2xl font-black leading-none sm:text-3xl">
                {latestMetrics.story_points_completed || 0}
              </div>
              <p className="mt-2 break-words text-xs font-semibold uppercase leading-snug tracking-wide text-muted-foreground">
                {selectedProjectId === "all"
                  ? "Points across active sprints"
                  : `Points in ${comparison?.sprint_name || "latest sprint"}`}
              </p>
            </div>
          </Card>

          <Card className="p-3.5 sm:p-5 lg:p-6 bg-card border-border hover:border-blue-400/10 transition-all duration-500 group relative flex h-full min-w-0 flex-col overflow-hidden rounded-xl sm:rounded-2xl">
            <div className="pointer-events-none absolute -right-4 -top-4 z-0 text-blue-400/5 transition-colors group-hover:text-blue-400/5">
              <Sparkles size={120} strokeWidth={3} />
            </div>
            <div className="relative z-10 mb-3 flex items-start justify-between gap-2 sm:mb-4">
              <div className="flex min-w-0 items-start gap-2 text-blue-400">
                <div className="w-8 h-8 sm:w-10 sm:h-10 rounded-xl bg-blue-400/10 flex items-center justify-center border border-blue-400/20 shrink-0">
                  <Sparkles size={16} className="sm:w-5 sm:h-5" />
                </div>
                <span className="min-w-0 break-words text-xs font-black uppercase leading-tight tracking-wide text-muted-foreground">
                  AI Usage
                </span>
              </div>
              <button
                onClick={(e) => { e.stopPropagation(); handleHelpClick('ai_usage'); }}
                className="shrink-0 cursor-pointer p-1 text-muted-foreground/50 transition-colors hover:text-primary focus:outline-none"
                title="Learn more about this metric"
              >
                <HelpCircle size={15} />
              </button>
            </div>
            <div className="relative z-10">
              <div className="break-words text-2xl font-black leading-none sm:text-3xl">
                {latestMetrics.ai_usage_percent?.toFixed(0) || 0}
                <span className="text-lg sm:text-xl text-blue-500/50 -ml-1">%</span>
              </div>
              <p className="mt-2 break-words text-xs font-semibold uppercase leading-snug tracking-wide text-muted-foreground">
                {selectedProjectId === "all"
                  ? "Average across active sprints"
                  : `Average in ${comparison?.sprint_name || "latest sprint"}`}
              </p>
            </div>
          </Card>

          <Card className="p-3.5 sm:p-5 lg:p-6 bg-card border-border hover:border-warning/10 transition-all duration-500 group relative flex h-full min-w-0 flex-col overflow-hidden rounded-xl sm:rounded-2xl">
            <div className="pointer-events-none absolute -right-4 -top-4 z-0 text-warning/5 transition-colors group-hover:text-warning/5">
              <ShieldCheck size={120} strokeWidth={3} />
            </div>
            <div className="relative z-10 mb-3 flex items-start justify-between gap-2 sm:mb-4">
              <div className="flex min-w-0 items-start gap-2 text-warning">
                <div className="w-8 h-8 sm:w-10 sm:h-10 rounded-xl bg-warning/10 flex items-center justify-center border border-warning/20 shrink-0">
                  <CheckCircle2 size={16} className="sm:w-5 sm:h-5" />
                </div>
                <span className="min-w-0 break-words text-xs font-black uppercase leading-tight tracking-wide text-muted-foreground">
                  Compliance
                </span>
              </div>
              <button
                onClick={(e) => { e.stopPropagation(); handleHelpClick('compliance'); }}
                className="shrink-0 cursor-pointer p-1 text-muted-foreground/50 transition-colors hover:text-primary focus:outline-none"
                title="Learn more about this metric"
              >
                <HelpCircle size={15} />
              </button>
            </div>
            <div className="relative z-10">
              <div className="break-words text-2xl font-black leading-none sm:text-3xl">
                {latestMetrics.dmt_compliance_rate?.toFixed(0) || 0}
                <span className="text-lg sm:text-xl text-warning/50 -ml-1">%</span>
              </div>
              <p className="mt-2 break-words text-xs font-semibold uppercase leading-snug tracking-wide text-muted-foreground">
                Standard adherence score
              </p>
            </div>
          </Card>

          <Card className="p-3.5 sm:p-5 lg:p-6 bg-card border-border hover:border-destructive/10 transition-all duration-500 group relative flex h-full min-w-0 flex-col overflow-hidden rounded-xl sm:rounded-2xl">
            <div className="pointer-events-none absolute -right-4 -top-4 z-0 text-destructive/5 transition-colors group-hover:text-destructive/5">
              <AlertCircle size={120} strokeWidth={3} />
            </div>
            <div className="relative z-10 mb-3 flex items-start justify-between gap-2 sm:mb-4">
              <div className="flex min-w-0 items-start gap-2 text-destructive">
                <div className="w-8 h-8 sm:w-10 sm:h-10 rounded-xl bg-destructive/10 flex items-center justify-center border border-destructive/20 shrink-0">
                  <AlertCircle size={16} className="sm:w-5 sm:h-5" />
                </div>
                <span className="min-w-0 break-words text-xs font-black uppercase leading-tight tracking-wide text-muted-foreground">
                  Bugs
                </span>
              </div>
              <button
                onClick={(e) => { e.stopPropagation(); handleHelpClick('quality_gap'); }}
                className="shrink-0 cursor-pointer p-1 text-muted-foreground/50 transition-colors hover:text-primary focus:outline-none"
                title="Learn more about this metric"
              >
                <HelpCircle size={15} />
              </button>
            </div>
            <div className="relative z-10">
              <div className="break-words text-2xl font-black leading-none sm:text-3xl">
                {latestMetrics.defects_attributed || 0}
              </div>
              <p className="mt-2 break-words text-xs font-semibold uppercase leading-snug tracking-wide text-muted-foreground">
                {selectedProjectId === "all"
                  ? "Bugs across active sprints"
                  : `Bugs in ${comparison?.sprint_name || "current sprint"}`}
              </p>
            </div>
          </Card>

          <Card className="p-3.5 sm:p-5 lg:p-6 bg-card border-border hover:border-emerald-500/10 transition-all duration-500 group relative flex h-full min-w-0 flex-col overflow-hidden rounded-xl sm:rounded-2xl">
            <div className="pointer-events-none absolute -right-4 -top-4 z-0 text-emerald-500/5 transition-colors group-hover:text-emerald-500/5">
              <Briefcase size={120} strokeWidth={3} />
            </div>
            <div className="relative z-10 mb-3 flex items-start justify-between gap-2 sm:mb-4">
              <div className="flex min-w-0 items-start gap-2 text-emerald-500">
                <div className="w-8 h-8 sm:w-10 sm:h-10 rounded-xl bg-emerald-500/10 flex items-center justify-center border border-emerald-500/20 shrink-0">
                  <Briefcase size={16} className="sm:w-5 sm:h-5" />
                </div>
                <span className="min-w-0 break-words text-xs font-black uppercase leading-tight tracking-wide text-muted-foreground">
                  Workload
                </span>
              </div>
              <button
                onClick={(e) => { e.stopPropagation(); handleHelpClick('workload'); }}
                className="shrink-0 cursor-pointer p-1 text-muted-foreground/50 transition-colors hover:text-primary focus:outline-none"
                title="Learn more about this metric"
              >
                <HelpCircle size={15} />
              </button>
            </div>
            <div className="relative z-10">
              <div className="flex flex-wrap items-center gap-2">
                <div className="break-words text-2xl font-black leading-none sm:text-3xl">
                  {latestMetrics.workload?.total ?? 0}
                </div>
                {latestMetrics.workload?.status && (
                  <span className={`shrink-0 rounded-full border px-2 py-0.5 text-xs font-bold uppercase tracking-wide ${getWorkloadStatusBadge(latestMetrics.workload.status)?.className || ""}`}>
                    {latestMetrics.workload.status}
                  </span>
                )}
              </div>
              <p className="mt-2 break-words text-xs font-semibold uppercase leading-snug tracking-wide text-muted-foreground">
                {selectedProjectId === "all"
                  ? "Items across active sprints"
                  : `Assigned in ${comparison?.sprint_name || "current sprint"}`}
              </p>
              {/* AI GENERATED CODE START */}
              {/* != null: the API sends null ideal range when the developer was not allocated that sprint */}
              {latestMetrics.workload?.ideal_min != null && latestMetrics.workload?.ideal_max != null && (
                <p className="mt-1 break-words text-xs font-semibold leading-snug text-foreground">
                  Ideal: {latestMetrics.workload.ideal_min}–{latestMetrics.workload.ideal_max}
                </p>
              )}
              {latestMetrics.workload?.allocation_warning && (
                <p className="mt-1 flex items-start gap-1 break-words text-xs font-medium leading-snug text-warning">
                  <AlertCircle className="mt-0.5 h-3 w-3 shrink-0" />
                  <span>{latestMetrics.workload.allocation_warning}</span>
                </p>
              )}
              {/* AI GENERATED CODE END */}
            </div>
          </Card>
        </div>

        {/* Performance Trends Section */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 sm:gap-8 w-full max-w-full">
          <div className="lg:col-span-2 space-y-5 sm:space-y-8 min-w-0 w-full max-w-full">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <h2 className="text-base sm:text-2xl font-black flex items-center gap-2 sm:gap-4 flex-wrap">
                <Activity className="text-primary shrink-0 w-5 h-5 sm:w-6 sm:h-6" />
                <span>Performance Trends</span>
                <span className="px-2.5 sm:px-3 py-0.5 sm:py-1 bg-accent text-accent-foreground text-[10px] font-black uppercase rounded-full border border-border shrink-0">
                  Last {trendMetrics.length} Sprints
                </span>
              </h2>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5 sm:gap-6 pb-2 sm:pb-4 min-w-0 w-full">
              <Card className="p-3 sm:p-5 lg:p-6 bg-card border-border relative group rounded-xl sm:rounded-2xl min-w-0 overflow-hidden">
                <div className="flex justify-between items-start mb-2.5 sm:mb-5">
                  <div>
                    <h3 className="text-[10px] sm:text-xs font-black uppercase tracking-widest text-muted-foreground">
                      Velocity History
                    </h3>
                    <p className="text-sm sm:text-lg font-bold">Story Points</p>
                  </div>
                  <TrendingUp size={16} className="text-primary shrink-0" />
                </div>
                <TrendingChart
                  data={trendMetrics}
                  dataKey="story_points_completed"
                  color="#0ea5e9"
                  type="area"
                  label="Story Points"
                />
              </Card>

              <Card className="p-3 sm:p-5 lg:p-6 bg-card border-border relative group rounded-xl sm:rounded-2xl min-w-0 overflow-hidden">
                <div className="flex justify-between items-start mb-2.5 sm:mb-5">
                  <div>
                    <h3 className="text-[10px] sm:text-xs font-black uppercase tracking-widest text-muted-foreground">
                      Compliance Trend
                    </h3>
                    <p className="text-sm sm:text-lg font-bold">DMT Score %</p>
                  </div>
                  <ShieldCheck size={16} className="text-warning shrink-0" />
                </div>
                <TrendingChart
                  data={trendMetrics}
                  dataKey="dmt_compliance_rate"
                  color="#facc15"
                  type="line"
                  valueSuffix="%"
                  label="Compliance"
                />
              </Card>
            </div>

            <div className="flex items-center justify-between pt-1 sm:pt-4 flex-wrap gap-2">
              <h2 className="text-base sm:text-2xl font-black flex items-center gap-2 sm:gap-4">
                <Clock className="text-primary shrink-0 w-5 h-5 sm:w-6 sm:h-6" />
                <span>Sprint History</span>
              </h2>
              <div className="flex items-center gap-1.5 sm:gap-2">
                <button
                  onClick={exportCSV}
                  className="flex items-center gap-1 px-2.5 sm:px-3 py-1.5 rounded-xl border border-border bg-card hover:bg-accent text-[10px] sm:text-xs font-bold uppercase tracking-wider text-muted-foreground hover:text-foreground transition-all cursor-pointer"
                >
                  <Download size={12} />
                  CSV
                </button>
                <button
                  onClick={exportExcel}
                  className="flex items-center gap-1 px-2.5 sm:px-3 py-1.5 rounded-xl border border-emerald-500/30 bg-emerald-500/10 hover:bg-emerald-500/20 text-[10px] sm:text-xs font-bold uppercase tracking-wider text-emerald-500 hover:text-emerald-400 transition-all cursor-pointer"
                >
                  <Download size={12} />
                  Excel
                </button>
              </div>
            </div>
            <Card className="bg-card border-border overflow-hidden rounded-xl sm:rounded-3xl w-full max-w-full">
              <div className="overflow-x-auto chart-scrollbar w-full">
                <table className="w-full text-left whitespace-nowrap text-xs sm:text-sm">
                  <thead className="bg-muted text-[10px] sm:text-xs uppercase font-black tracking-widest text-muted-foreground">
                    <tr>
                      <th className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">Project</th>
                      <th className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">Sprint</th>
                      <th className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">Points</th>
                      <th className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">AI Usage (Obj)</th>
                      <th className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">Custom AI Usage</th>
                      <th className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">PRs Merged</th>
                      <th className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">Reviews</th>
                      <th className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 text-right">DMT Compliance</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border font-medium">
                    {metrics.length === 0 ? (
                      <tr>
                        <td colSpan={8} className="px-4 py-8 text-center text-muted-foreground text-xs sm:text-sm italic">
                          No sprint data found for the selected context.
                        </td>
                      </tr>
                    ) : (
                      metrics.map((m, idx) => (
                        <tr
                          key={idx}
                          className="hover:bg-muted/40 transition-colors group"
                        >
                          <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 font-semibold text-muted-foreground">
                            {m.project_names ? m.project_names.join(", ") : (m.project_name || "-")}
                          </td>
                          <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 font-bold group-hover:text-primary transition-colors">
                            {m.sprint_name}
                          </td>
                          <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">{m.story_points_completed}</td>
                          <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">
                            <span className="text-blue-400 font-bold">
                              {m.code_ai_usage_percent?.toFixed(1) || 0}%
                            </span>
                          </td>
                          <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">
                            <span className="text-blue-400 font-bold">
                              {m.ai_usage_percent?.toFixed(0) || 0}%
                            </span>
                          </td>
                          <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">{m.prs_merged}</td>
                          <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 text-muted-foreground">
                            {m.prs_reviewed || 0}
                          </td>
                          <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 text-right font-black text-primary">
                            <div className="flex items-center justify-end gap-2">
                              {m.dmt_compliance_rate?.toFixed(0)}%
                            </div>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </Card>
          </div>

          <div className="space-y-5 sm:space-y-8 min-w-0 w-full max-w-full">
            <h2 className="text-base sm:text-2xl font-black flex items-center gap-2 sm:gap-4 flex-wrap">
              <div className="flex items-center gap-2 sm:gap-3">
                <ChartIcon className="text-primary shrink-0 w-5 h-5 sm:w-6 sm:h-6" />
                <span>Benchmarks</span>
              </div>
              {comparison?.sprint_name && (
                <span className="px-2.5 sm:px-3 py-0.5 sm:py-1 bg-accent text-accent-foreground text-[10px] font-black uppercase rounded-full border border-border tracking-wider shrink-0">
                  {comparison.sprint_name}
                </span>
              )}
            </h2>
            <Card className="p-3.5 sm:p-6 lg:p-8 bg-gradient-to-br from-card to-card/50 border-border space-y-5 sm:space-y-8 rounded-xl sm:rounded-3xl shadow-none relative overflow-hidden">
              <div className="pointer-events-none absolute top-0 right-0 w-32 h-32 bg-primary/10 blur-[60px]" />

              <div className="space-y-2.5 sm:space-y-4">
                <div className="flex justify-between text-xs font-black uppercase tracking-wider mb-1 text-muted-foreground flex-wrap gap-1">
                  <div className="flex items-center gap-1.5 sm:gap-2">
                    <span className="text-[11px] sm:text-xs">Relative Velocity</span>
                    <button
                      onClick={(e) => { e.stopPropagation(); handleHelpClick('relative_velocity'); }}
                      className="text-muted-foreground/50 hover:text-primary transition-colors focus:outline-none cursor-pointer p-0.5"
                      title="Learn more about this metric"
                    >
                      <HelpCircle size={13} />
                    </button>
                  </div>
                  <span className="text-foreground font-bold text-[11px] sm:text-xs shrink-0">
                    {comparison?.velocity?.you || 0} /{" "}
                    {comparison?.velocity?.team_avg?.toFixed(1) || 0} pts
                  </span>
                </div>
                <div className="h-2.5 sm:h-3 w-full bg-muted rounded-full overflow-hidden p-0.5 border border-border">
                  <div
                    className="h-full bg-gradient-to-r from-blue-600 to-primary rounded-full shadow-[0_0_15px_var(--color-primary)]"
                    style={{
                      width: `${Math.min(100, comparison?.velocity?.team_avg > 0 ? ((comparison?.velocity?.you || 0) / comparison.velocity.team_avg) * 100 : 0)}%`,
                    }}
                  />
                </div>
                <p className="text-[10px] text-muted-foreground font-bold uppercase tracking-wider break-words">
                  Your output vs project average
                </p>
              </div>

              <div className="space-y-2.5 sm:space-y-4">
                <div className="flex justify-between text-xs font-black uppercase tracking-wider mb-1 text-muted-foreground flex-wrap gap-1">
                  <div className="flex items-center gap-1.5 sm:gap-2">
                    <span className="text-[11px] sm:text-xs">DMT Standards</span>
                    <button
                      onClick={(e) => { e.stopPropagation(); handleHelpClick('dmt_standards_benchmark'); }}
                      className="text-muted-foreground/50 hover:text-primary transition-colors focus:outline-none cursor-pointer p-0.5"
                      title="Learn more about this metric"
                    >
                      <HelpCircle size={13} />
                    </button>
                  </div>
                  <span className="text-foreground font-bold text-[11px] sm:text-xs shrink-0">
                    {comparison?.compliance?.you?.toFixed(1) || 0}% /{" "}
                    {comparison?.compliance?.team_avg?.toFixed(1) || 0}%
                  </span>
                </div>
                <div className="h-2.5 sm:h-3 w-full bg-muted rounded-full overflow-hidden p-0.5 border border-border">
                  <div
                    className="h-full bg-gradient-to-r from-yellow-600 to-warning rounded-full shadow-[0_0_15px_var(--color-warning)]"
                    style={{ width: `${comparison?.compliance?.you || 0}%` }}
                  />
                </div>
                <p className="text-[10px] text-muted-foreground font-bold uppercase tracking-wider break-words">
                  Standards adherence benchmark
                </p>
              </div>

              <div className="p-3 sm:p-4 bg-muted/50 rounded-xl sm:rounded-2xl border border-border">
                <p className="text-xs text-muted-foreground italic leading-relaxed break-words">
                  &ldquo;Your compliance is{" "}
                  <span className="text-primary font-bold">
                    {comparison?.compliance?.you >
                      comparison?.compliance?.team_avg
                      ? "above"
                      : "below"}
                  </span>{" "}
                  average. Maintain strong DMT signoffs to improve overall
                  project governance.&rdquo;
                </p>
              </div>
            </Card>

            <Card className="p-3.5 sm:p-6 lg:p-8 bg-blue-600/10 border-blue-500/20 rounded-xl sm:rounded-3xl">
              <h3 className="text-sm sm:text-lg font-black flex items-center gap-2 mb-3 sm:mb-4">
                <Activity className="text-blue-400" size={16} />
                Sprint Snapshot
              </h3>
              <div className="space-y-2 sm:space-y-3">
                {[
                  { label: "PRs Merged", value: latestMetrics.prs_merged ?? 0 },
                  {
                    label: "PRs Reviewed",
                    value: latestMetrics.prs_reviewed ?? 0,
                  },
                  { label: "Commits", value: latestMetrics.commits_count ?? 0 },
                  {
                    label: "Items Completed",
                    value: latestMetrics.items_completed ?? 0,
                  },
                  {
                    label: "Defects",
                    value: latestMetrics.defects_attributed ?? 0,
                  },
                ].map(({ label, value }) => (
                  <div
                    key={label}
                    className="flex items-center justify-between text-xs sm:text-sm gap-2"
                  >
                    <span className="text-muted-foreground font-medium truncate">
                      {label}
                    </span>
                    <span className="text-foreground font-black shrink-0">{value}</span>
                  </div>
                ))}
              </div>
            </Card>

            {latestMetrics.workload && (
              <Card className="p-3.5 sm:p-6 lg:p-8 bg-blue-600/10 border-blue-500/20 rounded-xl sm:rounded-3xl">
                <div className="flex items-center justify-between mb-3 sm:mb-4">
                  <h3 className="text-sm sm:text-lg font-black flex items-center gap-2">
                    <Briefcase className="text-blue-400" size={16} />
                    Workload
                  </h3>
                  <button
                    onClick={(e) => { e.stopPropagation(); handleHelpClick('workload'); }}
                    className="text-muted-foreground/50 hover:text-primary transition-colors focus:outline-none cursor-pointer p-0.5"
                    title="Learn more about this metric"
                  >
                    <HelpCircle size={14} />
                  </button>
                </div>
                <div className="space-y-2 sm:space-y-3">
                  {[
                    { label: "Total", value: latestMetrics.workload.total ?? 0 },
                    { label: "Completed", value: latestMetrics.workload.completed ?? 0 },
                    { label: "In Progress", value: latestMetrics.workload.in_progress ?? 0 },
                    { label: "To Do", value: latestMetrics.workload.todo ?? 0 },
                  ].map(({ label, value }) => (
                    <div
                      key={label}
                      className="flex items-center justify-between text-xs sm:text-sm gap-2"
                    >
                      <span className="text-muted-foreground font-medium truncate">
                        {label}
                      </span>
                      <span className="text-foreground font-black shrink-0">{value}</span>
                    </div>
                  ))}
                  {latestMetrics.workload.status && (
                    <div className="flex items-center justify-between text-xs sm:text-sm pt-2.5 sm:pt-3 mt-2.5 sm:mt-3 border-t border-border/50 gap-2">
                      <span className="text-muted-foreground font-medium truncate">
                        Status
                      </span>
                      <span className={`text-[10px] sm:text-xs px-2 py-0.5 rounded-full font-semibold border shrink-0 ${getWorkloadStatusBadge(latestMetrics.workload.status)?.className || ""}`}>
                        {latestMetrics.workload.status}
                      </span>
                    </div>
                  )}
                  {/* AI GENERATED CODE START */}
                  {latestMetrics.workload.ideal_min != null && latestMetrics.workload.ideal_max != null && (
                  /* AI GENERATED CODE END */
                    <div className="flex flex-wrap items-center justify-between text-xs sm:text-sm gap-1 pt-1">
                      <span className="text-muted-foreground font-medium text-[11px] sm:text-xs">
                        Target Range
                      </span>
                      <span className="text-foreground font-semibold text-[10px] sm:text-xs shrink-0">
                        Ideal: {latestMetrics.workload.ideal_min}–{latestMetrics.workload.ideal_max} items
                      </span>
                    </div>
                  )}
                  {/* AI GENERATED CODE START */}
                  {latestMetrics.workload.allocation_warning && (
                    <div className="flex items-start gap-1 pt-1 text-xs font-medium text-warning">
                      <AlertCircle className="mt-0.5 h-3 w-3 shrink-0" />
                      <span className="break-words">{latestMetrics.workload.allocation_warning}</span>
                    </div>
                  )}
                  {/* AI GENERATED CODE END */}
                </div>
              </Card>
            )}
          </div>
        </div>
      </div>

      <HelpSidebar
        isOpen={isHelpOpen}
        onClose={() => setIsHelpOpen(false)}
        activeTermId={activeHelpId}
      />
    </div>
  );
}
