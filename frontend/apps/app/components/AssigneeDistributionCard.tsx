'use client';
import React from 'react';
import { Users, Clock, CheckCircle2, CircleDashed, Loader2, UserCheck, AlertTriangle, HelpCircle } from 'lucide-react';
import { AssigneeEntry } from '../hooks/useDashboardData';
import { WorkloadWarning } from '@dmt/api';

interface Props {
    assignees: AssigneeEntry[];
    loading?: boolean;
    sprintRangeLabel?: string;
    warnings?: WorkloadWarning[];
    useAllocation?: boolean;
    /** Opens the help sidebar on this card's term (same ⓘ as the KPI cards); no button when omitted. */
    onHelpClick?: (id: string) => void;
}

function getInitials(name: string): string {
    return name
        .split(' ')
        .map((n) => n[0])
        .join('')
        .toUpperCase()
        .slice(0, 2);
}

// Deterministic pastel color from name string
function avatarColor(name: string): string {
    const colors = [
        '#6366f1', '#8b5cf6', '#ec4899', '#f59e0b',
        '#10b981', '#3b82f6', '#ef4444', '#14b8a6',
    ];
    let hash = 0;
    for (let i = 0; i < name.length; i++) hash = name.charCodeAt(i) + ((hash << 5) - hash);
    return colors[Math.abs(hash) % colors.length];
}

function getSeniorityBadge(seniority?: string) {
    if (!seniority) return null;
    const s = seniority.toLowerCase();
    switch (s) {
        case 'junior':
            return {
                label: 'Junior',
                className: 'bg-blue-500/10 text-blue-400 border-blue-500/20',
            };
        case 'senior':
            return {
                label: 'Senior',
                className: 'bg-purple-500/10 text-purple-400 border-purple-500/20',
            };
        case 'mid':
        default:
            return {
                label: 'Mid',
                className: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20',
            };
    }
}

