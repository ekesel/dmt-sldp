'use client';

import React, { useState, useRef, useEffect } from 'react';
import { Bell, Check, Trash2, Info, AlertTriangle, CheckCircle, XCircle, Clock } from 'lucide-react';
import { useNotifications } from '../hooks/useNotifications';
import { formatDistanceToNow } from 'date-fns';
import { useRouter } from 'next/navigation';
import { DMTNotification } from '@dmt/api';
const MANUAL_NOTIFICATION_TYPES = new Set(['qucik_update', 'info', 'success', 'warning', 'error']);

function isManualMessageNotification(n: DMTNotification): boolean {
    if (n.data?.post_id) {
        return false;
    }
    if (n.notification_type === 'qucik_update') {
        return true;
    }
    if (!MANUAL_NOTIFICATION_TYPES.has(n.notification_type || '')) {
        return false;
    }
    if (n.sender_name !== undefined) {
        return Boolean(n.sender_name || n.sender_id || n.data?.sender_name);
    }
    return Boolean(n.sender_id || n.data?.sender_name || n.user_name);
}

function getManualSenderName(n: DMTNotification): string {
    if (n.sender_name) {
        return n.sender_name;
    }
    if (typeof n.data?.sender_name === 'string' && n.data.sender_name) {
        return n.data.sender_name;
    }
    if (n.sender_name === undefined && n.user_name) {
        return n.user_name;
    }
    return '';
}

function areSameNavigationTarget(currentPathname: string, currentSearch: string, targetLink: string): boolean {
    const [targetPathRaw, targetQueryRaw = ''] = targetLink.split('?');
    const normalizedCurrentPath = currentPathname.replace(/\/$/, '') || '/';
    const normalizedTargetPath = targetPathRaw.replace(/\/$/, '') || '/';
    if (normalizedCurrentPath !== normalizedTargetPath) {
        return false;
    }

    const currentParams = new URLSearchParams(currentSearch);
    const targetParams = new URLSearchParams(targetQueryRaw);
    const currentEntries = Array.from(currentParams.entries()).sort(([a], [b]) => a.localeCompare(b));
    const targetEntries = Array.from(targetParams.entries()).sort(([a], [b]) => a.localeCompare(b));

    if (currentEntries.length !== targetEntries.length) {
        return false;
    }

    for (let i = 0; i < currentEntries.length; i++) {
        if (currentEntries[i][0] !== targetEntries[i][0] || currentEntries[i][1] !== targetEntries[i][1]) {
            return false;
        }
    }

    return true;
}

