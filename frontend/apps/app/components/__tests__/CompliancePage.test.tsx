/**
 * @vitest-environment jsdom
 */
import { render, screen, act, cleanup } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import CompliancePage from '../../app/(dashboard)/compliance/page';
import { compliance } from '@dmt/api';
import { useSearchParams } from 'next/navigation';

vi.mock('next/navigation', () => ({
    useSearchParams: vi.fn(),
}));

vi.mock('react-hot-toast', () => ({
    toast: {
        error: vi.fn(),
        success: vi.fn(),
    },
}));

vi.mock('../ProjectSelector', () => ({
    ProjectSelector: () => <div data-testid="project-selector" />,
}));

vi.mock('../SprintSelector', () => ({
    SprintSelector: () => <div data-testid="sprint-selector" />,
}));

vi.mock('../HelpSidebar', () => ({
    HelpSidebar: () => null,
}));

vi.mock('@dmt/api', () => ({
    compliance: {
        listFlags: vi.fn(),
        getSummary: vi.fn(),
    },
}));

describe('CompliancePage Notification Navigation and Labels', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        vi.useFakeTimers();
        Element.prototype.scrollIntoView = vi.fn();
        (compliance.getSummary as ReturnType<typeof vi.fn>).mockResolvedValue({
            overall_health: 80,
            critical_count: 1,
            warning_count: 1,
            total_items: 10,
            compliant_items: 8,
        });
    });

    afterEach(() => {
        vi.useRealTimers();
        cleanup();
    });

    it('renders DMT Signoff Missing for missing_dmt_signoff and highlights exact prefix match', async () => {
        (useSearchParams as ReturnType<typeof vi.fn>).mockReturnValue(
            new URLSearchParams('work_item_id=12')
        );

        (compliance.listFlags as ReturnType<typeof vi.fn>).mockResolvedValue({
            data: [
                {
                    id: '123-missing_pr_link',
                    work_item_id: '123',
                    work_item_title: 'Wrong Prefix Story',
                    flag_type: 'missing_pr_link',
                    severity: 'critical',
                    created_at: '2026-11-01T10:00:00Z',
                    project_name: 'Alpha',
                    assignee_name: 'Dev A',
                    assignee_names: ['Dev A'],
                    responsible_role: 'Tech Lead',
                    responsible_name: 'Lead A',
                },
                {
                    id: '12-missing_dmt_signoff',
                    work_item_id: '12',
                    work_item_title: 'Target Signoff Story',
                    flag_type: 'missing_dmt_signoff',
                    severity: 'warning',
                    created_at: '2026-11-01T10:00:00Z',
                    project_name: 'Alpha',
                    assignee_name: 'Dev B',
                    assignee_names: ['Dev B'],
                    responsible_role: 'Tech Lead',
                    responsible_name: 'Lead B',
                },
            ],
            total_pages: 1,
            total_count: 2,
        });

        await act(async () => {
            render(<CompliancePage />);
        });

        expect(screen.getByText('DMT Signoff Missing')).toBeDefined();

        await act(async () => {
            vi.advanceTimersByTime(600);
        });

        const wrongCard = document.getElementById('work-item-123-123-missing_pr_link');
        const targetCard = document.getElementById('work-item-12-12-missing_dmt_signoff');

        expect(wrongCard?.classList.contains('ring-4')).toBe(false);
        expect(targetCard?.classList.contains('ring-4')).toBe(true);
        expect(targetCard?.classList.contains('bg-accent/20')).toBe(true);
        expect(targetCard?.classList.contains('border-accent')).toBe(true);
        expect(targetCard?.className).not.toContain('scale-[1.02]');
        expect(targetCard?.parentElement?.className).toContain('px-2.5');
        expect(targetCard?.parentElement?.className).toContain('py-2');
        expect(targetCard?.scrollIntoView).toHaveBeenCalled();

        // Wait for highlight to clear after 4 seconds, then simulate re-clicking the same read notification
        await act(async () => {
            vi.advanceTimersByTime(4100);
        });
        expect(document.getElementById('work-item-12-12-missing_dmt_signoff')?.classList.contains('ring-4')).toBe(false);

        await act(async () => {
            window.dispatchEvent(
                new CustomEvent('dmt:notification-focus', {
                    detail: { link: '/compliance?work_item_id=12', workItemId: 12 },
                })
            );
        });
        await act(async () => {
            vi.advanceTimersByTime(600);
        });

        expect(document.getElementById('work-item-12-12-missing_dmt_signoff')?.classList.contains('ring-4')).toBe(true);
    });

    it('automatically navigates to another page when the target work item exists there', async () => {
        (useSearchParams as ReturnType<typeof vi.fn>).mockReturnValue(
            new URLSearchParams('work_item_id=42')
        );

        (compliance.listFlags as ReturnType<typeof vi.fn>).mockImplementation(
            (_projectId, _sprintId, _workItemId, page) => {
                if (page === 1) {
                    return Promise.resolve({
                        data: [
                            {
                                id: '10-missing_pr_link',
                                work_item_id: '10',
                                work_item_title: 'Page 1 Item',
                                flag_type: 'missing_pr_link',
                                severity: 'warning',
                                created_at: '2026-11-01T10:00:00Z',
                                project_name: 'Alpha',
                                assignee_name: 'Dev A',
                                assignee_names: ['Dev A'],
                                responsible_role: null,
                                responsible_name: null,
                            },
                        ],
                        total_pages: 2,
                        total_count: 2,
                    });
                }
                return Promise.resolve({
                    data: [
                        {
                            id: '42-missing_dmt_signoff',
                            work_item_id: '42',
                            work_item_title: 'Page 2 Target Item',
                            flag_type: 'missing_dmt_signoff',
                            severity: 'critical',
                            created_at: '2026-11-01T10:00:00Z',
                            project_name: 'Alpha',
                            assignee_name: 'Dev B',
                            assignee_names: ['Dev B'],
                            responsible_role: 'Tech Lead',
                            responsible_name: 'Lead B',
                        },
                    ],
                    total_pages: 2,
                    total_count: 2,
                });
            }
        );

        await act(async () => {
            render(<CompliancePage />);
        });

        // While page 1 resolves without the target item and transitions to page 2,
        // the locating loader stays visible without flickering page 1 items.
        expect(screen.queryByText('Page 1 Item')).toBeNull();

        await act(async () => {
            await Promise.resolve();
        });

        await act(async () => {
            vi.advanceTimersByTime(600);
        });

        expect(screen.queryByText('Locating compliance violation...')).toBeNull();
        expect(screen.getByText('Page 2 Target Item')).toBeDefined();
        const targetCard = document.getElementById('work-item-42-42-missing_dmt_signoff');
        expect(targetCard?.classList.contains('ring-4')).toBe(true);
        expect(targetCard?.scrollIntoView).toHaveBeenCalled();
    });

    it('highlights a new unread notification target when navigating from an already-loaded compliance page', async () => {
        (useSearchParams as ReturnType<typeof vi.fn>).mockReturnValue(
            new URLSearchParams('work_item_id=12')
        );

        (compliance.listFlags as ReturnType<typeof vi.fn>).mockImplementation(
            (_projectId, _sprintId, requestedWorkItemId) => {
                if (requestedWorkItemId === '42') {
                    return Promise.resolve({
                        data: [
                            {
                                id: '42-missing_dmt_signoff',
                                work_item_id: '42',
                                work_item_title: 'Unread Violation Story',
                                flag_type: 'missing_dmt_signoff',
                                severity: 'critical',
                                created_at: '2026-11-01T10:00:00Z',
                                project_name: 'Alpha',
                                assignee_name: 'Dev B',
                                assignee_names: ['Dev B'],
                                responsible_role: 'Tech Lead',
                                responsible_name: 'Lead B',
                            },
                        ],
                        total_pages: 1,
                        total_count: 1,
                    });
                }

                return Promise.resolve({
                    data: [
                        {
                            id: '12-missing_pr_link',
                            work_item_id: '12',
                            work_item_title: 'Previously Viewed Story',
                            flag_type: 'missing_pr_link',
                            severity: 'warning',
                            created_at: '2026-11-01T10:00:00Z',
                            project_name: 'Alpha',
                            assignee_name: 'Dev A',
                            assignee_names: ['Dev A'],
                            responsible_role: null,
                            responsible_name: null,
                        },
                    ],
                    total_pages: 1,
                    total_count: 1,
                });
            }
        );

        const { rerender } = await act(async () => render(<CompliancePage />));

        await act(async () => {
            vi.advanceTimersByTime(600);
        });
        expect(document.getElementById('work-item-12-12-missing_pr_link')?.classList.contains('ring-4')).toBe(true);

        // Simulate clicking an unread notification while already on /compliance
        (useSearchParams as ReturnType<typeof vi.fn>).mockReturnValue(
            new URLSearchParams('work_item_id=42')
        );

        await act(async () => {
            rerender(<CompliancePage />);
        });

        await act(async () => {
            await Promise.resolve();
        });

        await act(async () => {
            vi.advanceTimersByTime(600);
        });

        expect(screen.queryByText('Locating compliance violation...')).toBeNull();
        expect(screen.getByText('Unread Violation Story')).toBeDefined();
        const unreadTargetCard = document.getElementById('work-item-42-42-missing_dmt_signoff');
        expect(unreadTargetCard?.classList.contains('ring-4')).toBe(true);
        expect(unreadTargetCard?.scrollIntoView).toHaveBeenCalled();
    });

    it('formats created_at and violations_cleared_at dates in UTC without local timezone day shift', async () => {
        (useSearchParams as ReturnType<typeof vi.fn>).mockReturnValue(
            new URLSearchParams('')
        );

        (compliance.listFlags as ReturnType<typeof vi.fn>).mockResolvedValue({
            data: [
                {
                    id: '68541-missing_ac_quality',
                    work_item_id: '68541',
                    work_item_title: 'VEDA Layer-Wise Architecture Inspection',
                    flag_type: 'missing_ac_quality',
                    severity: 'warning',
                    created_at: '2026-12-05T18:31:17.848024+00:00',
                    project_name: 'VEDA',
                    assignee_name: 'Raj Sahu',
                    assignee_names: ['Raj Sahu'],
                    responsible_role: 'PM',
                    responsible_name: 'Shifali Gupta',
                    fixed_later: true,
                    violations_cleared_at: '2026-12-05T18:31:25.180420+00:00',
                },
            ],
            total_pages: 1,
            total_count: 1,
        });

        await act(async () => {
            render(<CompliancePage />);
        });

        expect(screen.getByText('Dec 5, 2026, 6:31 PM')).toBeDefined();
        expect(screen.getByText('Fixed: Dec 5, 2026, 6:31 PM')).toBeDefined();
    });
});
