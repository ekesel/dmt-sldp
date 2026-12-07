/**
 * @vitest-environment jsdom
 */
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { NotificationBell } from '../NotificationBell';
import { useNotifications } from '../../hooks/useNotifications';
import { useRouter } from 'next/navigation';
import type { DMTNotification } from '@dmt/api';

vi.mock('next/navigation', () => ({
    useRouter: vi.fn(),
}));

vi.mock('../../hooks/useNotifications', () => ({
    useNotifications: vi.fn(),
}));

describe('NotificationBell Component', () => {
    const mockPush = vi.fn();
    const mockMarkAsRead = vi.fn();
    const mockMarkAllAsRead = vi.fn();

    const setupNotifications = (notifications: DMTNotification[]) => {
        (useNotifications as ReturnType<typeof vi.fn>).mockReturnValue({
            notifications,
            unreadCount: notifications.filter((n) => !n.is_read).length,
            markAsRead: mockMarkAsRead,
            markAllAsRead: mockMarkAllAsRead,
        });
    };

    beforeEach(() => {
        vi.clearAllMocks();
        (useRouter as ReturnType<typeof vi.fn>).mockReturnValue({ push: mockPush });
    });

    afterEach(() => {
        cleanup();
    });

    it('opens associated chat directly when clicking a manual message notification', () => {
        setupNotifications([
            {
                id: 101,
                sender_name: 'Alice Smith',
                user_name: 'Alice Smith',
                title: 'Quick Check',
                message: 'Please review PR #42',
                notification_type: 'info',
                is_read: false,
                created_at: new Date().toISOString(),
                data: {},
            },
            {
                id: 102,
                title: 'Legacy Quick Update',
                message: 'Standup in 5 mins',
                notification_type: 'qucik_update',
                is_read: false,
                created_at: new Date().toISOString(),
                data: {},
            },
        ]);

        render(<NotificationBell />);
        fireEvent.click(screen.getByRole('button', { name: 'Notifications' }));

        fireEvent.click(screen.getByText('Please review PR #42'));
        expect(mockMarkAsRead).toHaveBeenCalledWith(101);
        expect(mockPush).toHaveBeenCalledTimes(1);
        const navigatedUrl = mockPush.mock.calls[0][0] as string;
        expect(navigatedUrl.startsWith('/notifications/send?')).toBe(true);
        const params = new URLSearchParams(navigatedUrl.split('?')[1]);
        expect(params.get('notification_id')).toBe('101');
        expect(params.get('open_chat')).toBe('true');
        expect(params.get('chat_user_name')).toBe('Alice Smith');

        fireEvent.click(screen.getByRole('button', { name: 'Notifications' }));
        fireEvent.click(screen.getByText('Standup in 5 mins'));
        expect(mockMarkAsRead).toHaveBeenCalledWith(102);
        const legacyUrl = mockPush.mock.calls[1][0] as string;
        const legacyParams = new URLSearchParams(legacyUrl.split('?')[1]);
        expect(legacyParams.get('notification_id')).toBe('102');
        expect(legacyParams.get('open_chat')).toBe('true');
    });

    it('does not navigate for sprint_ending, ai_insight, or system notifications without sender', () => {
        setupNotifications([
            {
                id: 201,
                title: 'Sprint Ending Soon',
                message: 'Sprint 14 ends tomorrow',
                notification_type: 'sprint_ending',
                is_read: false,
                created_at: new Date().toISOString(),
                data: {},
            },
            {
                id: 202,
                title: 'AI Insight Ready',
                message: 'New insight generated',
                notification_type: 'ai_insight',
                is_read: false,
                created_at: new Date().toISOString(),
                data: {},
            },
            {
                id: 203,
                user_name: 'Admin User',
                sender_id: null,
                sender_name: '',
                title: 'Retention Policy Updated',
                message: 'Retention policy updated for tenant Acme.',
                notification_type: 'info',
                is_read: false,
                created_at: new Date().toISOString(),
                data: {},
            },
        ]);

        render(<NotificationBell />);
        fireEvent.click(screen.getByRole('button', { name: 'Notifications' }));

        fireEvent.click(screen.getByText('Sprint 14 ends tomorrow'));
        fireEvent.click(screen.getByText('New insight generated'));
        fireEvent.click(screen.getByText('Retention policy updated for tenant Acme.'));

        expect(mockMarkAsRead).toHaveBeenCalledWith(201);
        expect(mockMarkAsRead).toHaveBeenCalledWith(202);
        expect(mockMarkAsRead).toHaveBeenCalledWith(203);
        expect(mockPush).not.toHaveBeenCalled();
    });

    it('navigates to compliance and newsfeed for compliance_failure and post_id notifications', () => {
        setupNotifications([
            {
                id: 301,
                title: 'Compliance Failure: ST-12',
                message: 'DMT Signoff Missing',
                notification_type: 'compliance_failure',
                is_read: false,
                created_at: new Date().toISOString(),
                data: { work_item_id: 12, project_id: 3, sprint_id: 9 },
            },
            {
                id: 302,
                title: 'New Post',
                message: 'Check this out',
                notification_type: 'info',
                is_read: false,
                created_at: new Date().toISOString(),
                data: { post_id: 55 },
            },
        ]);

        render(<NotificationBell />);
        fireEvent.click(screen.getByRole('button', { name: 'Notifications' }));

        fireEvent.click(screen.getByText('DMT Signoff Missing'));
        expect(mockPush).toHaveBeenNthCalledWith(
            1,
            expect.stringContaining('/compliance?work_item_id=12&project_id=3&sprint_id=9')
        );

        fireEvent.click(screen.getByRole('button', { name: 'Notifications' }));
        fireEvent.click(screen.getByText('Check this out'));
        expect(mockPush).toHaveBeenNthCalledWith(2, '/newsfeed?post_id=55');
    });

    it('redirects to compliance flags for already-read notifications too', () => {
        setupNotifications([
            {
                id: 401,
                title: 'Compliance Failure: ST-99',
                message: 'Missing PR Link',
                notification_type: 'compliance_failure',
                is_read: true,
                created_at: new Date().toISOString(),
                data: { work_item_id: 99, project_id: 4, sprint_id: 12 },
            },
            {
                id: 402,
                sender_name: '',
                title: 'Compliance Alert',
                message: 'Legacy warning for work item',
                notification_type: 'warning',
                is_read: true,
                created_at: new Date().toISOString(),
                data: { work_item_id: 77 },
            },
        ]);

        render(<NotificationBell />);
        fireEvent.click(screen.getByRole('button', { name: 'Notifications' }));

        fireEvent.click(screen.getByText('Missing PR Link'));
        expect(mockMarkAsRead).not.toHaveBeenCalled();
        expect(mockPush).toHaveBeenNthCalledWith(
            1,
            expect.stringContaining('/compliance?work_item_id=99&project_id=4&sprint_id=12')
        );

        fireEvent.click(screen.getByRole('button', { name: 'Notifications' }));
        fireEvent.click(screen.getByText('Legacy warning for work item'));
        expect(mockMarkAsRead).not.toHaveBeenCalled();
        expect(mockPush).toHaveBeenNthCalledWith(
            2,
            expect.stringContaining('/compliance?work_item_id=77')
        );
    });

    it('dispatches focus event without redundant navigation when re-clicking an already-read notification on the same URL', () => {
        const originalLocation = window.location;
        Object.defineProperty(window, 'location', {
            configurable: true,
            value: {
                ...originalLocation,
                pathname: '/compliance/',
                search: '?work_item_id=99&project_id=4&sprint_id=12&n_title=Compliance%20Failure%3A%20ST-99&n_message=Missing%20PR%20Link',
            },
        });

        const focusListener = vi.fn();
        window.addEventListener('dmt:notification-focus', focusListener);

        try {
            setupNotifications([
                {
                    id: 501,
                    title: 'Compliance Failure: ST-99',
                    message: 'Missing PR Link',
                    notification_type: 'compliance_failure',
                    is_read: true,
                    created_at: new Date().toISOString(),
                    data: { work_item_id: 99, project_id: 4, sprint_id: 12 },
                },
            ]);

            render(<NotificationBell />);
            fireEvent.click(screen.getByRole('button', { name: 'Notifications' }));
            fireEvent.click(screen.getByText('Missing PR Link'));

            expect(focusListener).toHaveBeenCalledTimes(1);
            expect(mockPush).not.toHaveBeenCalled();
        } finally {
            window.removeEventListener('dmt:notification-focus', focusListener);
            Object.defineProperty(window, 'location', {
                configurable: true,
                value: originalLocation,
            });
        }
    });

    it('navigates via router.push without dispatching premature focus event when clicking an unread notification on a different compliance target', () => {
        const originalLocation = window.location;
        Object.defineProperty(window, 'location', {
            configurable: true,
            value: {
                ...originalLocation,
                pathname: '/compliance/',
                search: '?work_item_id=10&project_id=4&sprint_id=12',
            },
        });

        const focusListener = vi.fn();
        window.addEventListener('dmt:notification-focus', focusListener);

        try {
            setupNotifications([
                {
                    id: 502,
                    title: 'Compliance Failure: ST-99',
                    message: 'Unread PR Link Failure',
                    notification_type: 'compliance_failure',
                    is_read: false,
                    created_at: new Date().toISOString(),
                    data: { work_item_id: 99, project_id: 4, sprint_id: 12 },
                },
            ]);

            render(<NotificationBell />);
            fireEvent.click(screen.getByRole('button', { name: 'Notifications' }));
            fireEvent.click(screen.getByText('Unread PR Link Failure'));

            expect(mockMarkAsRead).toHaveBeenCalledWith(502);
            expect(focusListener).not.toHaveBeenCalled();
            expect(mockPush).toHaveBeenCalledWith(
                expect.stringContaining('/compliance?work_item_id=99&project_id=4&sprint_id=12')
            );
        } finally {
            window.removeEventListener('dmt:notification-focus', focusListener);
            Object.defineProperty(window, 'location', {
                configurable: true,
                value: originalLocation,
            });
        }
    });
});
