/**
 * @vitest-environment jsdom
 */
import { render, screen, act, cleanup } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import SendNotificationPage from '../../app/(dashboard)/notifications/send/page';
import { users as apiUsers, notifications as apiNotifications } from '@dmt/api';
import { useSearchParams } from 'next/navigation';

vi.mock('next/navigation', () => ({
    useSearchParams: vi.fn(),
}));

vi.mock('../../hooks/useWebSocket', () => ({
    useWebSocket: () => ({ client: null }),
}));

vi.mock('react-hot-toast', () => ({
    toast: {
        error: vi.fn(),
        success: vi.fn(),
    },
}));

vi.mock('@dmt/api', () => ({
    users: {
        list: vi.fn(),
    },
    notifications: {
        quickUpdates: vi.fn(),
        chatHistory: vi.fn(),
        sendBulk: vi.fn(),
    },
    getFileUrl: (url: string) => url,
}));

describe('SendNotificationPage Cross-Page Navigation and Direct Chat', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        vi.useFakeTimers();
        Element.prototype.scrollIntoView = vi.fn();
        (apiUsers.list as ReturnType<typeof vi.fn>).mockResolvedValue([]);
        (apiNotifications.chatHistory as ReturnType<typeof vi.fn>).mockResolvedValue({
            data: [
                {
                    id: 55,
                    user_name: 'Bob',
                    title: 'Hello',
                    message: 'From page 2',
                    is_sent_by_me: false,
                    created_at: '2026-11-01T10:00:00Z',
                },
            ],
        });
    });

    afterEach(() => {
        vi.useRealTimers();
        cleanup();
    });

    it('navigates to target page, highlights notification, and opens chat modal when open_chat=true', async () => {
        (useSearchParams as ReturnType<typeof vi.fn>).mockReturnValue(
            new URLSearchParams('notification_id=55&open_chat=true')
        );

        (apiNotifications.quickUpdates as ReturnType<typeof vi.fn>).mockImplementation(({ page }) => {
            if (page === 1) {
                return Promise.resolve({
                    status_code: 200,
                    pagination: { current_page: 1, page_size: 10, total_pages: 2, total_count: 11 },
                    data: [
                        {
                            id: 10,
                            user_name: 'Alice',
                            other_user_id: 1,
                            title: 'Recent',
                            message: 'Page 1 message',
                            notification_type: 'info',
                            is_read: true,
                            created_at: '2026-11-02T10:00:00Z',
                        },
                    ],
                });
            }
            return Promise.resolve({
                status_code: 200,
                pagination: { current_page: 2, page_size: 10, total_pages: 2, total_count: 11 },
                data: [
                    {
                        id: 55,
                        user_name: 'Bob',
                        other_user_id: 22,
                        title: 'Hello',
                        message: 'Target page 2 message',
                        notification_type: 'info',
                        is_read: false,
                        created_at: '2026-11-01T10:00:00Z',
                    },
                ],
            });
        });

        await act(async () => {
            render(<SendNotificationPage />);
        });

        expect(screen.queryByText('Page 1 message')).toBeNull();

        await act(async () => {
            await Promise.resolve();
        });

        await act(async () => {
            vi.advanceTimersByTime(400);
        });

        expect(screen.queryByText('Locating message...')).toBeNull();

        expect(apiNotifications.quickUpdates).toHaveBeenCalledWith(
            expect.objectContaining({ page: 2, notification_id: '55' })
        );
        expect(apiNotifications.chatHistory).toHaveBeenCalledWith(22, 1);
        expect(screen.getByText('Chat History')).toBeDefined();
        expect(screen.getByText('From page 2')).toBeDefined();

        const card = document.getElementById('notification-55');
        expect(card?.className).toContain('ring-accent');
        expect(card?.scrollIntoView).toHaveBeenCalled();
    });
});
