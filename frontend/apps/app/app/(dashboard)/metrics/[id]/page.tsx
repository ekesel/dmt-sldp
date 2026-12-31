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
  Timer,
  X,
} from "lucide-react";
import * as XLSX from "xlsx";
import {
  developers,
  Developer,
  DeveloperEffortResponse,
  DeveloperEffortTask,
} from "@dmt/api";
import { useRouter } from "next/navigation";
import { TrendingChart } from "../../../../components/charts/TrendingChart";
import { SprintSelector } from "../../../../components/SprintSelector";
import type { Sprint } from "../../../../components/SprintSelector";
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
  const [trends, setTrends] = useState<{ projects: { id: number; name: string }[]; points: any[] }>({ projects: [], points: [] });
  const [effort, setEffort] = useState<DeveloperEffortResponse | null>(null);
  const [effortError, setEffortError] = useState<string | null>(null);
  const [effortSprintName, setEffortSprintName] = useState<string | null>(null);
  const [effortContextLabel, setEffortContextLabel] = useState<string | null>(null);
  const [effortLoading, setEffortLoading] = useState(false);
  const [isEffortModalOpen, setIsEffortModalOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("all");
  const [selectedSprintIds, setSelectedSprintIds] = useState<number[]>([]);
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [expandedProjectKeys, setExpandedProjectKeys] = useState<Record<string, boolean>>({});
  const dropdownRef = useRef<HTMLDivElement>(null);

  const toggleProjectExpanded = (projectKey: string) => {
    setExpandedProjectKeys((prev) => ({
      ...prev,
      [projectKey]: !prev[projectKey],
    }));
  };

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
      "DMT Compliance %": m.dmt_compliance_rate ?? "-",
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
    setIsEffortModalOpen(false);
    setExpandedProjectKeys({});

    const fetchData = async () => {
      setLoading(true);
      setEffortError(null);
      setEffortLoading(true);

      try {
        const normalizedProjectId = selectedProjectId === "all" ? null : selectedProjectId;
        const sprintSelection = normalizedProjectId === null ? undefined : (selectedSprintIds.length ? selectedSprintIds : 'all');

        const [devListResult, metricsResult, comparisonResult, trendsResult, effortResult] = await Promise.allSettled([
          developers.list(),
          developers.getMetrics(
            developerEmail,
            normalizedProjectId,
            sprintSelection,
          ),
          developers.getComparison(
            developerEmail,
            normalizedProjectId,
            sprintSelection,
          ),
          developers.getTrends(developerEmail, normalizedProjectId, sprintSelection),
          developers.getEffort(developerEmail, normalizedProjectId, sprintSelection),
        ]);

        if (!isCurrent) return;

        // Apply developer, metrics, and comparison together so initial load never
        // switches to the loaded-shell overlay while KPI metrics are still empty.
        if (devListResult.status === "fulfilled") {
          const currentDev = devListResult.value.find(
            (d) => d.id === decodeURIComponent(developerEmail),
          );
          setDeveloper(currentDev || null);
        } else {
          console.error("Failed to fetch developer list", devListResult.reason);
        }

        if (metricsResult.status === "fulfilled") {
          setMetrics(metricsResult.value || []);
        } else {
          console.error("Failed to fetch developer metrics", metricsResult.reason);
        }

        let resolvedComparisonName: string | null = null;
        if (comparisonResult.status === "fulfilled") {
          const compVal = comparisonResult.value && Object.keys(comparisonResult.value).length ? comparisonResult.value : null;
          setComparison(compVal);
          if (typeof compVal?.sprint_name === "string") {
            resolvedComparisonName = compVal.sprint_name;
          }
        } else {
          console.error("Failed to fetch developer comparison", comparisonResult.reason);
        }

        if (trendsResult.status === "fulfilled") {
          setTrends(trendsResult.value || { projects: [], points: [] });
        } else {
          console.error("Failed to fetch developer trends", trendsResult.reason);
          setTrends({ projects: [], points: [] });
        }

        let resolvedSprintName: string | null = null;
        let resolvedContextLabel: string | null = null;
        if (normalizedProjectId !== null && selectedSprintIds.length === 1) {
          resolvedSprintName = resolvedComparisonName;
          if (!resolvedSprintName && metricsResult.status === "fulfilled") {
            const selectedMetric = (metricsResult.value || []).find(
              (m: { is_selected?: boolean; sprint_name?: string }) => m.is_selected,
            );
            if (selectedMetric?.sprint_name) {
              resolvedSprintName = selectedMetric.sprint_name;
            }
          }
          if (resolvedSprintName) {
            resolvedContextLabel = `In ${resolvedSprintName}`;
          }
        } else if (normalizedProjectId !== null && selectedSprintIds.length > 1) {
          if (resolvedComparisonName) {
            resolvedSprintName = resolvedComparisonName;
          } else {
            resolvedSprintName = `${selectedSprintIds.length} Sprints Selected`;
          }
          resolvedContextLabel = `Across ${selectedSprintIds.length} sprints`;
        } else if (normalizedProjectId !== null) {
          resolvedSprintName = "All Sprints";
          resolvedContextLabel = "Last 5 sprints";
        } else {
          resolvedSprintName = "All Projects";
          resolvedContextLabel = "Last 5 sprints";
        }
        setEffortSprintName(resolvedSprintName);
        setEffortContextLabel(resolvedContextLabel);

        if (effortResult.status === "fulfilled") {
          const effortPayload = effortResult.value as DeveloperEffortResponse | null;
          if (effortPayload && typeof effortPayload.error === "string" && effortPayload.error.trim()) {
            setEffortError(formatSafeEffortError(effortPayload.error));
            setEffort(null);
          } else {
            setEffort(effortPayload || null);
            setEffortError(null);
          }
        } else {
          setEffortError(formatSafeEffortError(effortResult.reason));
          setEffort(null);
        }

        setLoading(false);
        setEffortLoading(false);
      } catch (error) {
        if (isCurrent) {
          console.error("Failed to fetch developer details", error);
          setLoading(false);
          setEffortLoading(false);
        }
      }
    };

    fetchData();

    return () => {
      isCurrent = false;
    };
  }, [developerEmail, selectedProjectId, selectedSprintIds]);

  if (loading && !developer) {
    return (
      <div
        className="min-h-screen bg-background flex items-center justify-center"
        role="status"
        aria-live="polite"
      >
        <DeveloperMetricsLoader />
      </div>
    );
  }

  if (!developer && !loading) {
    return <div className="p-8 text-foreground">Developer not found.</div>;
  }

  const latestMetrics = metrics.find((m: any) => m.is_summary) || {};
  const sprintMetrics = metrics.filter((metric: any) => !metric.is_summary);
  const trendPoints = trends.points || [];
  const isAllProjectsSelected = selectedProjectId === "all";
  let activeProjectSprintGroups: ActiveProjectSprintGroup[] = [];
  if (isAllProjectsSelected) {
    activeProjectSprintGroups = buildActiveProjectSprintGroups(
      sprintMetrics as SprintMetricRecord[],
      developer?.projects,
    );
  }
  let activeProjectsOverallAverages: ProjectSprintAverages | null = null;
  if (isAllProjectsSelected && activeProjectSprintGroups.length > 0) {
    activeProjectsOverallAverages = averageSprintMetricFields(
      activeProjectSprintGroups.map((group) => group.averages),
    );
  }
  let activeProjectsCountLabel = "Avg (Projects)";
  if (activeProjectSprintGroups.length === 1) {
    activeProjectsCountLabel = "Avg (1 Project)";
  } else if (activeProjectSprintGroups.length > 1) {
    activeProjectsCountLabel = `Avg (${activeProjectSprintGroups.length} Projects)`;
  }

  let complianceValue = "0%";
  if (typeof latestMetrics.dmt_compliance_rate === "number" && Number.isFinite(latestMetrics.dmt_compliance_rate)) {
    complianceValue = `${latestMetrics.dmt_compliance_rate.toFixed(0)}%`;
  }

  let performanceTrendsBadgeLabel = `Last ${trendPoints.length} Sprints`;
  if (selectedProjectId !== "all" && selectedSprintIds.length === 1) {
    performanceTrendsBadgeLabel = "Average in 1 Selected Sprint";
  } else if (selectedProjectId !== "all" && selectedSprintIds.length > 1) {
    performanceTrendsBadgeLabel = `Average in ${selectedSprintIds.length} Selected Sprints`;
  }

  let workloadHeaderRight: React.ReactNode;
  if (
    latestMetrics.workload?.ideal_min != null &&
    latestMetrics.workload?.ideal_max != null
  ) {
    workloadHeaderRight = (
      <span className="shrink-0 rounded-full border border-border bg-muted px-2 py-0.5 text-xs font-medium text-foreground">
        Ideal: {latestMetrics.workload.ideal_min}–{latestMetrics.workload.ideal_max}
      </span>
    );
  }

  return (
    <div className="relative min-h-full bg-background p-2.5 sm:p-6 lg:p-8 pb-16 sm:pb-20 selection:bg-primary/30 overflow-x-hidden w-full" aria-busy={loading}>
      {loading && developer && (
        <div
          className="absolute inset-0 z-40 bg-background"
          role="status"
          aria-live="polite"
        >
          <div className="sticky top-0 flex h-full max-h-screen w-full items-center justify-center">
            <DeveloperMetricsLoader />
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

            <div className="flex w-full min-w-0 flex-col gap-2 xl:w-auto xl:shrink-0">
              <label className="ml-1 text-xs font-black uppercase tracking-widest text-muted-foreground">
                Current Context
              </label>
              <div className="flex flex-col sm:flex-row sm:items-center gap-2.5 sm:gap-3.5 w-full xl:w-auto">
                <div className="relative w-full sm:w-auto min-w-0" ref={dropdownRef}>
                  <button
                    type="button"
                    onClick={() => setDropdownOpen((o) => !o)}
                    className="flex items-center justify-between gap-2 rounded-xl sm:rounded-lg bg-card text-foreground hover:bg-accent transition-all font-medium border border-border w-full sm:w-64 lg:w-72 px-3 sm:px-4 py-2 h-11 sm:h-12 overflow-hidden cursor-pointer"
                  >
                    <div className="flex items-center gap-2 min-w-0 flex-1">
                      <Briefcase size={14} className="text-primary shrink-0" />
                      {selectedProjectId === "all" ? (
                        <span
                          className="text-xs sm:text-sm font-medium truncate text-left"
                          title="All Projects Combined"
                        >
                          All Projects Combined
                        </span>
                      ) : (
                        (() => {
                          const proj = developer?.projects?.find(
                            (p) => String(p.id) === selectedProjectId,
                          );
                          if (!proj) {
                            return (
                              <span className="text-xs sm:text-sm font-medium truncate text-left">
                                Project
                              </span>
                            );
                          }
                          return (
                            <span
                              className="flex items-center gap-1.5 min-w-0 flex-1 text-xs sm:text-sm font-medium text-left"
                              title={proj.name}
                            >
                              <span
                                className={`truncate ${proj.active === false ? "text-gray-400 dark:text-gray-500" : ""}`}
                              >
                                {proj.name}
                              </span>
                              {proj.active && (
                                <span className="shrink-0 rounded-md bg-[var(--color-green)]/10 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[var(--color-green)] leading-none">
                                  Active
                                </span>
                              )}
                            </span>
                          );
                        })()
                      )}
                    </div>
                    <ChevronDown
                      size={14}
                      className={`shrink-0 transition-transform duration-200 ${dropdownOpen ? "rotate-180" : ""}`}
                    />
                  </button>

                  {dropdownOpen && (
                    <div className="absolute left-0 z-50 mt-2 w-full sm:w-64 lg:w-72 max-w-[calc(100vw-1.5rem)] overflow-hidden rounded-lg border border-border bg-popover/95 shadow-xl backdrop-blur-xl animate-in fade-in slide-in-from-top-2 duration-200">
                      <div className="p-1.5 space-y-0.5 max-h-64 overflow-y-auto chart-scrollbar">
                        {[
                          { id: "all", name: "All Projects Combined" },
                          ...[...(developer?.projects ?? [])].sort((a, b) =>
                            Number(Boolean(b.active)) - Number(Boolean(a.active)),
                          ),
                        ].map((p) => {
                          const isSelected = String(p.id) === selectedProjectId;
                          const isInactive = 'active' in p && p.active === false;
                          return (
                            <button
                              key={p.id}
                              onClick={() => {
                                setSelectedProjectId(String(p.id));
                                setSelectedSprintIds([]);
                                setDropdownOpen(false);
                              }}
                              className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-left transition-all duration-200 group ${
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
                  <div className="w-full sm:w-auto min-w-0">
                    <SprintSelector
                      projectId={parseInt(selectedProjectId)}
                      multiSelect
                      allowAll
                      autoSelectLatest={false}
                      selectedSprintIds={selectedSprintIds}
                      onMultiSelect={(ids: number[], _sprints: Sprint[]) => setSelectedSprintIds(ids)}
                      className="w-full sm:w-64 lg:w-72 h-11 sm:h-12"
                      popoverAlign="right"
                    />
                  </div>
                )}
              </div>
            </div>
          </div>
        </header>

        {/* KPI Cards */}
        <div className="grid grid-cols-1 items-stretch gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3 lg:auto-rows-fr lg:gap-5">
          <DeveloperKpiCard
            label="Velocity"
            value={latestMetrics.story_points_completed || 0}
            description={
              selectedProjectId === "all"
                ? "Average across last 5 completed sprints"
                : `Average in ${comparison?.sprint_name || "latest sprint"}`
            }
            icon={<TrendingUp size={16} className="sm:w-5 sm:h-5" />}
            watermarkIcon={<TrendingUp size={120} strokeWidth={3} />}
            iconContainerClassName="bg-primary/10 text-primary border-primary/20"
            watermarkClassName="text-primary/5 group-hover:text-primary/5"
            helpId="velocity"
            onHelpClick={handleHelpClick}
          />

          <DeveloperKpiCard
            label="AI Usage"
            value={`${latestMetrics.ai_usage_percent?.toFixed(0) || 0}%`}
            description={
              selectedProjectId === "all"
                ? "Average across last 5 completed sprints"
                : `Average in ${comparison?.sprint_name || "latest sprint"}`
            }
            icon={<Sparkles size={16} className="sm:w-5 sm:h-5" />}
            watermarkIcon={<Sparkles size={120} strokeWidth={3} />}
            iconContainerClassName="bg-blue-400/10 text-blue-400 border-blue-400/20"
            watermarkClassName="text-blue-400/5 group-hover:text-blue-400/5"
            helpId="ai_usage"
            onHelpClick={handleHelpClick}
          />

          <DeveloperKpiCard
            label="Compliance"
            value={complianceValue}
            description="Standard adherence score"
            icon={<CheckCircle2 size={16} className="sm:w-5 sm:h-5" />}
            watermarkIcon={<ShieldCheck size={120} strokeWidth={3} />}
            iconContainerClassName="bg-warning/10 text-warning border-warning/20"
            watermarkClassName="text-warning/5 group-hover:text-warning/5"
            helpId="compliance"
            onHelpClick={handleHelpClick}
          />

          <DeveloperKpiCard
            label="Bugs"
            value={latestMetrics.defects_attributed || 0}
            description={
              selectedProjectId === "all"
                ? "Bugs across last 5 completed sprints"
                : `Bugs in ${comparison?.sprint_name || "current sprint"}`
            }
            icon={<AlertCircle size={16} className="sm:w-5 sm:h-5" />}
            watermarkIcon={<AlertCircle size={120} strokeWidth={3} />}
            iconContainerClassName="bg-destructive/10 text-destructive border-destructive/20"
            watermarkClassName="text-destructive/5 group-hover:text-destructive/5"
            helpId="quality_gap"
            onHelpClick={handleHelpClick}
          />

          <DeveloperKpiCard
            label="Workload"
            value={latestMetrics.workload?.total ?? 0}
            description={
              selectedProjectId === "all"
                ? "Items across last 5 completed sprints"
                : `Assigned in ${comparison?.sprint_name || "current sprint"}`
            }
            icon={<Briefcase size={16} className="sm:w-5 sm:h-5" />}
            watermarkIcon={<Briefcase size={120} strokeWidth={3} />}
            iconContainerClassName="bg-emerald-500/10 text-emerald-500 border-emerald-500/20"
            watermarkClassName="text-emerald-500/5 group-hover:text-emerald-500/5"
            helpId="workload"
            onHelpClick={handleHelpClick}
            headerRight={workloadHeaderRight}
            valueBadge={
              latestMetrics.workload?.status ? (
                <span
                  className={`shrink-0 rounded-full border px-2 py-0.5 text-xs font-bold uppercase tracking-wide ${
                    getWorkloadStatusBadge(latestMetrics.workload.status)?.className || ""
                  }`}
                >
                  {latestMetrics.workload.status}
                </span>
              ) : undefined
            }
            warningTooltip={latestMetrics.workload?.allocation_warning || undefined}
          />

          <EffortKpiCard
            effort={effort}
            loading={effortLoading}
            error={effortError}
            contextLabel={effortContextLabel}
            onOpenTasks={() => setIsEffortModalOpen(true)}
          />
        </div>

        {/* Performance Trends Section */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 sm:gap-8 w-full max-w-full">
          <div className="lg:col-span-2 space-y-5 sm:space-y-8 min-w-0 w-full max-w-full">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <h2 className="text-base sm:text-2xl font-black flex items-center gap-2 sm:gap-4 flex-wrap">
                <Activity className="text-primary shrink-0 w-5 h-5 sm:w-6 sm:h-6" />
                <span>Performance Trends</span>
                <span className="px-2.5 sm:px-3 py-0.5 sm:py-1 bg-accent text-accent-foreground text-[10px] font-black uppercase rounded-full border border-border shrink-0">
                  {performanceTrendsBadgeLabel}
                </span>
              </h2>
            </div>

            <div className="grid grid-cols-1 gap-3.5 sm:gap-6 pb-2 sm:pb-4 min-w-0 w-full">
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
                  projects={trends.projects}
                  points={trendPoints}
                  valueKey="story_points"
                  type="line"
                  valueSuffix=" SP"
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
                  projects={trends.projects}
                  points={trendPoints}
                  valueKey="compliance"
                  type="line"
                  valueSuffix="%"
                  label="Compliance"
                />
              </Card>
            </div>
          </div>

          <div className="space-y-4 sm:space-y-6 min-w-0 w-full max-w-full">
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

              {!comparison ? (
                <p className="py-8 text-center text-sm text-muted-foreground">No recent sprints</p>
              ) : <>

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
              </>}
            </Card>

            <Card className="p-4 pb-6 sm:p-5 sm:pb-8 lg:p-6 lg:pb-9 bg-blue-600/10 border-blue-500/20 rounded-xl sm:rounded-2xl min-w-0">
              <h3 className="text-sm sm:text-base font-black flex items-center gap-2 mb-3 sm:mb-4">
                <Activity className="text-blue-400 shrink-0" size={16} />
                Sprint Snapshot
              </h3>
              <ScrollableTwoColumnMetrics
                ariaLabel="Sprint Snapshot metrics"
                leftItems={[
                  { label: "PRs Merged", value: latestMetrics.prs_merged ?? 0 },
                  { label: "Commits", value: latestMetrics.commits_count ?? 0 },
                  { label: "Defects", value: latestMetrics.defects_attributed ?? 0 },
                ]}
                rightItems={[
                  { label: "PRs Reviewed", value: latestMetrics.prs_reviewed ?? 0 },
                  { label: "Items Completed", value: latestMetrics.items_completed ?? 0 },
                ]}
              />
            </Card>

            {latestMetrics.workload && (
              <Card className="p-4 pb-6 sm:p-5 sm:pb-8 lg:p-6 lg:pb-9 bg-blue-600/10 border-blue-500/20 rounded-xl sm:rounded-2xl min-w-0">
                <div className="flex flex-wrap items-center justify-between mb-3 sm:mb-4 gap-2">
                  <h3 className="text-sm sm:text-base font-black flex items-center gap-2">
                    <Briefcase className="text-blue-400 shrink-0" size={16} />
                    Workload
                  </h3>
                  {latestMetrics.workload.status && (
                    <span className={`text-xs px-2 py-0.5 rounded-full font-semibold border shrink-0 ${getWorkloadStatusBadge(latestMetrics.workload.status)?.className || ""}`}>
                      {latestMetrics.workload.status}
                    </span>
                  )}
                </div>
                <ScrollableTwoColumnMetrics
                  ariaLabel="Workload breakdown metrics"
                  leftItems={[
                    { label: "Total", value: latestMetrics.workload.total ?? 0 },
                    { label: "In Progress", value: latestMetrics.workload.in_progress ?? 0 },
                  ]}
                  rightItems={[
                    { label: "Completed", value: latestMetrics.workload.completed ?? 0 },
                    { label: "To Do", value: latestMetrics.workload.todo ?? 0 },
                  ]}
                />
                {/* AI GENERATED CODE START */}
                {((latestMetrics.workload.ideal_min != null && latestMetrics.workload.ideal_max != null) || latestMetrics.workload.allocation_warning) && (
                  <div className="mt-2.5 pt-1.5 space-y-1.5">
                    {latestMetrics.workload.ideal_min != null && latestMetrics.workload.ideal_max != null && (
                      <div className="flex flex-wrap items-center justify-between text-xs gap-1">
                        <span className="text-muted-foreground font-medium">
                          Target Range
                        </span>
                        <span className="text-foreground font-semibold shrink-0">
                          Ideal: {latestMetrics.workload.ideal_min}–{latestMetrics.workload.ideal_max} items
                        </span>
                      </div>
                    )}
                    {latestMetrics.workload.allocation_warning && (
                      <div className="flex items-start gap-1 text-xs font-medium text-warning">
                        <AlertCircle className="mt-0.5 h-3 w-3 shrink-0" />
                        <span className="break-words">{latestMetrics.workload.allocation_warning}</span>
                      </div>
                    )}
                  </div>
                )}
                {/* AI GENERATED CODE END */}
              </Card>
            )}
          </div>
        </div>

        {/* Full-Width Sprint History Section */}
        <div className="space-y-4 sm:space-y-6 w-full max-w-full">
          <div className="flex items-center justify-between flex-wrap gap-2">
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
                  {isAllProjectsSelected ? (
                    activeProjectSprintGroups.length === 0 ? (
                      <tr>
                        <td colSpan={8} className="px-4 py-8 text-center text-muted-foreground text-xs sm:text-sm italic">
                          No sprint data found for the selected context.
                        </td>
                      </tr>
                    ) : (
                      <>
                        {activeProjectsOverallAverages && (
                          <tr
                            data-testid="active-projects-average-row"
                            className="bg-primary/5 hover:bg-primary/10 transition-colors border-b-2 border-primary/20"
                          >
                            <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 font-black text-primary">
                              All Active Projects
                            </td>
                            <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">
                              <span className="inline-flex items-center rounded-md bg-primary/15 px-2 py-0.5 text-xs font-bold text-primary">
                                {activeProjectsCountLabel}
                              </span>
                            </td>
                            <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 font-black text-foreground">
                              {formatSprintAverageValue(activeProjectsOverallAverages.storyPoints)}
                            </td>
                            <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">
                              <span className="text-blue-400 font-black">
                                {formatSprintAverageValue(activeProjectsOverallAverages.codeAiUsagePercent, "%", 1)}
                              </span>
                            </td>
                            <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">
                              <span className="text-blue-400 font-black">
                                {formatSprintAverageValue(activeProjectsOverallAverages.aiUsagePercent, "%")}
                              </span>
                            </td>
                            <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 font-black text-foreground">
                              {formatSprintAverageValue(activeProjectsOverallAverages.prsMerged)}
                            </td>
                            <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 font-bold text-foreground/80">
                              {formatSprintAverageValue(activeProjectsOverallAverages.prsReviewed)}
                            </td>
                            <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 text-right font-black text-primary">
                              <div className="flex items-center justify-end gap-2">
                                {formatSprintAverageValue(activeProjectsOverallAverages.dmtComplianceRate, "%")}
                              </div>
                            </td>
                          </tr>
                        )}
                        {activeProjectSprintGroups.map((group) => {
                        const isExpanded = Boolean(expandedProjectKeys[group.key]);
                        const sprintCountLabel =
                          group.sprints.length === 1
                            ? "Avg (Last 1 Sprint)"
                            : `Avg (Last ${group.sprints.length} Sprints)`;
                        return (
                          <React.Fragment key={group.key}>
                            <tr
                              onClick={() => toggleProjectExpanded(group.key)}
                              className="cursor-pointer bg-card hover:bg-muted/40 transition-colors group"
                            >
                              <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 font-bold text-foreground">
                                <button
                                  type="button"
                                  aria-expanded={isExpanded}
                                  aria-label={`${isExpanded ? "Collapse" : "Expand"} sprints for ${group.projectName}`}
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    toggleProjectExpanded(group.key);
                                  }}
                                  className="inline-flex items-center gap-2 text-left font-bold text-foreground group-hover:text-primary transition-colors cursor-pointer focus:outline-none"
                                >
                                  <ChevronDown
                                    size={16}
                                    className={`shrink-0 text-primary transition-transform duration-200 ${
                                      isExpanded ? "rotate-0" : "-rotate-90"
                                    }`}
                                  />
                                  <span>{group.projectName}</span>
                                </button>
                              </td>
                              <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">
                                <span className="inline-flex items-center rounded-md bg-primary/10 px-2 py-0.5 text-xs font-semibold text-primary">
                                  {sprintCountLabel}
                                </span>
                              </td>
                              <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 font-bold">
                                {formatSprintAverageValue(group.averages.storyPoints)}
                              </td>
                              <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">
                                <span className="text-blue-400 font-bold">
                                  {formatSprintAverageValue(group.averages.codeAiUsagePercent, "%", 1)}
                                </span>
                              </td>
                              <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5">
                                <span className="text-blue-400 font-bold">
                                  {formatSprintAverageValue(group.averages.aiUsagePercent, "%")}
                                </span>
                              </td>
                              <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 font-bold">
                                {formatSprintAverageValue(group.averages.prsMerged)}
                              </td>
                              <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 text-muted-foreground font-semibold">
                                {formatSprintAverageValue(group.averages.prsReviewed)}
                              </td>
                              <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 text-right font-black text-primary">
                                <div className="flex items-center justify-end gap-2">
                                  {formatSprintAverageValue(group.averages.dmtComplianceRate, "%")}
                                </div>
                              </td>
                            </tr>
                            {isExpanded &&
                              group.sprints.map((m, sprintIdx) => (
                                <tr
                                  key={`${group.key}-${m.sprint_name || "sprint"}-${m.sprint_end_date || sprintIdx}`}
                                  className="bg-muted/20 hover:bg-muted/40 transition-colors"
                                >
                                  <td className="pl-8 sm:pl-10 lg:pl-12 pr-3 py-2.5 sm:pr-4 sm:py-3.5 lg:pr-6 lg:py-4 text-muted-foreground/60">
                                    <span
                                      className="inline-block w-3 h-3 border-l-2 border-b-2 border-border rounded-bl-sm -translate-y-0.5"
                                      aria-hidden="true"
                                    />
                                  </td>
                                  <td className="px-3 py-2.5 sm:px-4 sm:py-3.5 lg:px-6 lg:py-4 font-bold text-foreground">
                                    {m.sprint_name || "-"}
                                  </td>
                                  <td className="px-3 py-2.5 sm:px-4 sm:py-3.5 lg:px-6 lg:py-4">
                                    {m.story_points_completed ?? 0}
                                  </td>
                                  <td className="px-3 py-2.5 sm:px-4 sm:py-3.5 lg:px-6 lg:py-4">
                                    <span className="text-blue-400 font-bold">
                                      {m.code_ai_usage_percent != null ? m.code_ai_usage_percent.toFixed(1) : 0}%
                                    </span>
                                  </td>
                                  <td className="px-3 py-2.5 sm:px-4 sm:py-3.5 lg:px-6 lg:py-4">
                                    <span className="text-blue-400 font-bold">
                                      {m.ai_usage_percent != null ? m.ai_usage_percent.toFixed(0) : 0}%
                                    </span>
                                  </td>
                                  <td className="px-3 py-2.5 sm:px-4 sm:py-3.5 lg:px-6 lg:py-4">
                                    {m.prs_merged ?? 0}
                                  </td>
                                  <td className="px-3 py-2.5 sm:px-4 sm:py-3.5 lg:px-6 lg:py-4 text-muted-foreground">
                                    {m.prs_reviewed || 0}
                                  </td>
                                  <td className="px-3 py-2.5 sm:px-4 sm:py-3.5 lg:px-6 lg:py-4 text-right font-black text-primary">
                                    <div className="flex items-center justify-end gap-2">
                                      {m.dmt_compliance_rate == null ? "-" : `${m.dmt_compliance_rate.toFixed(0)}%`}
                                    </div>
                                  </td>
                                </tr>
                              ))}
                          </React.Fragment>
                        );
                        })}
                      </>
                    )
                  ) : sprintMetrics.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="px-4 py-8 text-center text-muted-foreground text-xs sm:text-sm italic">
                        No sprint data found for the selected context.
                      </td>
                    </tr>
                  ) : (
                    sprintMetrics.map((m, idx) => (
                      <tr
                        key={idx}
                        className="hover:bg-muted/40 transition-colors group"
                      >
                        <td className="px-3 py-3 sm:px-4 sm:py-4 lg:px-6 lg:py-5 font-semibold text-muted-foreground">
                          {m.project_name || "-"}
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
                            {m.dmt_compliance_rate == null ? "-" : `${m.dmt_compliance_rate.toFixed(0)}%`}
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
      </div>

      <HelpSidebar
        isOpen={isHelpOpen}
        onClose={() => setIsHelpOpen(false)}
        activeTermId={activeHelpId}
      />

      {isEffortModalOpen && effort && (
        <EffortTasksModal
          effort={effort}
          sprintName={effortSprintName}
          onClose={() => setIsEffortModalOpen(false)}
        />
      )}
    </div>
  );
}

/**
 * Shared centered spinner and label used for both initial page load and
 * subsequent filter refreshes on the developer metrics detail page.
 */
function DeveloperMetricsLoader() {
  return (
    <div className="flex flex-col items-center gap-4">
      <div className="w-12 h-12 border-4 border-primary/20 border-t-primary rounded-full animate-spin" />
      <p className="text-muted-foreground font-medium animate-pulse">
        Loading developer performance data...
      </p>
    </div>
  );
}

interface DeveloperKpiCardProps {
  label: string;
  value: string | number;
  description: string;
  icon: React.ReactNode;
  watermarkIcon: React.ReactNode;
  iconContainerClassName: string;
  watermarkClassName: string;
  helpId: string;
  onHelpClick: (id: string) => void;
  headerRight?: React.ReactNode;
  valueBadge?: React.ReactNode;
  warningTooltip?: string;
}

/**
 * KPI card for the developer detail metrics section styled to match Dashboard
 * KPI cards (heading, description typography/colors, border, and hover ring).
 */
function DeveloperKpiCard({
  label,
  value,
  description,
  icon,
  watermarkIcon,
  iconContainerClassName,
  watermarkClassName,
  helpId,
  onHelpClick,
  headerRight,
  valueBadge,
  warningTooltip,
}: DeveloperKpiCardProps) {
  let rightHeaderContent: React.ReactNode = headerRight;
  if (!rightHeaderContent && label !== "Workload") {
    rightHeaderContent = (
      <button
        onClick={(e) => {
          e.stopPropagation();
          onHelpClick(helpId);
        }}
        className="shrink-0 cursor-pointer p-1 text-muted-foreground/50 transition-colors hover:text-primary focus:outline-none"
        title="Learn more about this metric"
      >
        <HelpCircle size={15} />
      </button>
    );
  }

  return (
    <Card className="relative flex h-full min-w-0 flex-col gap-2 sm:gap-3 overflow-hidden rounded-xl border-2 border-primary bg-card bg-none p-3.5 sm:p-4 lg:p-5 backdrop-blur-none transition-all duration-200 hover:ring-2 hover:ring-inset hover:ring-primary group">
      <div className={`pointer-events-none absolute -right-4 -top-4 z-0 transition-colors ${watermarkClassName}`}>
        {watermarkIcon}
      </div>
      <div className="relative z-10 flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <div className={`w-8 h-8 sm:w-10 sm:h-10 rounded-xl flex items-center justify-center border shrink-0 ${iconContainerClassName}`}>
            {icon}
          </div>
          <h3 className="min-w-0 break-words text-xs sm:text-[0.8125rem] font-bold uppercase leading-tight tracking-wider text-primary group-hover:text-foreground/80 transition-colors">
            {label}
          </h3>
        </div>
        {rightHeaderContent}
      </div>
      <div className="relative z-10 flex flex-1 flex-col gap-2 sm:gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <p className="break-words text-2xl font-black leading-none tracking-tight sm:text-3xl">
            {value}
          </p>
          {valueBadge}
          {warningTooltip && (
            <span
              className="inline-flex shrink-0 cursor-default text-warning"
              title={warningTooltip}
              aria-label={warningTooltip}
              role="img"
            >
              <AlertCircle className="h-4 w-4" />
            </span>
          )}
        </div>
        <div className="mt-auto border-t border-border pt-2">
          <p className="break-words text-xs font-medium leading-relaxed text-primary">
            {description}
          </p>
        </div>
      </div>
    </Card>
  );
}

interface EffortKpiCardProps {
  effort: DeveloperEffortResponse | null;
  loading: boolean;
  error: string | null;
  contextLabel: string | null;
  onOpenTasks: () => void;
}

/**
 * Effort KPI card summarizing sprint planned/actual hours, variance, and missing-hour tasks,
 * opening the task breakdown modal on click without issuing another API request.
 */
function EffortKpiCard({
  effort,
  loading,
  error,
  contextLabel,
  onOpenTasks,
}: EffortKpiCardProps) {
  const canOpen = Boolean(effort && !loading && !error);

  const handleKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (!canOpen) {
      return;
    }
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      onOpenTasks();
    }
  };

  let headline = "—";
  let footerText = "No effort data";
  if (loading) {
    headline = "...";
    footerText = "Loading effort data...";
  } else if (error) {
    footerText = "Effort unavailable";
  } else if (effort) {
    headline = formatEffortHours(effort.actual_hours);
    if (contextLabel) {
      footerText = `${contextLabel} · View tasks`;
    } else {
      footerText = "Click to view tasks";
    }
  }

  return (
    <Card
      role={canOpen ? "button" : undefined}
      tabIndex={canOpen ? 0 : undefined}
      aria-label={canOpen ? "Effort details, click to view tasks" : undefined}
      onClick={canOpen ? onOpenTasks : undefined}
      onKeyDown={handleKeyDown}
      className={`relative flex h-full min-w-0 flex-col gap-2 sm:gap-3 overflow-hidden rounded-xl border-2 border-primary bg-card bg-none p-3.5 sm:p-4 lg:p-5 backdrop-blur-none transition-all duration-200 hover:ring-2 hover:ring-inset hover:ring-primary group ${
        canOpen ? "cursor-pointer" : "cursor-default"
      }`}
    >
      <div className="pointer-events-none absolute -right-4 -top-4 z-0 text-primary/5 transition-colors group-hover:text-primary/5">
        <Timer size={120} strokeWidth={3} />
      </div>
      <div className="relative z-10 flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <div className="w-8 h-8 sm:w-10 sm:h-10 rounded-xl flex items-center justify-center border shrink-0 bg-primary/10 text-primary border-primary/20">
            <Timer size={16} className="sm:w-5 sm:h-5" />
          </div>
          <h3 className="min-w-0 break-words text-xs sm:text-[0.8125rem] font-bold uppercase leading-tight tracking-wider text-primary group-hover:text-foreground/80 transition-colors">
            Effort
          </h3>
        </div>
        {!loading && !error && effort && (
          <span
            className={`shrink-0 rounded-full border px-2 py-0.5 text-xs font-bold ${getVarianceBadgeClass(effort.variance_percent)}`}
          >
            {formatEffortVariance(effort.variance_percent, "0%")} variance
          </span>
        )}
      </div>
      <div className="relative z-10 flex flex-1 flex-col gap-2 sm:gap-3">
        <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
          <p className="break-words text-2xl font-black leading-none tracking-tight sm:text-3xl">
            {headline}
          </p>

          {error && !loading && (
            <p className="break-words text-xs font-medium text-destructive">{error}</p>
          )}

          {!loading && !error && effort && (
            <div className="flex flex-col items-end text-right text-xs leading-tight">
              <div className="flex items-center gap-1.5 whitespace-nowrap">
                <span className="font-medium text-muted-foreground">
                  {formatEffortHours(effort.planned_hours)} planned
                </span>
                <span className="text-muted-foreground/60" aria-hidden="true">
                  ·
                </span>
                <span className="font-medium text-foreground">
                  {formatEffortHours(effort.actual_hours)} actual
                </span>
              </div>
              <span className="font-medium text-muted-foreground whitespace-nowrap">
                {formatMissingHoursLabel(effort.tasks_missing_hours)}
              </span>
            </div>
          )}
        </div>

        <div className="mt-auto border-t border-border pt-2">
          <p className="break-words text-xs font-medium leading-relaxed text-primary">
            {footerText}
          </p>
        </div>
      </div>
    </Card>
  );
}

interface EffortTasksModalProps {
  effort: DeveloperEffortResponse;
  sprintName: string | null;
  onClose: () => void;
}

/**
 * Modal displaying the per-task effort breakdown already returned by the Effort API.
 */
function EffortTasksModal({ effort, sprintName, onClose }: EffortTasksModalProps) {
  useEffect(() => {
    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = originalOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [onClose]);

  const tasks: DeveloperEffortTask[] = Array.isArray(effort.tasks) ? effort.tasks : [];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="effort-modal-title"
      onClick={onClose}
    >
      <div
        className="bg-card w-full max-w-3xl rounded-2xl shadow-2xl border border-border overflow-hidden flex flex-col max-h-[85vh]"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 p-4 sm:p-5 border-b border-border">
          <div className="space-y-1.5 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 id="effort-modal-title" className="text-base sm:text-lg font-bold text-foreground">
                Effort Task Breakdown
              </h2>
              {sprintName && (
                <span className="px-2.5 py-0.5 bg-accent text-accent-foreground text-xs font-bold uppercase rounded-full border border-border">
                  {sprintName}
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
              <span>{formatEffortHours(effort.planned_hours)} planned</span>
              <span className="font-semibold text-foreground">
                {formatEffortHours(effort.actual_hours)} actual
              </span>
              <span className={`font-semibold ${getVarianceTextClass(effort.variance_percent)}`}>
                {formatEffortVariance(effort.variance_percent, "0%")} variance
              </span>
              <span>{formatMissingHoursLabel(effort.tasks_missing_hours)}</span>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close effort details"
            className="p-1.5 rounded-lg hover:bg-muted text-muted-foreground hover:text-foreground transition-colors shrink-0 cursor-pointer"
          >
            <X size={18} />
          </button>
        </div>

        <div className="overflow-auto chart-scrollbar flex-1">
          <table className="w-full text-left text-xs sm:text-sm">
            <thead className="bg-muted text-xs uppercase font-bold tracking-wider text-muted-foreground sticky top-0">
              <tr>
                <th className="px-4 py-3">Task</th>
                <th className="px-4 py-3">Project</th>
                <th className="px-4 py-3 text-right">Planned</th>
                <th className="px-4 py-3 text-right">Actual</th>
                <th className="px-4 py-3 text-right">Variance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {tasks.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-muted-foreground italic">
                    No tasks found for this selection.
                  </td>
                </tr>
              ) : (
                tasks.map((task) => (
                  <tr key={task.id} className="hover:bg-muted/40 transition-colors">
                    <td className="px-4 py-3 font-medium text-foreground">
                      {task.title || "—"}
                    </td>
                    <td className="px-4 py-3 text-muted-foreground whitespace-nowrap">
                      <div>{task.project_name || "—"}</div>
                      {task.sprint_name && (
                        <div className="text-xs text-muted-foreground/80">{task.sprint_name}</div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right whitespace-nowrap">
                      {formatEffortHours(task.planned_hours)}
                    </td>
                    <td className="px-4 py-3 text-right whitespace-nowrap font-semibold text-foreground">
                      {formatEffortHours(task.actual_hours)}
                    </td>
                    <td
                      className={`px-4 py-3 text-right whitespace-nowrap font-bold ${getVarianceTextClass(task.variance_percent)}`}
                    >
                      {formatEffortVariance(task.variance_percent)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="px-4 py-3 border-t border-border bg-muted/30 text-xs text-muted-foreground">
          Tasks with missing hours appear in the list above and are excluded from the effort totals.
        </div>
      </div>
    </div>
  );
}

/** Formats numeric hour totals, returning an em dash ("—") when null or invalid. */
function formatEffortHours(value: number | null | undefined): string {
  if (value === null || value === undefined || typeof value !== "number" || !Number.isFinite(value)) {
    return "—";
  }
  let formatted: string;
  if (Number.isInteger(value)) {
    formatted = String(value);
  } else {
    formatted = String(Number(value.toFixed(1)));
  }
  return `${formatted} h`;
}

/** Formats signed variance percentages (e.g. "+12.5%", "-10%"), returning fallback when null. */
function formatEffortVariance(
  value: number | null | undefined,
  fallback: string = "—",
): string {
  if (value === null || value === undefined || typeof value !== "number" || !Number.isFinite(value)) {
    return fallback;
  }
  let rounded: number;
  if (Number.isInteger(value)) {
    rounded = value;
  } else {
    rounded = Number(value.toFixed(1));
  }
  if (rounded > 0) {
    return `+${rounded}%`;
  }
  return `${rounded}%`;
}

/** Formats the missing-hours task count with singular/plural grammar, or "—" when null. */
function formatMissingHoursLabel(count: number | null | undefined): string {
  if (count === null || count === undefined || typeof count !== "number" || !Number.isFinite(count)) {
    return "— tasks missing hours";
  }
  if (count === 1) {
    return "1 task missing hours";
  }
  return `${count} tasks missing hours`;
}

/** Maps effort variance values to semantic theme badge classes. */
function getVarianceBadgeClass(variance: number | null | undefined): string {
  if (variance === null || variance === undefined || typeof variance !== "number" || !Number.isFinite(variance)) {
    return "bg-muted text-muted-foreground border-border";
  }
  if (variance > 0) {
    return "bg-warning/10 text-warning border-warning/20";
  }
  if (variance < 0) {
    return "bg-emerald-500/10 text-emerald-500 border-emerald-500/20";
  }
  return "bg-muted text-foreground border-border";
}

/** Maps effort variance values to semantic theme colors. */
function getVarianceTextClass(variance: number | null | undefined): string {
  if (variance === null || variance === undefined || typeof variance !== "number" || !Number.isFinite(variance)) {
    return "text-muted-foreground";
  }
  if (variance > 0) {
    return "text-warning";
  }
  if (variance < 0) {
    return "text-emerald-500";
  }
  return "text-foreground";
}

/** Normalizes effort API errors so raw HTML error documents never surface in the UI. */
function formatSafeEffortError(error: unknown): string {
  let rawMessage = "";
  if (typeof error === "string") {
    rawMessage = error.trim();
  } else if (error instanceof Error) {
    rawMessage = error.message.trim();
  }

  let status: number | undefined;
  if (typeof error === "object" && error !== null && "status" in error) {
    const maybeStatus = (error as { status?: unknown }).status;
    if (typeof maybeStatus === "number") {
      status = maybeStatus;
    }
  }

  const looksLikeHtml = /^\s*<(?:!doctype|html|head|body|title|h[1-6]|p|div|pre|section|main)\b/i.test(rawMessage);
  if (!rawMessage || looksLikeHtml) {
    if (status === 404) {
      return "Requested resource not found";
    }
    return "Failed to load effort data";
  }

  return rawMessage;
}

interface SprintMetricRecord {
  project_id?: number;
  project_name?: string;
  sprint_name?: string;
  sprint_end_date?: string | null;
  story_points_completed?: number | null;
  code_ai_usage_percent?: number | null;
  ai_usage_percent?: number | null;
  prs_merged?: number | null;
  prs_reviewed?: number | null;
  dmt_compliance_rate?: number | null;
  is_summary?: boolean;
}

interface ProjectSprintAverages {
  storyPoints: number;
  codeAiUsagePercent: number;
  aiUsagePercent: number;
  prsMerged: number;
  prsReviewed: number;
  dmtComplianceRate: number | null;
}

interface ActiveProjectSprintGroup {
  key: string;
  projectName: string;
  sprints: SprintMetricRecord[];
  averages: ProjectSprintAverages;
}

/**
 * Groups sprint history rows by active project for All Projects mode, keeping up to the
 * last 5 sprints per project and computing per-project averages across those sprints.
 */
function buildActiveProjectSprintGroups(
  sprintRows: SprintMetricRecord[],
  projects?: Developer["projects"],
): ActiveProjectSprintGroup[] {
  const projectList = projects || [];
  const hasExplicitActiveFlag = projectList.some((p) => p.active === true);
  const inactiveIds = new Set<string>();
  const inactiveNames = new Set<string>();
  const activeNameById = new Map<string, string>();

  for (const proj of projectList) {
    if (proj.active === true) {
      activeNameById.set(String(proj.id), proj.name);
    } else if (proj.active === false) {
      inactiveIds.add(String(proj.id));
      inactiveNames.add(proj.name.trim().toLowerCase());
    }
  }

  const grouped = new Map<string, { projectName: string; rows: SprintMetricRecord[] }>();

  for (const row of sprintRows) {
    if (row.is_summary) {
      continue;
    }
    const rawName = typeof row.project_name === "string" ? row.project_name.trim() : "";
    const hasId = row.project_id !== undefined && row.project_id !== null;
    if (!hasId && !rawName) {
      continue;
    }

    if (hasExplicitActiveFlag) {
      if (hasId && inactiveIds.has(String(row.project_id))) {
        continue;
      }
      if (rawName && inactiveNames.has(rawName.toLowerCase())) {
        continue;
      }
    }

    const key = hasId ? `id:${row.project_id}` : `name:${rawName.toLowerCase()}`;
    let resolvedName = rawName;
    if (!resolvedName && hasId) {
      resolvedName = activeNameById.get(String(row.project_id)) || "-";
    }

    const existing = grouped.get(key);
    if (existing) {
      existing.rows.push(row);
    } else {
      grouped.set(key, {
        projectName: resolvedName || "-",
        rows: [row],
      });
    }
  }

  const result: ActiveProjectSprintGroup[] = [];
  for (const [key, entry] of grouped.entries()) {
    const sortedRows = [...entry.rows].sort((a, b) => {
      const dateA = a.sprint_end_date ? Date.parse(a.sprint_end_date) : NaN;
      const dateB = b.sprint_end_date ? Date.parse(b.sprint_end_date) : NaN;
      if (Number.isFinite(dateA) && Number.isFinite(dateB)) {
        return dateB - dateA;
      }
      if (Number.isFinite(dateB)) {
        return 1;
      }
      if (Number.isFinite(dateA)) {
        return -1;
      }
      return 0;
    });

    const lastFiveSprints = sortedRows.slice(0, 5);
    result.push({
      key,
      projectName: entry.projectName,
      sprints: lastFiveSprints,
      averages: computeProjectSprintAverages(lastFiveSprints),
    });
  }

  result.sort((a, b) => a.projectName.localeCompare(b.projectName, undefined, { sensitivity: "base" }));
  return result;
}

interface SprintMetricAverageInput {
  storyPoints: number | null | undefined;
  codeAiUsagePercent: number | null | undefined;
  aiUsagePercent: number | null | undefined;
  prsMerged: number | null | undefined;
  prsReviewed: number | null | undefined;
  dmtComplianceRate: number | null | undefined;
}

/** Computes the arithmetic mean of numeric entries, treating missing values as 0 unless excluded. */
function computeMeanMetric(
  values: Array<number | null | undefined>,
  ignoreNulls: boolean = false,
): number | null {
  let sum = 0;
  let count = 0;
  for (const val of values) {
    if (typeof val === "number" && Number.isFinite(val)) {
      sum += val;
      count += 1;
    } else if (!ignoreNulls) {
      count += 1;
    }
  }
  if (count === 0) {
    if (ignoreNulls) {
      return null;
    }
    return 0;
  }
  return sum / count;
}

/** Computes average sprint metrics across a list of sprint or project summary entries. */
function averageSprintMetricFields(entries: SprintMetricAverageInput[]): ProjectSprintAverages {
  if (entries.length === 0) {
    return {
      storyPoints: 0,
      codeAiUsagePercent: 0,
      aiUsagePercent: 0,
      prsMerged: 0,
      prsReviewed: 0,
      dmtComplianceRate: null,
    };
  }

  return {
    storyPoints: computeMeanMetric(entries.map((e) => e.storyPoints)) ?? 0,
    codeAiUsagePercent: computeMeanMetric(entries.map((e) => e.codeAiUsagePercent)) ?? 0,
    aiUsagePercent: computeMeanMetric(entries.map((e) => e.aiUsagePercent)) ?? 0,
    prsMerged: computeMeanMetric(entries.map((e) => e.prsMerged)) ?? 0,
    prsReviewed: computeMeanMetric(entries.map((e) => e.prsReviewed)) ?? 0,
    dmtComplianceRate: computeMeanMetric(entries.map((e) => e.dmtComplianceRate), true),
  };
}

/** Computes mean sprint metrics across a project's last sprints. */
function computeProjectSprintAverages(rows: SprintMetricRecord[]): ProjectSprintAverages {
  return averageSprintMetricFields(
    rows.map((row) => ({
      storyPoints: row.story_points_completed,
      codeAiUsagePercent: row.code_ai_usage_percent,
      aiUsagePercent: row.ai_usage_percent,
      prsMerged: row.prs_merged,
      prsReviewed: row.prs_reviewed,
      dmtComplianceRate: row.dmt_compliance_rate,
    })),
  );
}

/** Formats averaged Sprint History values concisely without raw trailing zeros. */
function formatSprintAverageValue(
  value: number | null,
  suffix: string = "",
  fixedDecimals?: number,
): string {
  if (value === null || !Number.isFinite(value)) {
    return "-";
  }
  if (fixedDecimals !== undefined) {
    return `${value.toFixed(fixedDecimals)}${suffix}`;
  }
  const rounded = Math.round(value * 10) / 10;
  if (Number.isInteger(rounded)) {
    return `${rounded}${suffix}`;
  }
  return `${rounded.toFixed(1)}${suffix}`;
}

interface SnapshotMetricItem {
  label: string;
  value: string | number;
}

interface ScrollableTwoColumnMetricsProps {
  leftItems: SnapshotMetricItem[];
  rightItems: SnapshotMetricItem[];
  ariaLabel: string;
}

/**
 * Renders a two-column metric breakdown inside a horizontally scrollable container
 * so full labels and values stay visible without truncation on small or narrow screens.
 */
function ScrollableTwoColumnMetrics({
  leftItems,
  rightItems,
  ariaLabel,
}: ScrollableTwoColumnMetricsProps) {
  const columns = [leftItems, rightItems];

  return (
    <div
      className="w-full overflow-x-auto overflow-y-hidden chart-scrollbar pb-2"
      role="region"
      aria-label={ariaLabel}
      tabIndex={0}
    >
      <div className="grid grid-cols-2 w-full min-w-max">
        {columns.map((items, columnIndex) => {
          let columnClassName = "space-y-2.5 sm:space-y-3 pr-3 sm:pr-4";
          if (columnIndex > 0) {
            columnClassName = "space-y-2.5 sm:space-y-3 border-l border-blue-500/40 pl-3 sm:pl-4";
          }

          return (
            <div key={columnIndex} className={columnClassName}>
              {items.map(({ label, value }) => (
                <div
                  key={label}
                  className="flex items-center justify-between gap-3 text-xs sm:text-sm whitespace-nowrap"
                >
                  <span className="text-muted-foreground font-medium">
                    {label}
                  </span>
                  <span className="text-foreground font-black shrink-0 tabular-nums">
                    {value}
                  </span>
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}
