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

        await act(async () => {
            await Promise.resolve();
        });

        await act(async () => {
            vi.advanceTimersByTime(600);
        });

        expect(screen.getByText('Page 2 Target Item')).toBeDefined();
        const targetCard = document.getElementById('work-item-42-42-missing_dmt_signoff');
        expect(targetCard?.classList.contains('ring-4')).toBe(true);
        expect(targetCard?.scrollIntoView).toHaveBeenCalled();
    });
});