export function NotificationBell() {
    const [isOpen, setIsOpen] = useState(false);
    const { notifications, unreadCount, markAsRead, markAllAsRead } = useNotifications();
    const dropdownRef = useRef<HTMLDivElement>(null);
    const router = useRouter();

    const getNotificationLink = (n: DMTNotification) => {
        if (n.data?.post_id) {
            return `/newsfeed?post_id=${encodeURIComponent(String(n.data.post_id))}`;
        }

        const normalizedType = (n.notification_type || '').trim().toLowerCase();
        if (normalizedType === 'sprint_ending' || normalizedType === 'ai_insight') {
            return null;
        }

        const isComplianceNotification =
            normalizedType === 'compliance_failure' ||
            normalizedType === 'exception_approved' ||
            Boolean(n.data?.work_item_id) ||
            (typeof n.title === 'string' &&
                n.title.toLowerCase().startsWith('compliance') &&
                !isManualMessageNotification(n));

        if (isComplianceNotification) {
            if (n.data?.work_item_id || n.data?.project_id || n.data?.sprint_id) {
                const params = new URLSearchParams();
                if (n.data.work_item_id) params.append('work_item_id', String(n.data.work_item_id));
                if (n.data.project_id) params.append('project_id', String(n.data.project_id));
                if (n.data.sprint_id) params.append('sprint_id', String(n.data.sprint_id));
                if (n.title) params.append('n_title', n.title);
                if (n.message) params.append('n_message', n.message);
                return `/compliance?${params.toString()}`;
            }
            return '/compliance';
        }

        if (typeof n.data?.link === 'string' && n.data.link.startsWith('/compliance')) {
            return n.data.link;
        }

        if (isManualMessageNotification(n)) {
            const params = new URLSearchParams();
            params.set('notification_id', String(n.id));
            params.set('open_chat', 'true');
            if (n.sender_id) {
                params.set('chat_user_id', String(n.sender_id));
            }
            const senderName = getManualSenderName(n);
            if (senderName) {
                params.set('chat_user_name', senderName);
            }
            return `/notifications/send?${params.toString()}`;
        }

        return null;
    };

    const handleNotificationClick = (n: DMTNotification) => {
        if (!n.is_read) {
            markAsRead(n.id);
        }
        const link = getNotificationLink(n);
        if (link) {
            setIsOpen(false);
            if (areSameNavigationTarget(window.location.pathname, window.location.search, link)) {
                window.dispatchEvent(
                    new CustomEvent('dmt:notification-focus', {
                        detail: {
                            link,
                            id: n.id,
                            workItemId: n.data?.work_item_id,
                            postId: n.data?.post_id,
                        },
                    })
                );
            } else {
                router.push(link);
            }
        }
    };

    useEffect(() => {
        function handleClickOutside(event: MouseEvent) {
            if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
                setIsOpen(false);
            }
        }
        document.addEventListener('mousedown', handleClickOutside);
        return () => document.removeEventListener('mousedown', handleClickOutside);
    }, []);

    const getIcon = (type: string) => {
        switch (type) {
            case 'success': return <CheckCircle className="w-4 h-4 text-green-500" />;
            case 'error': return <XCircle className="w-4 h-4 text-red-500" />;
            case 'warning': return <AlertTriangle className="w-4 h-4 text-amber-500" />;
            default: return <Info className="w-4 h-4 text-blue-500" />;
        }
    };

    return (
        <div className="relative" ref={dropdownRef}>
            <button
                onClick={() => setIsOpen(!isOpen)}
                className="relative p-2 rounded-lg hover:bg-primary-foreground/10 transition text-primary-foreground"
                title="Notifications"
                aria-label="Notifications"
                aria-expanded={isOpen}
                aria-haspopup="menu"
            >
                <Bell className="w-5 h-5" />
                {unreadCount > 0 && (
                    <span className="absolute top-1 right-1 w-4 h-4 bg-(--color-access) text-(--color-access-foreground) text-[0.625rem] font-bold flex items-center justify-center rounded-full border border-primary-foreground/20">
                        {unreadCount > 9 ? '9+' : unreadCount}
                    </span>
                )}
            </button>

            {isOpen && (
                <div className="absolute right-0 mt-2 w-80 bg-popover border border-border rounded-xl shadow-2xl z-50 overflow-hidden animate-in fade-in slide-in-from-top-2 duration-200">
                    <div className="p-4 border-b border-border flex items-center justify-between">
                        <h3 className="font-semibold text-foreground">Notifications</h3>
                        {unreadCount > 0 && (
                            <button
                                onClick={markAllAsRead}
                                className="text-xs text-primary hover:text-primary/80 transition flex items-center gap-1"
                            >
                                <Check className="w-3 h-3" />
                                Mark all as read
                            </button>
                        )}
                    </div>

                    <div className="max-h-96 overflow-y-auto">
                        {notifications.length === 0 ? (
                            <div className="p-8 text-center">
                                <Bell className="w-8 h-8 text-muted-foreground mx-auto mb-2 opacity-20" />
                                <p className="text-sm text-muted-foreground">No notifications yet</p>
                            </div>
                        ) : (
                            <div className="divide-y divide-border">
                                {notifications.map((n) => (
                                    <div
                                        key={n.id}
                                        className={`p-4 hover:bg-accent/50 transition relative group ${!n.is_read ? 'bg-primary/5' : ''} ${getNotificationLink(n) ? 'cursor-pointer' : ''}`}
                                        onClick={() => handleNotificationClick(n)}
                                    >
                                        <div className="flex gap-3">
                                            <div className="mt-0.5">{getIcon(n.notification_type)}</div>
                                            <div className="flex-1 min-w-0">
                                                {(() => {
                                                    const senderName = getManualSenderName(n);
                                                    if (senderName && isManualMessageNotification(n)) {
                                                        return (
                                                            <p className={`text-xs font-bold mb-0.5 text-primary`}>
                                                                {senderName}
                                                            </p>
                                                        );
                                                    }
                                                    return null;
                                                })()}
                                                {n.title && n.title !== 'Notification' && (
                                                    <p className={`text-xs font-semibold mb-0.5 truncate ${!n.is_read ? 'text-foreground' : 'text-muted-foreground'}`}>
                                                        {n.title}
                                                    </p>
                                                )}
                                                <p className={`text-sm leading-relaxed ${!n.is_read ? 'text-foreground/90' : 'text-muted-foreground'}`}>
                                                    {n.message}
                                                </p>
                                                <div className="flex items-center gap-2 mt-1.5 flex-wrap">
                                                    {n.user_name && (
                                                        <span className="text-[0.625rem] font-bold bg-primary/10 text-primary px-1.5 py-0.5 rounded">
                                                            {n.user_name}
                                                        </span>
                                                    )}
                                                    <Clock className="w-3 h-3 text-muted-foreground" />
                                                    <span className="text-[0.625rem] text-muted-foreground">
                                                        {formatDistanceToNow(new Date(n.created_at), { addSuffix: true })}
                                                    </span>
                                                </div>
                                            </div>
                                        </div>
                                        {!n.is_read && (
                                            <div className="absolute right-4 top-1/2 -translate-y-1/2 w-2 h-2 bg-primary rounded-full" />
                                        )}
                                    </div>
                                ))}
                            </div>
                        )}
                    </div>

                    <div className="p-3 bg-muted/30 border-t border-border text-center"></div>
                </div>
            )}
        </div>
    );
}