export function AssigneeDistributionCard({ assignees, loading, sprintRangeLabel = 'Last 5 sprints', warnings, useAllocation, onHelpClick }: Props) {
    if (loading) {
        return (
            <div className="bg-card/60 backdrop-blur border border-border rounded-2xl p-6 flex items-center justify-center h-48">
                <Loader2 className="w-6 h-6 text-primary animate-spin" />
            </div>
        );
    }

    if (!assignees || assignees.length === 0) return null;

    const isWarningVisible = React.useCallback(
        (person: AssigneeEntry) => {
            // If "Use Allocation" is OFF in Workload Settings, never display the warning icon, regardless of has_allocation
            if (person.use_allocation === false || useAllocation === false) {
                return false;
            }
            // Show a warning icon next to the member's name or status only when has_allocation === false
            return person.has_allocation === false;
        },
        [useAllocation]
    );

    // Ensure unique items by email to prevent duplicate key errors in UI
    const seenEmails = new Set<string>();
    const uniqueAssignees = assignees.filter((a) => {
        if (!a.email || seenEmails.has(a.email)) return false;
        seenEmails.add(a.email);
        return true;
    });

    if (uniqueAssignees.length === 0) return null;

    // Sort by total workload descending (to do + in progress + completed): the same count the
    // workload status and the badge tooltip use, so the ranking matches the status.
    const sortedAssignees = [...uniqueAssignees].sort((a, b) => {
        if (b.total !== a.total) return b.total - a.total;
        return b.completed - a.completed; // tiebreak: more completed = higher rank
    });

    // maxTotal uses the same metric as barWidth: total
    const maxTotal = Math.max(...sortedAssignees.map((a) => a.total), 1);

    return (
        <div className="bg-card/60 backdrop-blur border border-border rounded-xl sm:rounded-2xl p-3.5 sm:p-5 md:p-6 w-full min-w-0">
            {/* Header */}
            <div className="flex flex-wrap items-center justify-between gap-2 mb-4 sm:mb-5">
                <div className="flex items-center gap-2 min-w-0">
                    <Users className="text-primary w-5 h-5 shrink-0" />
                    <h2 className="text-base sm:text-lg md:text-xl font-bold text-foreground truncate">Team Workload</h2>
                    {onHelpClick && (
                        <button
                            onClick={(e) => {
                                e.stopPropagation();
                                onHelpClick('team_workload');
                            }}
                            className="text-muted-foreground/50 hover:text-primary transition-colors focus:outline-none cursor-pointer shrink-0"
                            title="Learn more about this metric"
                        >
                            <HelpCircle size={15} />
                        </button>
                    )}
                </div>
                <div className="flex items-center gap-2.5 flex-wrap">
                    <span className="text-[0.625rem] uppercase font-bold text-muted-foreground tracking-wider">{sprintRangeLabel}</span>
                    <span className="text-xs text-muted-foreground">{uniqueAssignees.length} member{uniqueAssignees.length !== 1 ? 's' : ''}</span>
                </div>
            </div>

            <div className="space-y-3.5 sm:space-y-4">
                {sortedAssignees.map((person) => {
                    const color = avatarColor(person.name);
                    const barWidth = Math.round((person.total / maxTotal) * 100);
                    const todoCount = getTodoCount(person);

                    const seniorityBadge = getSeniorityBadge(person.seniority || 'mid');

                    let workloadStatus: { label: string; className: string } | null = null;
                    let barColor = color;

                    // Status comes exclusively from the API (workload_status).
                    // Per api-contract: do NOT compute status on the frontend - the backend
                    // applies Company Baseline Min/Max, seniority weights and allocation.
                    const apiStatus = person.workload_status;
                    if (apiStatus) {
                        const statusLower = apiStatus.toLowerCase();
                        if (statusLower === 'overloaded') {
                            workloadStatus = { label: apiStatus, className: 'bg-destructive/10 text-destructive border-destructive/20' };
                            barColor = '#ef4444';
                        } else if (statusLower === 'balanced') {
                            workloadStatus = { label: apiStatus, className: 'bg-green-500/10 text-green-500 border-green-500/20' };
                            barColor = '#22c55e';
                        } else if (statusLower === 'underutilised' || statusLower === 'underutilized') {
                            workloadStatus = { label: apiStatus, className: 'bg-warning/10 text-warning border-warning/20' };
                            barColor = '#eab308';
                        }
                    }
                    // Requirement 1: If workload_status and workload_note are null, do not render the badge or tooltip.
                    const shouldRenderBadge = Boolean(workloadStatus && (person.workload_status || person.workload_note));
                    const hasStatusTooltip = Boolean(person.workload_note || person.allocation_note);
                    const showWarning = isWarningVisible(person);
                    const hasWarningTooltip = Boolean(person.allocation_warning && person.allocation_warning.trim());

                    return (
                        <div key={person.email} className="group w-full min-w-0">
                            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 sm:gap-3 mb-1.5">
                                {/* Left: Avatar + Info */}
                                <div className="flex items-start sm:items-center gap-2.5 sm:gap-3 min-w-0 flex-1">
                                    <div
                                        className="w-8 h-8 sm:w-9 sm:h-9 rounded-full flex items-center justify-center text-primary-foreground text-xs font-bold shrink-0 shadow-md mt-0.5 sm:mt-0"
                                        style={{ backgroundColor: color }}
                                    >
                                        {getInitials(person.name)}
                                    </div>

                                    <div className="flex-1 min-w-0">
                                        <div className="flex items-center gap-1.5 flex-wrap">
                                            <span className="text-xs sm:text-sm font-medium text-foreground break-words leading-tight">{person.name}</span>
                                            {seniorityBadge && (
                                                <span className={`text-[10px] px-1.5 py-0.5 rounded-full border font-semibold shrink-0 ${seniorityBadge.className}`}>
                                                    {seniorityBadge.label}
                                                </span>
                                            )}
                                            {shouldRenderBadge && workloadStatus && (
                                                <div className="relative group/status-tooltip inline-flex items-center">
                                                    <span className={`text-[10px] px-1.5 py-0.5 rounded-full border font-semibold shrink-0 cursor-default ${workloadStatus.className}`}>
                                                        {workloadStatus.label}
                                                    </span>
                                                    {hasStatusTooltip && (
                                                        <div
                                                            role="tooltip"
                                                            className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 opacity-0 invisible group-hover/status-tooltip:opacity-100 group-hover/status-tooltip:visible transition-all duration-150 z-50 pointer-events-none bg-popover text-popover-foreground border border-border shadow-xl rounded-lg py-1.5 px-3 text-xs min-w-[12rem] max-w-xs whitespace-normal"
                                                        >
                                                            {person.workload_note && (
                                                                <div className="font-semibold text-foreground leading-tight">
                                                                    {person.workload_note}
                                                                </div>
                                                            )}
                                                            {person.allocation_note && (
                                                                <div className="text-muted-foreground leading-tight mt-0.5">
                                                                    {person.allocation_note}
                                                                </div>
                                                            )}
                                                            <div className="absolute top-full left-1/2 -translate-x-1/2 -mt-1 border-4 border-transparent border-t-border" />
                                                        </div>
                                                    )}
                                                </div>
                                            )}
                                            {showWarning && (
                                                <div className="relative group/warning-tooltip inline-flex items-center">
                                                    <span
                                                        className="text-destructive inline-flex items-center cursor-default shrink-0"
                                                        aria-label="Allocation warning"
                                                        data-testid="allocation-warning-icon"
                                                    >
                                                        <AlertTriangle className="w-3.5 h-3.5" />
                                                    </span>
                                                    {hasWarningTooltip && (
                                                        <div
                                                            role="tooltip"
                                                            className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 opacity-0 invisible group-hover/warning-tooltip:opacity-100 group-hover/warning-tooltip:visible transition-all duration-150 z-50 pointer-events-none bg-popover text-popover-foreground border border-border shadow-xl rounded-lg py-1.5 px-3 text-xs min-w-[12rem] max-w-xs whitespace-normal"
                                                        >
                                                            <div className="text-foreground leading-tight">
                                                                {person.allocation_warning}
                                                            </div>
                                                            <div className="absolute top-full left-1/2 -translate-x-1/2 -mt-1 border-4 border-transparent border-t-border" />
                                                        </div>
                                                    )}
                                                </div>
                                            )}
                                            {person.is_portal_user && (
                                                <span title="Can log in to portal">
                                                    <UserCheck className="w-3.5 h-3.5 text-accent shrink-0" />
                                                </span>
                                            )}
                                        </div>
                                        <span className="text-[11px] sm:text-xs text-muted-foreground truncate block">{person.email}</span>
                                    </div>
                                </div>

                                {/* Right / Mobile subrow: Stats */}
                                <div className="flex items-center gap-3 sm:gap-4 shrink-0 text-xs sm:text-sm font-semibold pl-10.5 sm:pl-0">
                                    <span className="flex items-center gap-1 text-purple-500" title="To do">
                                        <CircleDashed className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
                                        {todoCount}
                                    </span>
                                    <span className="flex items-center gap-1 text-warning" title="In progress">
                                        <Loader2 className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
                                        {person.in_progress}
                                    </span>
                                    <span className="flex items-center gap-1 text-green-500" title="Completed">
                                        <CheckCircle2 className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
                                        {person.completed}
                                    </span>
                                    {person.avg_cycle_time_days !== null && (
                                        <span className="flex items-center gap-1 text-primary" title="Avg cycle time">
                                            <Clock className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
                                            {person.avg_cycle_time_days}d
                                        </span>
                                    )}
                                </div>
                            </div>

                            {/* Workload bar */}
                            <div className="ml-10.5 sm:ml-12 h-1.5 bg-border rounded-full overflow-hidden">
                                <div
                                    className="h-full rounded-full transition-all duration-500"
                                    style={{
                                        width: `${barWidth}%`,
                                        background: `linear-gradient(90deg, ${barColor}99, ${barColor})`,
                                    }}
                                />
                            </div>
                        </div>
                    );
                })}
            </div>

            {/* Legend */}
            <div className="flex flex-wrap items-center gap-3 sm:gap-5 mt-5 pt-4 border-t border-border text-xs sm:text-sm font-bold text-foreground">
                <span className="flex items-center gap-1.5"><CircleDashed className="w-3.5 h-3.5 text-purple-500" /> To Do</span>
                <span className="flex items-center gap-1.5"><Loader2 className="w-3.5 h-3.5 text-warning" /> In Progress</span>
                <span className="flex items-center gap-1.5"><CheckCircle2 className="w-3.5 h-3.5 text-green-500" /> Completed</span>
                <span className="flex items-center gap-1.5"><Clock className="w-3.5 h-3.5 text-primary" /> Avg Cycle</span>
                {sortedAssignees.some(isWarningVisible) && (
                    <span className="flex items-center gap-1.5 text-destructive font-bold">
                        <AlertTriangle className="w-3.5 h-3.5" /> 0% Allocation
                    </span>
                )}
                <span className="flex items-center gap-1.5 sm:ml-auto"><UserCheck className="w-3.5 h-3.5 text-accent" /> Portal access</span>
            </div>
        </div>
    );
}

/**
 * Items assigned but not started. Uses the API's `todo` when sent; otherwise derives it from the total
 * (total = completed + in progress + to do), never below zero.
 */
function getTodoCount(person: AssigneeEntry): number {
    if (typeof person.todo === 'number') {
        return person.todo;
    }
    return Math.max(person.total - person.completed - person.in_progress, 0);
}
