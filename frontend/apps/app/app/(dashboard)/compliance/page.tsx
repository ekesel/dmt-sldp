"use client";
import React, { useEffect, useState, useCallback } from 'react';
import { useSearchParams } from 'next/navigation';
import { Card } from "@dmt/ui";
import { AlertCircle, CheckCircle, User, Calendar, Folder, ShieldCheck, Activity, CheckCircle2, HelpCircle, Clock, ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from "lucide-react";
import { compliance } from '@dmt/api';
import { ProjectSelector } from "../../../components/ProjectSelector";
import { SprintSelector } from "../../../components/SprintSelector";
import { HelpSidebar } from "../../../components/HelpSidebar";
import { toast } from 'react-hot-toast';

interface ComplianceFlag {
    id: string;
    work_item_id: string;
    work_item_title: string;
    flag_type: string;
    severity: 'critical' | 'warning';
    created_at: string;
    project_name: string;
    assignee_name: string;
    assignee_names: string[];
    responsible_role: string | null;
    responsible_name: string | null;
    fixed_later?: boolean;
    violations_cleared_at?: string | null;
}

interface ComplianceSummary {
    overall_health: number;
    critical_count: number;
    warning_count: number;
    total_items: number;
    compliant_items: number;
}

const FLAG_TYPE_LABELS: Record<string, string> = {
    'missing_ac_quality': 'AC Quality Missing',
    'unit_testing_not_done': 'Unit Testing Required',
    'low_coverage': 'Coverage Below Threshold',
    'missing_pr_link': 'Missing PR Link',
    'missing_ci_evidence': 'CI Evidence Missing',
    'missing_dmt_signoff': 'DMT Signoff Missing'
};

export default function CompliancePage() {
    const [flags, setFlags] = useState<ComplianceFlag[]>([]);
    const [summary, setSummary] = useState<ComplianceSummary | null>(null);
    const [loading, setLoading] = useState(true);
    const [summaryLoading, setSummaryLoading] = useState(true);
    const [isHelpOpen, setIsHelpOpen] = useState(false);
    const [activeHelpId, setActiveHelpId] = useState<string | null>(null);
    const [activeFilter, setActiveFilter] = useState<'critical' | 'warning' | null>(null);

    const searchParams = useSearchParams();
    const workItemId = searchParams?.get('work_item_id');
    const paramProjectId = searchParams?.get('project_id');
    const paramSprintId = searchParams?.get('sprint_id');
    const paramPage = searchParams?.get('page');
    const paramPageSize = searchParams?.get('page_size');
    const nTitle = searchParams?.get('n_title') || '';
    const nMessage = searchParams?.get('n_message') || '';
    const [selectedProjectId, setSelectedProjectId] = useState<number | null>(paramProjectId ? Number(paramProjectId) : null);
    const [selectedSprintId, setSelectedSprintId] = useState<number | null>(paramSprintId ? Number(paramSprintId) : null);
    const [currentPage, setCurrentPage] = useState<number>(paramPage ? Number(paramPage) : 1);
    const [pageSize, setPageSize] = useState<number>(paramPageSize ? Number(paramPageSize) : 10);
    const [totalPages, setTotalPages] = useState<number>(1);
    const [totalCount, setTotalCount] = useState<number>(0);
    const [targetPage, setTargetPage] = useState<number | null | undefined>(undefined);
    const [highlightedCardId, setHighlightedCardId] = useState<string | null>(null);
    const [isLocatingItem, setIsLocatingItem] = useState<boolean>(Boolean(workItemId && !paramPage));
    const [focusTrigger, setFocusTrigger] = useState<number>(0);
    const [loadedQueryKey, setLoadedQueryKey] = useState<string>('');
    const autoNavigatedKeyRef = React.useRef<string | null>(null);
    const manualPaginationRef = React.useRef<boolean>(false);
    const highlightTimerRef = React.useRef<number | null>(null);

    const clearCardHighlight = useCallback(() => {
        if (highlightTimerRef.current !== null) {
            window.clearTimeout(highlightTimerRef.current);
            highlightTimerRef.current = null;
        }
        setHighlightedCardId(null);
    }, []);

    const triggerCardHighlight = useCallback((cardId: string) => {
        if (highlightTimerRef.current !== null) {
            window.clearTimeout(highlightTimerRef.current);
        }
        setHighlightedCardId(cardId);
        highlightTimerRef.current = window.setTimeout(() => {
            highlightTimerRef.current = null;
            setHighlightedCardId((prev) => (prev === cardId ? null : prev));
        }, 4000);
    }, []);

    useEffect(() => {
        return () => {
            if (highlightTimerRef.current !== null) {
                window.clearTimeout(highlightTimerRef.current);
            }
        };
    }, []);

    const handleManualPageChange = useCallback((updater: number | ((prev: number) => number)) => {
        manualPaginationRef.current = true;
        setIsLocatingItem(false);
        setCurrentPage(updater);
    }, []);

    const toggleFilter = useCallback((f: 'critical' | 'warning') => {
        setActiveFilter(prev => prev === f ? null : f);
        setCurrentPage(1);
    }, []);
    const handleHelpClick = useCallback((id: string) => {
        setActiveHelpId(id);
        setIsHelpOpen(true);
    }, []);

    const handleCloseHelp = useCallback(() => {
        setIsHelpOpen(false);
    }, []);

    const requestCounter = React.useRef(0);
    const summaryRequestCounter = React.useRef(0);

    const fetchSummary = useCallback((projectId: number | null, sprintId: number | null) => {
        const currentSummaryRequestId = ++summaryRequestCounter.current;
        setSummaryLoading(true);

        compliance.getSummary(projectId, sprintId)
            .then(data => {
                if (summaryRequestCounter.current === currentSummaryRequestId) setSummary(data);
            })
            .catch(err => {
                console.error("Failed to fetch compliance summary:", err);
                toast.error("Failed to load compliance summary");
            })
            .finally(() => {
                if (summaryRequestCounter.current === currentSummaryRequestId) setSummaryLoading(false);
            });
    }, []);

    const fetchData = useCallback((projectId: number | null, sprintId: number | null, workItemId: string | null = null, page: number = 1, pageSize: number = 10, severity: 'critical' | 'warning' | null = null) => {
        const queryKey = `${projectId ?? ''}|${sprintId ?? ''}|${workItemId ?? ''}|${page}|${pageSize}|${severity ?? ''}`;
        const currentRequestId = ++requestCounter.current;

        setLoading(true);
        setTargetPage(undefined);

        // Always use workItemId if provided in URL to ensure the specific flag is fetched
        const effectiveWorkItemId = workItemId;
        compliance.listFlags(projectId, sprintId, effectiveWorkItemId, page, pageSize, severity)
            .then(res => {
                if (requestCounter.current === currentRequestId) {
                    if (res && res.data && Array.isArray(res.data)) {
                        setFlags(res.data);
                        setTotalPages(res.total_pages || 1);
                        setTotalCount(res.total_count || res.data.length);
                        setTargetPage(res.target_page !== undefined ? res.target_page : undefined);
                    } else if (Array.isArray(res)) {
                        setFlags(res);
                        setTotalPages(1);
                        setTotalCount(res.length);
                        setTargetPage(undefined);
                    } else {
                        setFlags([]);
                        setTotalPages(1);
                        setTotalCount(0);
                        setTargetPage(undefined);
                    }
                    setLoadedQueryKey(queryKey);
                }
            })
            .catch(err => {
                console.error("Failed to fetch compliance flags:", err);
                toast.error("Failed to load compliance flags");
                if (requestCounter.current === currentRequestId) {
                    setLoadedQueryKey(queryKey);
                }
            })
            .finally(() => {
                if (requestCounter.current === currentRequestId) setLoading(false);
            });
    }, []);

    const expectedQueryKey = `${selectedProjectId ?? ''}|${selectedSprintId ?? ''}|${workItemId ?? ''}|${currentPage}|${pageSize}|${activeFilter ?? ''}`;
    const isPendingWorkItemSwitch = Boolean(workItemId && !paramPage && loadedQueryKey.split('|')[2] !== workItemId);

    // Fetch KPI summary only when project or sprint changes (avoids KPI card flicker while paginating)
    useEffect(() => {
        fetchSummary(selectedProjectId, selectedSprintId);
    }, [selectedProjectId, selectedSprintId, fetchSummary]);

    // Refetch flags whenever project, sprint, activeFilter, page, or page size changes
    useEffect(() => {
        fetchData(selectedProjectId, selectedSprintId, workItemId, currentPage, pageSize, activeFilter);
    }, [selectedProjectId, selectedSprintId, workItemId, currentPage, pageSize, activeFilter, fetchData]);

    useEffect(() => {
        const handleNotificationFocus = (event: Event) => {
            const customEvent = event as CustomEvent<{ link?: string }>;
            if (customEvent.detail?.link?.startsWith('/compliance')) {
                manualPaginationRef.current = false;
                autoNavigatedKeyRef.current = null;
                clearCardHighlight();
                const hasTargetOnCurrentPage = workItemId
                    ? flags.some((f) => f.work_item_id?.toString() === workItemId)
                    : false;
                if (workItemId && !paramPage && !hasTargetOnCurrentPage && currentPage !== 1) {
                    setIsLocatingItem(true);
                    setCurrentPage(1);
                }
                setFocusTrigger((prev) => prev + 1);
            }
        };

        window.addEventListener('dmt:notification-focus', handleNotificationFocus);
        return () => window.removeEventListener('dmt:notification-focus', handleNotificationFocus);
    }, [clearCardHighlight, workItemId, paramPage, flags, currentPage]);

    useEffect(() => {
        setSelectedProjectId(paramProjectId ? Number(paramProjectId) : null);
        setSelectedSprintId(paramSprintId ? Number(paramSprintId) : null);
        if (paramPage) {
            setCurrentPage(Number(paramPage));
        } else if (workItemId) {
            setCurrentPage(1);
        }
        if (paramPageSize) setPageSize(Number(paramPageSize));
        if (workItemId) {
            setActiveFilter(null);
        }
        clearCardHighlight();
        autoNavigatedKeyRef.current = null;
        manualPaginationRef.current = false;
        setIsLocatingItem(Boolean(workItemId && !paramPage));
    }, [workItemId, paramProjectId, paramSprintId, paramPage, paramPageSize, clearCardHighlight]);

    // Navigate to the page containing workItemId (if needed) and scroll/highlight the matching card
    useEffect(() => {
        if (!workItemId || manualPaginationRef.current) {
            setIsLocatingItem(false);
            return;
        }
        if (loading || loadedQueryKey !== expectedQueryKey) return;

        const navKey = `${workItemId}|${selectedProjectId ?? ''}|${selectedSprintId ?? ''}|${pageSize}|${activeFilter ?? ''}`;
        const strictFlag = flags.find(f => f.work_item_id?.toString() === workItemId);

        if (!strictFlag && !paramPage && autoNavigatedKeyRef.current !== navKey) {
            if (targetPage !== undefined) {
                if (typeof targetPage === 'number' && targetPage >= 1 && targetPage <= totalPages && targetPage !== currentPage) {
                    autoNavigatedKeyRef.current = navKey;
                    setIsLocatingItem(true);
                    setCurrentPage(targetPage);
                    return;
                }
                autoNavigatedKeyRef.current = navKey;
            } else if (currentPage < totalPages) {
                setIsLocatingItem(true);
                setCurrentPage(prev => prev + 1);
                return;
            } else {
                autoNavigatedKeyRef.current = navKey;
            }
        }

        if (strictFlag) {
            autoNavigatedKeyRef.current = navKey;
        }
        setIsLocatingItem(false);

        let scrollTimer: number | null = null;
        let retryCount = 0;

        const escapeSelectorValue = (value: string): string => {
            if (typeof CSS !== 'undefined' && typeof CSS.escape === 'function') {
                return CSS.escape(value);
            }
            return value.replace(/[^a-zA-Z0-9_-]/g, '\\$&');
        };

        const attemptScroll = () => {
            if (loading) return;

            let targetFlag = strictFlag;

            // Only run fuzzy title/message matching if strict work_item_id match failed after checking pages
            if (!targetFlag && (nTitle || nMessage)) {
                const sanitize = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, '');
                const sNTitle = sanitize(nTitle);
                const sNMessage = sanitize(nMessage);

                const matchFlag = (f: ComplianceFlag) => {
                    const sTitle = sanitize(f.work_item_title);
                    return sTitle.length > 3 && (sNTitle.includes(sTitle) || sNMessage.includes(sTitle));
                };

                targetFlag = flags.find(matchFlag);
            }

            if (!targetFlag && nTitle) {
                const numbersInTitle = nTitle.match(/\d+/g);
                if (numbersInTitle) {
                    const extractedId = numbersInTitle[0];
                    targetFlag = flags.find(f => f.work_item_title.includes(extractedId));
                }
            }

            const searchId = targetFlag ? targetFlag.work_item_id : workItemId;
            let element: HTMLElement | null = null;

            if (targetFlag) {
                element = document.getElementById(`work-item-${targetFlag.work_item_id}-${targetFlag.id}`);
            }
            if (!element && searchId) {
                element = document.getElementById(`work-item-${searchId}`);
            }
            if (!element && searchId) {
                // Include trailing '-' so prefix 'work-item-12-' never matches 'work-item-123-...'
                element = document.querySelector(`[id^="work-item-${escapeSelectorValue(String(searchId))}-"]`) as HTMLElement | null;
            }

            if (element) {
                element.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
                triggerCardHighlight(element.id);
            } else if (retryCount < 6) {
                retryCount++;
                scrollTimer = window.setTimeout(attemptScroll, 500);
            }
        };

        scrollTimer = window.setTimeout(attemptScroll, 500);

        return () => {
            if (scrollTimer) window.clearTimeout(scrollTimer);
        };
    }, [loading, loadedQueryKey, expectedQueryKey, flags, workItemId, nTitle, nMessage, currentPage, totalPages, targetPage, paramPage, selectedProjectId, selectedSprintId, pageSize, activeFilter, focusTrigger, triggerCardHighlight]);

    // When project changes, SprintSelector auto-selects latest sprint via onSelect callback
    const handleProjectChange = useCallback((projectId: number | null) => {
        setSelectedProjectId(projectId);
        setSelectedSprintId(null);
        setCurrentPage(1);
    }, []);

    /**
     * Format an ISO timestamp in UTC so card dates match the API's UTC timestamps.
     */
    const formatDateTime = (dateString: string): string => {
        try {
            const raw = dateString.trim();
            const hasTimezone = /(?:Z|GMT|[+-]\d{2}:?\d{2})$/i.test(raw);
            let normalized = raw;
            if (!hasTimezone) {
                normalized = `${raw.replace(' ', 'T')}Z`;
            }

            const date = new Date(normalized);
            if (Number.isNaN(date.getTime())) {
                return dateString;
            }

            return new Intl.DateTimeFormat('en-US', {
                month: 'short',
                day: 'numeric',
                year: 'numeric',
                hour: 'numeric',
                minute: '2-digit',
                hour12: true,
                timeZone: 'UTC',
            }).format(date);
        } catch {
            return dateString;
        }
    };

    const KpiSkeleton = () => (
        <div className="h-8 w-20 bg-muted rounded-lg animate-pulse" />
    );

    return (
        <div className="h-full w-full bg-background px-2.5 sm:px-4 lg:px-6 pt-0 pb-2 sm:pb-3 selection:bg-primary/30 flex flex-col overflow-y-auto md:overflow-hidden">
            <div className="max-w-7xl mx-auto w-full md:h-full flex flex-col gap-3 sm:gap-4 min-w-0 md:min-h-0">
                <header className="sticky top-0 z-20 bg-background/95 backdrop-blur-md border-b border-border py-2.5 sm:py-3 px-0 flex flex-col md:flex-row justify-between items-start md:items-center gap-3 shrink-0 transition-all">
                    <div className="min-w-0 w-full md:w-auto">
                        <h1 className="text-lg sm:text-xl md:text-2xl font-extrabold text-foreground tracking-tight flex items-center gap-2">
                            <span>Compliance Flags</span>
                            <button
                                onClick={(e) => { e.stopPropagation(); handleHelpClick('dmt_rules'); }}
                                className="text-muted-foreground/50 hover:text-primary transition-colors focus:outline-none cursor-pointer shrink-0"
                                title="Learn more about DMT compliance rules"
                            >
                                <HelpCircle size={17} />
                            </button>
                        </h1>
                        <p className="text-muted-foreground text-[11px] sm:text-xs font-medium mt-0.5">Active DMT violations requiring attention across your projects.</p>
                    </div>
                    <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 w-full md:w-auto shrink-0">
                        {selectedProjectId !== null && (
                            <div className="w-full sm:w-auto min-w-0">
                                <SprintSelector
                                    projectId={selectedProjectId}
                                    selectedSprintId={selectedSprintId}
                                    onSelect={(sprintId) => {
                                        setSelectedSprintId(sprintId);
                                        setCurrentPage(1);
                                    }}
                                    autoSelectLatest={!workItemId && !paramSprintId}
                                    className="w-full sm:w-48 text-xs sm:text-sm h-9 sm:h-10"
                                    wrapperClassName="w-full sm:w-auto"
                                    popoverAlign="left"
                                />
                            </div>
                        )}
                        <div className="w-full sm:w-auto min-w-0">
                            <ProjectSelector
                                selectedProjectId={selectedProjectId}
                                onSelect={handleProjectChange}
                                className="w-full sm:w-auto"
                                buttonClassName="w-full sm:w-56 h-9 sm:h-10 text-xs sm:text-sm"
                            />
                        </div>
                    </div>
                </header>

                {/* KPI Overview — all data from backend /api/compliance-summary/ */}
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-2 sm:gap-3 shrink-0 items-stretch">
                    {/* Card 1: Overall Health */}
                    <Card className="p-2.5 sm:p-3.5 bg-card border-2 border-primary hover:ring-2 hover:ring-inset hover:ring-primary shadow-sm transition-all duration-300 group rounded-xl h-full min-h-[112px] sm:min-h-[120px] flex flex-col justify-between">
                        <div className="flex items-start justify-between mb-1 gap-1 min-w-0 min-h-[26px] sm:min-h-[28px]">
                            <div className="w-7 h-7 sm:w-8 sm:h-8 rounded-lg bg-green/10 flex items-center justify-center text-green border border-green/20 shrink-0">
                                <ShieldCheck size={15} />
                            </div>
                            <div className="flex items-center gap-1 min-w-0 justify-end flex-wrap text-right">
                                <span className="text-[9px] sm:text-[10px] font-black uppercase tracking-tight sm:tracking-widest text-muted-foreground text-right break-words whitespace-normal leading-tight">Overall Health</span>
                                <button
                                    onClick={(e) => { e.stopPropagation(); handleHelpClick('dmt_compliance'); }}
                                    className="text-muted-foreground/50 hover:text-primary transition-colors focus:outline-none cursor-pointer shrink-0"
                                    title="Learn more about this metric"
                                >
                                    <HelpCircle size={13} />
                                </button>
                            </div>
                        </div>
                        <div className="flex-1 flex items-center my-0.5">
                            {summaryLoading ? <KpiSkeleton /> : (
                                <div className="text-xl sm:text-2xl font-black text-foreground">
                                    {summary?.overall_health ?? '—'}<span className="text-xs text-green/50 -ml-0.5">%</span>
                                </div>
                            )}
                        </div>
                        <p className="text-[9px] text-muted-foreground font-bold uppercase tracking-tight sm:tracking-wider break-words whitespace-normal leading-tight min-h-[22px] flex items-center">
                            Project compliance rate
                        </p>
                    </Card>

                    {/* Card 2: Critical */}
                    <div
                        onClick={() => toggleFilter('critical')}
                        className="cursor-pointer select-none h-full flex flex-col"
                    >
                        <Card className={`p-2.5 sm:p-3.5 bg-card transition-all duration-300 group rounded-xl h-full min-h-[112px] sm:min-h-[120px] flex flex-col justify-between ${activeFilter === 'critical'
                            ? 'border-destructive ring-2 ring-destructive/30 shadow-md'
                            : 'border-2 border-primary hover:ring-2 hover:ring-inset hover:ring-primary shadow-sm'
                            }`}>
                            <div className="flex items-start justify-between mb-1 gap-1 min-w-0 min-h-[26px] sm:min-h-[28px]">
                                <div className="w-7 h-7 sm:w-8 sm:h-8 rounded-lg bg-destructive/10 flex items-center justify-center text-destructive border border-destructive/20 shrink-0">
                                    <AlertCircle size={15} />
                                </div>
                                <div className="flex items-center gap-1 min-w-0 justify-end flex-wrap text-right">
                                    <span className="text-[9px] sm:text-[10px] font-black uppercase tracking-tight sm:tracking-widest text-muted-foreground text-right break-words whitespace-normal leading-tight">Critical</span>
                                    <button
                                        onClick={(e) => { e.stopPropagation(); handleHelpClick('critical_violations'); }}
                                        className="text-muted-foreground/50 hover:text-primary transition-colors focus:outline-none cursor-pointer shrink-0"
                                        title="Learn more about this metric"
                                    >
                                        <HelpCircle size={13} />
                                    </button>
                                </div>
                            </div>
                            <div className="flex-1 flex items-center my-0.5">
                                {summaryLoading ? <KpiSkeleton /> : (
                                    <div className="text-xl sm:text-2xl font-black text-destructive">
                                        {summary?.critical_count ?? flags.filter(f => f.severity === 'critical').length}
                                    </div>
                                )}
                            </div>
                            <p className="text-[9px] text-muted-foreground font-bold uppercase tracking-tight sm:tracking-wider break-words whitespace-normal leading-tight min-h-[22px] flex items-center">
                                {activeFilter === 'critical' ? 'Click to clear filter' : 'Click to filter'}
                            </p>
                        </Card>
                    </div>

                    {/* Card 3: Warnings */}
                    <div
                        onClick={() => toggleFilter('warning')}
                        className="cursor-pointer select-none h-full flex flex-col"
                    >
                        <Card className={`p-2.5 sm:p-3.5 bg-card transition-all duration-300 group rounded-xl h-full min-h-[112px] sm:min-h-[120px] flex flex-col justify-between ${activeFilter === 'warning'
                            ? 'border-warning ring-2 ring-warning/30 shadow-md'
                            : 'border-2 border-primary hover:ring-2 hover:ring-inset hover:ring-primary shadow-sm'
                            }`}>
                            <div className="flex items-start justify-between mb-1 gap-1 min-w-0 min-h-[26px] sm:min-h-[28px]">
                                <div className="w-7 h-7 sm:w-8 sm:h-8 rounded-lg bg-warning/10 flex items-center justify-center text-warning border border-warning/20 shrink-0">
                                    <Activity size={15} />
                                </div>
                                <div className="flex items-center gap-1 min-w-0 justify-end flex-wrap text-right">
                                    <span className="text-[9px] sm:text-[10px] font-black uppercase tracking-tight sm:tracking-widest text-muted-foreground text-right break-words whitespace-normal leading-tight">Warnings</span>
                                    <button
                                        onClick={(e) => { e.stopPropagation(); handleHelpClick('warnings'); }}
                                        className="text-muted-foreground/50 hover:text-primary transition-colors focus:outline-none cursor-pointer shrink-0"
                                        title="Learn more about this metric"
                                    >
                                        <HelpCircle size={13} />
                                    </button>
                                </div>
                            </div>
                            <div className="flex-1 flex items-center my-0.5">
                                {summaryLoading ? <KpiSkeleton /> : (
                                    <div className="text-xl sm:text-2xl font-black text-warning">
                                        {summary?.warning_count ?? flags.filter(f => f.severity === 'warning').length}
                                    </div>
                                )}
                            </div>
                            <p className="text-[9px] text-muted-foreground font-bold uppercase tracking-tight sm:tracking-wider break-words whitespace-normal leading-tight min-h-[22px] flex items-center">
                                {activeFilter === 'warning' ? 'Click to clear filter' : 'Click to filter'}
                            </p>
                        </Card>
                    </div>

                    {/* Card 4: Compliant Items */}
                    <Card className="p-2.5 sm:p-3.5 bg-card border-2 border-primary hover:ring-2 hover:ring-inset hover:ring-primary shadow-sm transition-all duration-300 group rounded-xl h-full min-h-[112px] sm:min-h-[120px] flex flex-col justify-between">
                        <div className="flex items-start justify-between mb-1 gap-1 min-w-0 min-h-[26px] sm:min-h-[28px]">
                            <div className="w-7 h-7 sm:w-8 sm:h-8 rounded-lg bg-primary/10 flex items-center justify-center text-primary border border-primary/20 shrink-0">
                                <CheckCircle2 size={15} />
                            </div>
                            <div className="flex items-center gap-1 min-w-0 justify-end flex-wrap text-right">
                                <span className="text-[9px] sm:text-[10px] font-black uppercase tracking-tight sm:tracking-widest text-muted-foreground text-right break-words whitespace-normal leading-tight">Compliant Items</span>
                                <button
                                    onClick={(e) => { e.stopPropagation(); handleHelpClick('compliant_items'); }}
                                    className="text-muted-foreground/50 hover:text-primary transition-colors focus:outline-none cursor-pointer shrink-0"
                                    title="Learn more about this metric"
                                >
                                    <HelpCircle size={13} />
                                </button>
                            </div>
                        </div>
                        <div className="flex-1 flex items-center my-0.5">
                            {summaryLoading ? <KpiSkeleton /> : (
                                <div className="text-xl sm:text-2xl font-black text-foreground flex items-baseline flex-wrap">
                                    {summary?.compliant_items ?? '—'}
                                    {summary && (
                                        <span className="text-[11px] sm:text-xs text-muted-foreground font-medium ml-1 break-words whitespace-normal">/ {summary.total_items}</span>
                                    )}
                                </div>
                            )}
                        </div>
                        <p className="text-[9px] text-muted-foreground font-bold uppercase tracking-tight sm:tracking-wider break-words whitespace-normal leading-tight min-h-[22px] flex items-center">
                            Work items passing DMT
                        </p>
                    </Card>
                </div>

                <div className="flex-1 md:min-h-0 flex flex-col gap-2 min-w-0">
                    <div className="flex items-center justify-between flex-wrap gap-2 shrink-0 pt-1">
                        <h2 className="text-sm sm:text-base lg:text-lg font-black flex items-center gap-1.5 sm:gap-2 text-foreground/90 flex-wrap">
                            <Activity size={16} className="text-primary shrink-0" />
                            <span>Active Violations</span>
                            {activeFilter && (
                                <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${activeFilter === 'critical'
                                    ? 'bg-destructive/10 text-destructive border-destructive/30'
                                    : 'bg-warning/10 text-warning border-warning/30'
                                    }`}>
                                    {activeFilter === 'critical' ? 'Critical only' : 'Warnings only'}
                                </span>
                            )}
                            <button
                                onClick={(e) => { e.stopPropagation(); handleHelpClick('active_violations'); }}
                                className="text-muted-foreground/50 hover:text-primary transition-colors focus:outline-none cursor-pointer shrink-0"
                                title="Learn more about this section"
                            >
                                <HelpCircle size={14} />
                            </button>
                        </h2>
                        {activeFilter && (
                            <button
                                onClick={() => {
                                    setActiveFilter(null);
                                    setCurrentPage(1);
                                }}
                                className="text-[11px] font-semibold text-muted-foreground hover:text-foreground transition-colors px-2.5 py-1 rounded-md border border-border hover:border-foreground/30 bg-muted shrink-0 cursor-pointer"
                            >
                                Clear filter
                            </button>
                        )}
                    </div>
                    <div className="flex-1 md:min-h-0 overflow-y-auto space-y-3 px-2.5 py-2 sm:px-3.5 sm:py-3 chart-scrollbar">
                        {loading || isLocatingItem || isPendingWorkItemSwitch ? (
                            <div className="flex flex-col gap-2.5">
                                {(isLocatingItem || isPendingWorkItemSwitch) && (
                                    <div className="flex items-center justify-center gap-2.5 py-3 px-4 rounded-xl bg-primary/5 border border-primary/20 text-primary text-xs sm:text-sm font-semibold">
                                        <div className="w-4 h-4 rounded-full border-2 border-primary/30 border-t-primary animate-spin shrink-0" />
                                        <span>Locating compliance violation...</span>
                                    </div>
                                )}
                                {[1, 2, 3].map(i => (
                                    <div key={i} className="h-20 w-full bg-muted border border-border rounded-xl animate-pulse" />
                                ))}
                            </div>
                        ) : (() => {
                            const visibleFlags = activeFilter ? flags.filter(f => f.severity === activeFilter) : flags;
                            if (visibleFlags.length === 0) {
                                if (activeFilter) {
                                    return (
                                        <div className="p-6 text-center bg-muted/30 rounded-xl border border-border">
                                            <p className="text-muted-foreground text-sm font-medium">
                                                No {activeFilter} violations in this sprint.
                                            </p>
                                        </div>
                                    );
                                }

                                return (
                                    <div className="p-8 text-center bg-green/5 rounded-2xl border border-green/20 shadow-inner">
                                        <div className="w-12 h-12 bg-green/10 rounded-full flex items-center justify-center mx-auto mb-3 border border-green/20">
                                            <CheckCircle className="text-green" size={24} />
                                        </div>
                                        <h3 className="text-lg font-black text-foreground tracking-tight">Compliance Maintained</h3>
                                        <p className="text-emerald-800 dark:text-emerald-300 mt-1 text-xs font-medium">No active compliance violations detected for this context.</p>
                                    </div>
                                );
                            }

                            return visibleFlags.map((flag) => {
                                const cardId = `work-item-${flag.work_item_id}-${flag.id}`;
                                const isHighlighted = highlightedCardId === cardId;
                                const cardClassName = isHighlighted
                                    ? 'p-3 sm:p-4 bg-none bg-accent/20 border-2 border-accent ring-4 ring-accent/50 shadow-lg transition-all duration-500 group rounded-xl scroll-my-3'
                                    : 'p-3 sm:p-4 bg-card border-2 border-primary hover:ring-2 hover:ring-inset hover:ring-primary shadow-sm transition-all group rounded-xl scroll-my-3';
                                return (
                                <Card key={flag.id} id={cardId} className={cardClassName}>
                                    <div className="space-y-2.5">
                                        <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
                                            <span className={`px-2 py-0.5 rounded-full text-[9px] font-black uppercase tracking-wider shrink-0 ${flag.severity === 'critical' ? 'bg-destructive text-destructive-foreground' : 'bg-warning text-warning-foreground'
                                                }`}>
                                                {flag.severity}
                                            </span>
                                            <span className="flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-muted text-muted-foreground text-[9px] font-black uppercase tracking-wider border border-border max-w-full break-words whitespace-normal text-left">
                                                <Folder size={10} className="shrink-0" />
                                                <span className="break-words">{flag.project_name}</span>
                                            </span>
                                            <span className="flex items-center gap-1 text-muted-foreground text-[10px] font-bold uppercase tracking-tight bg-muted px-2.5 py-0.5 rounded-full shrink-0">
                                                <Calendar size={11} className="text-primary shrink-0" />
                                                <span>{formatDateTime(flag.created_at)}</span>
                                            </span>
                                            {flag.fixed_later && flag.violations_cleared_at && (
                                                <span className="flex items-center gap-1 text-[10px] font-bold uppercase tracking-tight bg-green text-white px-2.5 py-0.5 rounded-full border border-green shadow-sm max-w-full break-words whitespace-normal text-left shrink-0">
                                                    <CheckCircle size={11} className="shrink-0" />
                                                    <span className="break-words">Fixed: {formatDateTime(flag.violations_cleared_at)}</span>
                                                </span>
                                            )}
                                        </div>
                                        <div className="space-y-1">
                                            <h3 className="text-sm sm:text-base lg:text-lg font-black text-primary transition-colors tracking-tight leading-snug break-words whitespace-normal [overflow-wrap:anywhere]">
                                                {flag.work_item_title}
                                            </h3>
                                            <p className="text-muted-foreground text-[11px] sm:text-xs font-medium flex items-center gap-1.5 flex-wrap leading-relaxed">
                                                <span>Violation:</span>
                                                <span className="text-foreground font-bold bg-muted px-2 py-0.5 rounded border border-border break-words whitespace-normal [overflow-wrap:anywhere]">
                                                    {FLAG_TYPE_LABELS[flag.flag_type] || flag.flag_type}
                                                </span>
                                            </p>
                                        </div>
                                        <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
                                            {(flag.assignee_names?.length ? flag.assignee_names : [flag.assignee_name]).map((name, i) => (
                                                <div key={i} className="flex items-start sm:items-center gap-1.5 text-muted-foreground text-xs bg-muted/50 px-2 sm:px-2.5 py-1 rounded-lg border border-border shadow-inner max-w-full">
                                                    <div className="w-3.5 h-3.5 rounded-full bg-primary/20 flex items-center justify-center shrink-0 mt-0.5 sm:mt-0">
                                                        <User size={9} className="text-primary" />
                                                    </div>
                                                    <span className="font-bold text-foreground/80 text-[10px] sm:text-[11px] break-words whitespace-normal leading-tight">{name}</span>
                                                </div>
                                            ))}
                                            {flag.responsible_name && (
                                                <div className="flex items-start sm:items-center gap-1.5 text-muted-foreground text-xs bg-amber-500/10 px-2 sm:px-2.5 py-1 rounded-lg border border-amber-500/30 shadow-inner max-w-full">
                                                    <div className="w-3.5 h-3.5 rounded-full bg-amber-500/20 flex items-center justify-center shrink-0 mt-0.5 sm:mt-0">
                                                        <User size={9} className="text-amber-500" />
                                                    </div>
                                                    <span className="font-bold text-foreground/80 text-[10px] sm:text-[11px] break-words whitespace-normal leading-tight">
                                                        Responsible {flag.responsible_role}: <span className="text-amber-600 dark:text-amber-400 break-words">{flag.responsible_name}</span>
                                                    </span>
                                                </div>
                                            )}
                                        </div>
                                    </div>
                                </Card>
                                );
                            });
                        })()}
                    </div>
                </div>

                {/* Pagination Controls */}
                {!loading && !isLocatingItem && !isPendingWorkItemSwitch && (totalPages > 1 || totalCount > 10) && (
                    <div className="flex flex-col sm:flex-row items-center justify-between gap-3 py-2.5 px-3 sm:px-4 bg-card border border-border rounded-xl shadow-sm shrink-0 mt-1">
                        <div className="flex items-center justify-between sm:justify-start gap-2 w-full sm:w-auto text-xs">
                            <span className="text-muted-foreground shrink-0">Rows per page</span>
                            <select
                                value={pageSize}
                                onChange={(e) => {
                                    setPageSize(Number(e.target.value));
                                    setCurrentPage(1);
                                }}
                                className="bg-muted border border-border text-foreground rounded-md px-2 py-1 text-xs font-medium focus:outline-none focus:ring-2 focus:ring-primary/40 transition cursor-pointer"
                            >
                                <option value={10}>10</option>
                                <option value={20}>20</option>
                                <option value={50}>50</option>
                                <option value={100}>100</option>
                            </select>
                            <span className="text-muted-foreground ml-1 sm:ml-2 border-l border-border pl-2 sm:pl-3 shrink-0">
                                Total {totalCount} items
                            </span>
                        </div>
                        <div className="flex items-center justify-center gap-1 w-full sm:w-auto flex-wrap">
                            <button
                                onClick={() => handleManualPageChange(1)}
                                disabled={currentPage === 1}
                                className="p-1 sm:p-1.5 bg-muted hover:bg-accent disabled:opacity-50 text-muted-foreground hover:text-foreground rounded-md transition cursor-pointer disabled:cursor-not-allowed"
                                title="First Page"
                            >
                                <ChevronsLeft size={14} />
                            </button>
                            <button
                                onClick={() => handleManualPageChange(p => Math.max(1, p - 1))}
                                disabled={currentPage === 1}
                                className="p-1 sm:p-1.5 bg-muted hover:bg-accent disabled:opacity-50 text-muted-foreground hover:text-foreground rounded-md transition cursor-pointer disabled:cursor-not-allowed"
                                title="Previous Page"
                            >
                                <ChevronLeft size={14} />
                            </button>
                            <div className="flex items-center gap-1 px-0.5 sm:px-1">
                                {Array.from({ length: Math.min(5, totalPages) }, (_, i) => {
                                    let pageNum = currentPage;
                                    if (totalPages <= 5) pageNum = i + 1;
                                    else if (currentPage <= 3) pageNum = i + 1;
                                    else if (currentPage >= totalPages - 2) pageNum = totalPages - 4 + i;
                                    else pageNum = currentPage - 2 + i;

                                    if (pageNum < 1 || pageNum > totalPages) return null;

                                    return (
                                        <button
                                            key={pageNum}
                                            onClick={() => handleManualPageChange(pageNum)}
                                            className={`min-w-[26px] sm:min-w-[28px] h-6 sm:h-7 px-1 sm:px-1.5 rounded-full flex items-center justify-center text-xs font-bold transition border cursor-pointer ${currentPage === pageNum ? 'bg-primary text-primary-foreground border-primary shadow-sm' : 'text-muted-foreground border-transparent hover:bg-muted hover:border-border'}`}
                                        >
                                            {pageNum}
                                        </button>
                                    );
                                })}
                                {totalPages > 5 && currentPage < totalPages - 2 && (
                                    <>
                                        <span className="text-muted-foreground px-0.5 text-xs font-bold">...</span>
                                        <button
                                            onClick={() => handleManualPageChange(totalPages)}
                                            className="min-w-[26px] sm:min-w-[28px] h-6 sm:h-7 px-1 sm:px-1.5 rounded-full flex items-center justify-center text-xs font-bold text-muted-foreground border border-transparent hover:bg-muted hover:border-border transition cursor-pointer"
                                        >
                                            {totalPages}
                                        </button>
                                    </>
                                )}
                            </div>

                            <button
                                onClick={() => handleManualPageChange(p => Math.min(totalPages, p + 1))}
                                disabled={currentPage === totalPages}
                                className="p-1 sm:p-1.5 bg-muted hover:bg-accent disabled:opacity-50 text-muted-foreground hover:text-foreground rounded-md transition cursor-pointer disabled:cursor-not-allowed"
                                title="Next Page"
                            >
                                <ChevronRight size={14} />
                            </button>
                            <button
                                onClick={() => handleManualPageChange(totalPages)}
                                disabled={currentPage === totalPages}
                                className="p-1 sm:p-1.5 bg-muted hover:bg-accent disabled:opacity-50 text-muted-foreground hover:text-foreground rounded-md transition cursor-pointer disabled:cursor-not-allowed"
                                title="Last Page"
                            >
                                <ChevronsRight size={14} />
                            </button>
                        </div>
                    </div>
                )}

            </div>

            <HelpSidebar
                isOpen={isHelpOpen}
                onClose={handleCloseHelp}
                activeTermId={activeHelpId}
            />
        </div>
    );
}
