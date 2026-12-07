'use client';

import React, { useState, useEffect, useRef } from 'react';
import { useSearchParams } from 'next/navigation';
import { users as apiUsers, notifications as apiNotifications, User, DMTNotification, getFileUrl } from '@dmt/api';
import { useWebSocket } from '../../../../hooks/useWebSocket';
import { toast } from 'react-hot-toast';
import {
    Send,
    User as UserIcon,
    MessageSquare,
    Info,
    AlertTriangle,
    CheckCircle,
    XCircle,
    Search,
    Users,
    Bell,
    ChevronRight,
    Check
} from 'lucide-react';

/* ── Notification Styles ─────────────────────────────────────── */
const NOTIFICATION_STYLES: Record<string, { icon: React.ReactNode; bg: string; textClass: string }> = {
    success: { icon: <CheckCircle className="w-5 h-5 text-green" />, bg: 'bg-green/10', textClass: 'text-green' },
    warning: { icon: <AlertTriangle className="w-5 h-5 text-warning" />, bg: 'bg-warning/10', textClass: 'text-warning' },
    error: { icon: <XCircle className="w-5 h-5 text-destructive" />, bg: 'bg-destructive/10', textClass: 'text-destructive' },
    info: { icon: <Info className="w-5 h-5 text-primary" />, bg: 'bg-primary/10', textClass: 'text-primary' },
};

const getNotificationStyle = (type: string) => NOTIFICATION_STYLES[type] || NOTIFICATION_STYLES.info;

interface ChatMessage {
    is_sent_by_me?: boolean | string | number;
    user_name?: string;
    title?: string;
    message?: string;
    created_at?: string;
    [key: string]: unknown;
}

interface NotificationPayload {
    data?: {
        notification_type?: string;
        data?: {
            post_id?: string | number;
        };
        [key: string]: unknown;
    };
    notification_type?: string;
    [key: string]: unknown;
}

/* ── Custom checkbox ─────────────────────────────────────────── */
interface CheckboxProps {
    checked: boolean;
    indeterminate?: boolean;
    onChange: () => void;
    ariaLabel?: string;
    size?: 'sm' | 'md';
}

function Checkbox({ checked, indeterminate = false, onChange, ariaLabel, size = 'md' }: CheckboxProps) {
    const ref = useRef<HTMLInputElement>(null);
    useEffect(() => {
        if (ref.current) ref.current.indeterminate = indeterminate;
    }, [indeterminate]);

    const dim = size === 'sm' ? 'w-4 h-4' : 'w-[1.125rem] h-[1.125rem]';

    return (
        <span className="relative flex-shrink-0" style={{ display: 'inline-flex' }}>
            <input
                ref={ref}
                type="checkbox"
                checked={checked}
                onChange={onChange}
                aria-label={ariaLabel}
                className="sr-only"
            />
            <span
                onClick={onChange}
                aria-hidden="true"
                className={`
                    ${dim} flex items-center justify-center rounded-[0.3125rem] cursor-pointer
                    border transition-all duration-150
                    ${checked || indeterminate
                        ? 'bg-primary/90 border-primary ring-2 ring-primary/30'
                        : 'bg-white border-primary/30 hover:border-primary/80'
                    }
                `}
            >
                {checked && !indeterminate && (
                    <svg viewBox="0 0 10 8" fill="none" className="w-[0.5625rem] h-[0.4375rem]">
                        <path d="M1 4l2.5 2.5L9 1" stroke="white" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                )}
                {indeterminate && (
                    <span className="w-[0.5rem] h-[0.09375rem] rounded-full bg-white" />
                )}
            </span>
        </span>
    );
}

export default function SendNotificationPage() {
    const [users, setUsers] = useState<User[]>([]);
    const [loading, setLoading] = useState(true);
    const [sending, setSending] = useState(false);
    const [searchQuery, setSearchQuery] = useState('');
    const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
    const [title, setTitle] = useState('');
    const [message, setMessage] = useState('');
    const [type, setType] = useState('info');
    const [status, setStatus] = useState<{
        kind: 'success' | 'error' | 'partial';
        message: string;
    } | null>(null);

    const [notifications, setNotifications] = useState<DMTNotification[]>([]);
    const [loadingNotifications, setLoadingNotifications] = useState(true);
    const [page, setPage] = useState(1);
    const [totalPages, setTotalPages] = useState(1);
    const [targetPage, setTargetPage] = useState<number | null | undefined>(undefined);
    const [highlightId, setHighlightId] = useState<string | null>(null);
    const [imageErrors, setImageErrors] = useState<Record<string, boolean>>({});

    const [chatHistoryModal, setChatHistoryModal] = useState<{ isOpen: boolean; other_user_id?: number, user_name?: string }>({ isOpen: false });
    const [chatHistory, setChatHistory] = useState<ChatMessage[]>([]);
    const [loadingHistory, setLoadingHistory] = useState(false);

    const searchParams = useSearchParams();
    const targetNotificationId = searchParams?.get('notification_id') || null;
    const shouldOpenChat = searchParams?.get('open_chat') === 'true';
    const paramChatUserId = searchParams?.get('chat_user_id') || null;
    const paramChatUserName = searchParams?.get('chat_user_name') || null;

    const [isLocatingNotification, setIsLocatingNotification] = useState<boolean>(Boolean(targetNotificationId));
    const [focusTrigger, setFocusTrigger] = useState<number>(0);

    const autoNavigatedForRef = useRef<string | null>(null);
    const openedChatForRef = useRef<string | null>(null);
    const manualPageChangeRef = useRef<boolean>(false);

    const { client: socket } = useWebSocket();

    useEffect(() => {
        const handleNotificationFocus = (event: Event) => {
            const customEvent = event as CustomEvent<{ link?: string }>;
            if (customEvent.detail?.link?.startsWith('/notifications/send')) {
                manualPageChangeRef.current = false;
                autoNavigatedForRef.current = null;
                openedChatForRef.current = null;
                setFocusTrigger((prev) => prev + 1);
            }
        };

        window.addEventListener('dmt:notification-focus', handleNotificationFocus);
        return () => window.removeEventListener('dmt:notification-focus', handleNotificationFocus);
    }, []);

    useEffect(() => {
        manualPageChangeRef.current = false;
        autoNavigatedForRef.current = null;
        openedChatForRef.current = null;
        setTargetPage(undefined);
        setIsLocatingNotification(Boolean(targetNotificationId));
        if (targetNotificationId) {
            setPage(1);
        }
    }, [targetNotificationId, shouldOpenChat, paramChatUserId]);

    useEffect(() => {
        if (!socket) return;

        const onNotification = (payload: NotificationPayload) => {
            const data = payload.data || payload;

            if (['qucik_update', 'info', 'success', 'warning', 'error'].includes(data.notification_type || '') && !data.data?.post_id) {
                fetchNotifications(page, targetNotificationId);
            }
        };

        socket.on('notification_message', onNotification);
        return () => {
            socket.off('notification_message', onNotification);
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [socket, page, targetNotificationId]);

    useEffect(() => {
        if (!shouldOpenChat || !paramChatUserId || !targetNotificationId) return;
        if (openedChatForRef.current === targetNotificationId) return;

        const parsedUserId = Number(paramChatUserId);
        if (!Number.isFinite(parsedUserId)) return;

        openedChatForRef.current = targetNotificationId;
        void openChatWithUser(parsedUserId, paramChatUserName || 'User');
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [shouldOpenChat, paramChatUserId, paramChatUserName, targetNotificationId, focusTrigger]);

    useEffect(() => {
        if (!targetNotificationId || manualPageChangeRef.current) {
            setIsLocatingNotification(false);
            return;
        }
        if (loadingNotifications) return;

        const found = notifications.find(n => String(n.id) === targetNotificationId);
        if (found) {
            autoNavigatedForRef.current = targetNotificationId;
            setIsLocatingNotification(false);
            setHighlightId(String(targetNotificationId));

            if (shouldOpenChat && openedChatForRef.current !== targetNotificationId) {
                const otherUserId = (found as DMTNotification & { other_user_id?: number; sender?: { id: number }; user?: { id: number } }).other_user_id
                    || found.sender_id
                    || (found as DMTNotification & { sender?: { id: number } }).sender?.id
                    || (found as DMTNotification & { user?: { id: number } }).user?.id;
                const senderName = found.user_name || found.sender_name || (typeof found.data?.sender_name === 'string' ? found.data.sender_name : '') || paramChatUserName || 'System';
                if (otherUserId) {
                    openedChatForRef.current = targetNotificationId;
                    void openChatWithUser(otherUserId, senderName);
                }
            }

            const scrollTimer = setTimeout(() => {
                const el = document.getElementById(`notification-${targetNotificationId}`);
                if (el) {
                    el.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
                }
            }, 300);

            const highlightTimer = setTimeout(() => {
                setHighlightId(null);
            }, 3000);

            return () => {
                clearTimeout(scrollTimer);
                clearTimeout(highlightTimer);
            };
        }

        if (autoNavigatedForRef.current !== targetNotificationId) {
            if (typeof targetPage === 'number' && targetPage >= 1 && targetPage <= totalPages && targetPage !== page) {
                autoNavigatedForRef.current = targetNotificationId;
                setIsLocatingNotification(true);
                setPage(targetPage);
                return;
            } else if (targetPage === undefined && page < totalPages) {
                setIsLocatingNotification(true);
                setPage(prev => prev + 1);
                return;
            } else {
                autoNavigatedForRef.current = targetNotificationId;
            }
        }

        setIsLocatingNotification(false);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [targetNotificationId, shouldOpenChat, paramChatUserName, notifications, loadingNotifications, page, totalPages, targetPage, focusTrigger]);

    useEffect(() => {
        apiUsers.list()
            .then(setUsers)
            .catch(console.error)
            .finally(() => setLoading(false));
    }, []);

    const fetchSeq = useRef(0);
    const chatReqRef = useRef(0);

    useEffect(() => {
        return () => {
            fetchSeq.current = -1; // Prevent updates after unmount
            chatReqRef.current = -1;
        };
    }, []);

    useEffect(() => {
        fetchNotifications(page, targetNotificationId);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [page, targetNotificationId]);

    const fetchNotifications = async (currentPage = 1, focusNotificationId: string | null = targetNotificationId) => {
        const seq = ++fetchSeq.current;
        setLoadingNotifications(true);
        try {
            const response = await apiNotifications.quickUpdates({
                page: currentPage,
                page_size: 10,
                ...(focusNotificationId ? { notification_id: focusNotificationId } : {}),
            });
            if (seq !== fetchSeq.current) return; // Ignore if a newer request has started or component unmounted

            if (response.data && Array.isArray(response.data)) {
                setNotifications(response.data);
                setTotalPages(Math.max(1, response.pagination?.total_pages ?? 1));
                setTargetPage(response.pagination?.target_page !== undefined ? response.pagination.target_page : undefined);
            } else if (response.data && response.data.results) {
                setNotifications(response.data.results);
                setTotalPages(Math.max(1, Math.ceil(response.data.count / 10)));
                setTargetPage(undefined);
            } else {
                setNotifications([]);
                setTotalPages(1);
                setTargetPage(undefined);
            }
        } catch (err) {
            if (seq !== fetchSeq.current) return;
            console.error('Failed to fetch notifications', err);
        } finally {
            if (seq === fetchSeq.current) {
                setLoadingNotifications(false);
            }
        }
    };

    const openChatWithUser = async (otherUserId: number, senderName: string) => {
        const seq = ++chatReqRef.current;
        setChatHistoryModal({ isOpen: true, other_user_id: otherUserId, user_name: senderName });
        setLoadingHistory(true);
        try {
            const res = await apiNotifications.chatHistory(otherUserId, 1);
            if (seq !== chatReqRef.current) return;

            if (res?.data && Array.isArray(res.data)) {
                setChatHistory([...res.data].reverse());
            } else if (res?.data?.data && Array.isArray(res.data.data)) {
                setChatHistory([...res.data.data].reverse());
            } else {
                setChatHistory([]);
            }
        } catch (err) {
            if (seq !== chatReqRef.current) return;
            console.error('Failed to fetch chat history', err);
            toast.error('Failed to load chat history.');
        } finally {
            if (seq === chatReqRef.current) {
                setLoadingHistory(false);
            }
        }
    };

    const handleProfileClick = async (n: DMTNotification & { other_user_id?: number; sender?: { id: number }; user?: { id: number } }, senderName: string) => {
        const otherUserId = n.other_user_id || n.sender_id || n.sender?.id || n.user?.id;
        if (!otherUserId) {
            toast.error('Could not identify user for chat history.');
            return;
        }
        await openChatWithUser(otherUserId, senderName);
    };


    const filteredUsers = users.filter(
        (u) =>
            u.username.toLowerCase().includes(searchQuery.toLowerCase()) ||
            u.email.toLowerCase().includes(searchQuery.toLowerCase()) ||
            (u.first_name && u.first_name.toLowerCase().includes(searchQuery.toLowerCase())) ||
            (u.last_name && u.last_name.toLowerCase().includes(searchQuery.toLowerCase()))
    );

    const filteredIds = filteredUsers.map((u) => Number(u.id));
    const selectedFiltered = filteredIds.filter((id) => selectedIds.has(id));
    const allFilteredSelected = filteredIds.length > 0 && selectedFiltered.length === filteredIds.length;
    const someFilteredSelected = selectedFiltered.length > 0 && selectedFiltered.length < filteredIds.length;

    const toggleSelectAll = () => {
        if (status) setStatus(null);
        setSelectedIds((prev) => {
            const next = new Set(prev);
            if (allFilteredSelected) {
                filteredIds.forEach((id) => next.delete(id));
            } else {
                filteredIds.forEach((id) => next.add(id));
            }
            return next;
        });
    };

    const toggleUser = (id: number) => {
        if (status) setStatus(null);
        setSelectedIds((prev) => {
            const next = new Set(prev);
            next.has(id) ? next.delete(id) : next.add(id);
            return next;
        });
    };

    const handleSend = async (e: React.FormEvent) => {
        e.preventDefault();
        if (selectedIds.size === 0 || !message) return;
        setSending(true);
        setStatus(null);
        try {
            const result = await apiNotifications.sendBulk({
                recipient_ids: [...selectedIds],
                title: title || 'Manual Notification',
                message,
                notification_type: type,
            });
            if (result.failed && result.failed.length > 0 && result.sent === 0) {
                setStatus({ kind: 'error', message: `Failed to send to all ${result.failed.length} recipients.` });
            } else if (result.failed && result.failed.length > 0) {
                setStatus({ kind: 'partial', message: `Sent to ${result.sent} user${result.sent !== 1 ? 's' : ''}. ${result.failed.length} failed.` });
            } else {
                setStatus({ kind: 'success', message: `Notification sent to ${result.sent} user${result.sent !== 1 ? 's' : ''} successfully.` });
                toast.success('Message sent successfully');
                setTitle('');
                setMessage('');
                setSelectedIds(new Set());
                setSearchQuery('');
            }
        } catch (err: unknown) {
            const errorMessage = err instanceof Error ? err.message : (err as { message?: string })?.message || 'Failed to send notification';
            setStatus({ kind: 'error', message: errorMessage });
        } finally {
            setSending(false);
        }
    };

    const displayName = (u: User) =>
        u.first_name ? `${u.first_name} ${u.last_name || ''}`.trim() : u.username;

    const recipientLabel = () => {
        if (selectedIds.size === 0) return null;
        if (selectedIds.size <= 3) {
            return users.filter((u) => selectedIds.has(Number(u.id))).map(displayName).join(', ');
        }
        return `${selectedIds.size} users selected`;
    };

    return (
        <div className="min-h-full bg-[#F3F4F6] px-2.5 py-3 sm:p-6 lg:p-8 overflow-x-hidden">
            <div className="max-w-7xl w-full mx-auto">

                {/* Header */}
                <header className="mb-4 sm:mb-8 bg-white rounded-xl sm:rounded-2xl border border-primary/20 shadow-sm px-3.5 sm:px-8 py-3.5 sm:py-6 flex flex-col sm:flex-row items-start sm:items-center gap-3 sm:gap-4">
                    <div className="flex items-center gap-3 sm:gap-4">
                        <div className="w-9 h-9 sm:w-12 sm:h-12 rounded-lg sm:rounded-xl bg-primary/90 flex items-center justify-center shadow-md shadow-primary/30 shrink-0">
                            <MessageSquare className="w-5 h-5 sm:w-6 sm:h-6 text-white" />
                        </div>
                        <div>
                            <h1 className="text-lg sm:text-2xl font-bold text-gray-900">Quick Updates</h1>
                            <p className="text-primary-dark text-xs sm:text-sm font-medium mt-0.5">Send updates to your team members</p>
                        </div>
                    </div>
                    {selectedIds.size > 0 && (
                        <div className="sm:ml-auto flex items-center gap-2 bg-primary/20 text-primary-dark text-xs sm:text-sm font-bold px-2.5 sm:px-4 py-1.5 sm:py-2 rounded-full">
                            <Users className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
                            {selectedIds.size} selected
                        </div>
                    )}
                </header>

                <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 sm:gap-6">

                    {/* ── User list panel ── */}
                    <div className="lg:col-span-1 bg-white border border-primary/20 rounded-2xl shadow-sm overflow-hidden flex flex-col h-[20rem] sm:h-[24rem] md:h-[28rem] lg:h-[48.125rem]">

                        {/* Panel header */}
                        <div className="px-3.5 sm:px-4 py-2.5 sm:py-3 bg-primary/90 flex items-center gap-2">
                            <Users className="w-4 h-4 text-white/80" />
                            <span className="text-white font-semibold text-sm">Team Members</span>
                            {!loading && (
                                <span className="ml-auto text-white/70 text-xs">{filteredUsers.length} users</span>
                            )}
                        </div>

                        {/* Search */}
                        <div className="p-2.5 sm:p-3 border-b border-gray-200 bg-white space-y-2">
                            <div className="relative">
                                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-primary/80" />
                                <input
                                    type="text"
                                    placeholder="Search users..."
                                    className="w-full pl-9 pr-4 py-2 bg-white border border-gray-200 rounded-lg text-sm text-gray-800 placeholder-gray-400 focus:outline-none focus:border-gray-400 focus:ring-2 focus:ring-gray-100 transition"
                                    value={searchQuery}
                                    onChange={(e) => setSearchQuery(e.target.value)}
                                />
                            </div>

                            {!loading && filteredUsers.length > 0 && (
                                <div className="flex items-center gap-3 px-1 select-none">
                                    <Checkbox
                                        checked={allFilteredSelected}
                                        indeterminate={someFilteredSelected}
                                        onChange={toggleSelectAll}
                                        ariaLabel="Select all visible users"
                                    />
                                    <span
                                        onClick={toggleSelectAll}
                                        className="text-xs font-semibold text-primary-dark hover:text-primary-dark transition cursor-pointer"
                                    >
                                        {allFilteredSelected ? 'Deselect all' : 'Select all'}
                                        <span className="text-primary/80 ml-1">({filteredUsers.length})</span>
                                    </span>
                                </div>
                            )}
                        </div>

                        {/* User rows */}
                        <div className="flex-1 overflow-y-auto p-2 space-y-1">
                            {loading ? (
                                <div className="p-6 text-center text-primary/80 text-sm">Loading users...</div>
                            ) : filteredUsers.length === 0 ? (
                                <div className="p-6 text-center text-primary/80 text-sm">No users found</div>
                            ) : (
                                filteredUsers.map((u) => {
                                    const uid = Number(u.id);
                                    const selected = selectedIds.has(uid);
                                    return (
                                        <div
                                            key={u.id}
                                            onClick={() => toggleUser(uid)}
                                            className={`w-full text-left p-2.5 sm:p-3 rounded-xl flex items-center gap-2.5 sm:gap-3 cursor-pointer transition select-none ${selected
                                                ? 'bg-gray-100 border border-gray-300 shadow-sm'
                                                : 'hover:bg-gray-100 border border-transparent'
                                                }`}
                                        >
                                            <Checkbox
                                                checked={selected}
                                                onChange={() => { }} // Parent div handles the click event via bubbling
                                                ariaLabel={`Select ${displayName(u)}`}
                                                size="sm"
                                            />
                                            <div className={`w-8 h-8 sm:w-9 sm:h-9 rounded-full flex items-center justify-center flex-shrink-0 border transition ${selected ? 'bg-primary/90 border-primary/80' : 'bg-gray-100 border-gray-200'
                                                }`}>
                                                <UserIcon className={`w-4 h-4 ${selected ? 'text-white' : 'text-primary'}`} />
                                            </div>
                                            <div className="flex-1 min-w-0">
                                                <p className="text-xs sm:text-sm font-semibold text-gray-800 truncate">{displayName(u)}</p>
                                                <p className="text-[11px] sm:text-xs text-accent truncate">{u.email}</p>
                                            </div>
                                        </div>
                                    );
                                })
                            )}
                        </div>
                    </div>

                    {/* ── Right side panels ── */}
                    <div className="lg:col-span-2 flex flex-col gap-4 sm:gap-6 min-h-0 lg:h-[48.125rem]">

                        {/* ── Compose panel ── */}
                        <div className="bg-white border border-primary/20 rounded-2xl shadow-sm overflow-hidden flex flex-col flex-1 min-h-0">

                            {/* Panel header */}
                            <div className="px-3.5 sm:px-6 py-2.5 sm:py-3 bg-primary/90 flex items-center gap-2">
                                <MessageSquare className="w-4 h-4 text-white/80" />
                                <span className="text-white font-semibold text-sm">Compose Message</span>
                            </div>

                            <div className="flex-1 p-3.5 sm:p-6 overflow-y-auto custom-scrollbar">
                                {selectedIds.size > 0 ? (
                                    <form onSubmit={handleSend} className="space-y-4 sm:space-y-5 h-full flex flex-col">

                                        {/* Recipient badge */}
                                        <div className="flex items-center gap-2.5 sm:gap-4 p-3 sm:p-4 bg-white rounded-xl border border-gray-200">
                                            <div className="p-1.5 sm:p-2 bg-primary/90 rounded-full shadow shadow-primary/30 shrink-0">
                                                <Users className="w-4 h-4 sm:w-5 sm:h-5 text-white" />
                                            </div>
                                            <div className="min-w-0 flex-1">
                                                <p className="text-[0.625rem] text-primary uppercase font-bold tracking-wider">
                                                    {selectedIds.size === 1 ? 'Recipient' : `Recipients (${selectedIds.size})`}
                                                </p>
                                                <p className="text-xs sm:text-sm font-bold text-gray-800 break-words leading-tight">{recipientLabel()}</p>
                                            </div>
                                            <button
                                                type="button"
                                                onClick={() => setSelectedIds(new Set())}
                                                className="ml-auto text-xs text-primary/80 hover:text-rose-500 transition font-medium shrink-0 cursor-pointer"
                                            >
                                                Clear
                                            </button>
                                        </div>


                                        {/* Notification Type */}
                                        <div>
                                            <label className="block text-xs font-bold text-gray-500 uppercase tracking-wider mb-2">
                                                Notification Type
                                            </label>
                                            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 sm:gap-3">
                                                <button
                                                    type="button"
                                                    onClick={() => setType('info')}
                                                    className={`p-2.5 sm:p-3 rounded-xl border flex flex-col items-center gap-1.5 sm:gap-2 transition-all cursor-pointer ${type === 'info' ? 'bg-primary/5 border-primary ring-2 ring-primary/30' : 'bg-white border-gray-200 hover:border-primary/50'}`}
                                                >
                                                    <Info className="w-5 h-5 sm:w-6 sm:h-6 text-primary" />
                                                    <span className={`text-[10px] sm:text-xs font-bold uppercase tracking-wider ${type === 'info' ? 'text-primary' : 'text-gray-500'}`}>Info</span>
                                                </button>
                                                <button
                                                    type="button"
                                                    onClick={() => setType('success')}
                                                    className={`p-2.5 sm:p-3 rounded-xl border flex flex-col items-center gap-1.5 sm:gap-2 transition-all cursor-pointer ${type === 'success' ? 'bg-green/5 border-green ring-2 ring-green/30' : 'bg-white border-gray-200 hover:border-green/50'}`}
                                                >
                                                    <CheckCircle className="w-5 h-5 sm:w-6 sm:h-6 text-green" />
                                                    <span className={`text-[10px] sm:text-xs font-bold uppercase tracking-wider ${type === 'success' ? 'text-green' : 'text-gray-500'}`}>Success</span>
                                                </button>
                                                <button
                                                    type="button"
                                                    onClick={() => setType('warning')}
                                                    className={`p-2.5 sm:p-3 rounded-xl border flex flex-col items-center gap-1.5 sm:gap-2 transition-all cursor-pointer ${type === 'warning' ? 'bg-warning/5 border-warning ring-2 ring-warning/30' : 'bg-white border-gray-200 hover:border-warning/50'}`}
                                                >
                                                    <AlertTriangle className="w-5 h-5 sm:w-6 sm:h-6 text-warning" />
                                                    <span className={`text-[10px] sm:text-xs font-bold uppercase tracking-wider ${type === 'warning' ? 'text-warning' : 'text-gray-500'}`}>Warning</span>
                                                </button>
                                                <button
                                                    type="button"
                                                    onClick={() => setType('error')}
                                                    className={`p-2.5 sm:p-3 rounded-xl border flex flex-col items-center gap-1.5 sm:gap-2 transition-all cursor-pointer ${type === 'error' ? 'bg-destructive/5 border-destructive ring-2 ring-destructive/30' : 'bg-white border-gray-200 hover:border-destructive/50'}`}
                                                >
                                                    <XCircle className="w-5 h-5 sm:w-6 sm:h-6 text-destructive" />
                                                    <span className={`text-[10px] sm:text-xs font-bold uppercase tracking-wider ${type === 'error' ? 'text-destructive' : 'text-gray-500'}`}>Error</span>
                                                </button>
                                            </div>
                                        </div>

                                        {/* Title */}
                                        <div>
                                            <label className="block text-xs font-bold text-gray-500 uppercase tracking-wider mb-2">
                                                Title
                                            </label>
                                            <input
                                                type="text"
                                                placeholder="Brief summary..."
                                                className="w-full px-3.5 sm:px-4 py-2.5 sm:py-3 bg-white border border-gray-200 rounded-xl text-xs sm:text-sm text-gray-800 placeholder-gray-400 focus:outline-none focus:border-gray-400 focus:ring-2 focus:ring-gray-100 transition"
                                                value={title}
                                                onChange={(e) => {
                                                    setTitle(e.target.value);
                                                    if (status) setStatus(null);
                                                }}
                                            />
                                        </div>

                                        {/* Message */}
                                        <div className="flex-1 flex flex-col">
                                            <label className="block text-xs font-bold text-gray-500 uppercase tracking-wider mb-2">
                                                Message
                                            </label>
                                            <textarea
                                                placeholder="Type your message here..."
                                                rows={4}
                                                className="flex-1 w-full px-3.5 sm:px-4 py-2.5 sm:py-3 bg-white border border-gray-200 rounded-xl text-xs sm:text-sm text-gray-800 placeholder-gray-400 focus:outline-none focus:border-gray-400 focus:ring-2 focus:ring-gray-100 transition resize-none"
                                                value={message}
                                                onChange={(e) => {
                                                    setMessage(e.target.value);
                                                    if (status) setStatus(null);
                                                }}
                                                required
                                            />
                                        </div>

                                        {/* Status feedback */}
                                        {status && (
                                            <div className={`p-3.5 sm:p-4 rounded-xl flex items-center gap-2.5 sm:gap-3 text-xs sm:text-sm font-medium ${status.kind === 'success'
                                                ? 'bg-emerald-50 border border-emerald-200 text-emerald-700'
                                                : status.kind === 'partial'
                                                    ? 'bg-amber-50 border border-amber-200 text-amber-700'
                                                    : 'bg-rose-50 border border-rose-200 text-rose-700'
                                                }`}>
                                                {status.kind === 'success' ? (
                                                    <CheckCircle className="w-4 h-4 sm:w-5 sm:h-5 flex-shrink-0" />
                                                ) : status.kind === 'partial' ? (
                                                    <AlertTriangle className="w-4 h-4 sm:w-5 sm:h-5 flex-shrink-0" />
                                                ) : (
                                                    <XCircle className="w-4 h-4 sm:w-5 sm:h-5 flex-shrink-0" />
                                                )}
                                                {status.message}
                                            </div>
                                        )}

                                        {/* Send button */}
                                        <button
                                            type="submit"
                                            disabled={sending || !message}
                                            className="w-full bg-primary/90 hover:bg-primary-dark active:bg-primary-dark text-white font-bold py-3 sm:py-4 rounded-xl shadow-md shadow-primary/30 flex items-center justify-center gap-2 transition-all disabled:opacity-40 disabled:cursor-not-allowed group text-xs sm:text-sm cursor-pointer"
                                        >
                                            {sending ? (
                                                <span className="flex items-center gap-2">
                                                    <span className="w-4 h-4 rounded-full border-2 border-white border-t-transparent animate-spin" />
                                                    Sending...
                                                </span>
                                            ) : (
                                                <>
                                                    <span>Send to {selectedIds.size} {selectedIds.size === 1 ? 'User' : 'Users'}</span>
                                                    <Send className="w-4 h-4 group-hover:translate-x-1 group-hover:-translate-y-0.5 transition-transform duration-200" />
                                                </>
                                            )}
                                        </button>
                                        <div className="h-1 sm:h-2 shrink-0"></div>
                                    </form>
                                ) : (
                                    <div className="h-full flex flex-col items-center justify-center text-center p-6 sm:p-12">
                                        <div className="w-14 h-14 sm:w-20 sm:h-20 bg-gray-50 rounded-full flex items-center justify-center mb-3 sm:mb-5 border-2 border-gray-200">
                                            <MessageSquare className="w-7 h-7 sm:w-9 sm:h-9 text-gray-400" />
                                        </div>
                                        <h3 className="text-lg sm:text-xl font-bold text-gray-700 mb-1.5 sm:mb-2">No Recipients Yet</h3>
                                        <p className="text-accent text-xs sm:text-sm max-w-xs leading-relaxed">
                                            Select one or more team members from the Team Members list to start composing your message.
                                        </p>
                                    </div>
                                )}
                            </div>
                        </div>

                        {/* ── Received Notifications panel ── */}
                        <div className="bg-white border border-primary/20 rounded-2xl shadow-sm overflow-hidden flex flex-col min-h-[14rem] sm:min-h-[15.625rem] max-h-[22rem] sm:max-h-[23.4375rem]">
                            {/* Panel header */}
                            <div className="px-3.5 sm:px-6 py-2.5 sm:py-3 bg-primary/90 flex items-center justify-between">
                                <div className="flex items-center gap-2">
                                    <Bell className="w-4 h-4 text-white/80" />
                                    <span className="text-white font-semibold text-sm">Messages</span>
                                </div>
                                {notifications.filter(n => !n.is_read).length > 0 && (
                                    <span className="bg-white/20 text-white text-xs font-bold px-2 py-0.5 rounded-full">
                                        {notifications.filter(n => !n.is_read).length} New
                                    </span>
                                )}
                            </div>

                            <div className="flex-1 overflow-y-auto">
                                {loadingNotifications || isLocatingNotification ? (
                                    <div className="p-8 flex flex-col items-center justify-center gap-2">
                                        <div className="w-6 h-6 rounded-full border-2 border-primary/30 border-t-primary animate-spin" />
                                        {isLocatingNotification && (
                                            <p className="text-xs text-muted-foreground font-medium">Locating message...</p>
                                        )}
                                    </div>
                                ) : notifications.length === 0 ? (
                                    <div className="p-8 text-center text-gray-500 text-sm">
                                        No notifications yet.
                                    </div>
                                ) : (
                                    <div className="divide-y divide-gray-100">
                                        {notifications.map((n) => {
                                            const style = getNotificationStyle(n.notification_type);

                                            const senderName = n.user_name || n.data?.sender_name;
                                            const initials = senderName
                                                ? senderName.split(/\s+/).map((w: string) => w[0]).join('').substring(0, 2).toUpperCase()
                                                : '';
                                            const senderUser = users.find(u => {
                                                const fullName = `${u.first_name || ''} ${u.last_name || ''}`.trim();
                                                return fullName === senderName || u.username === senderName || u.email === senderName;
                                            });
                                            const avatarUrl = senderUser?.avatar_url || senderUser?.profile_picture || n.data?.sender_avatar;
                                            const showImage = avatarUrl && !imageErrors[String(n.id)];

                                            return (
                                                <div
                                                    key={n.id}
                                                    id={`notification-${n.id}`}
                                                    onClick={() => handleProfileClick(n, senderName || 'System')}
                                                    className={`p-3 sm:p-4 flex items-start gap-2.5 sm:gap-3 transition-all duration-1000 relative cursor-pointer ${highlightId === String(n.id) ? 'bg-accent/20 ring-2 ring-accent shadow-md rounded-xl z-10 m-1' : 'hover:bg-gray-50'}`}
                                                >
                                                    <div className={`w-9 h-9 sm:w-10 sm:h-10 rounded-full flex items-center justify-center shrink-0 ${senderName && !showImage ? 'bg-slate-200 text-slate-600' : (!showImage ? style.bg : '')} overflow-hidden`}>
                                                        {showImage ? (
                                                            <img
                                                                src={getFileUrl(avatarUrl)}
                                                                alt={senderName || 'User'}
                                                                className="w-full h-full object-cover"
                                                                onError={() => setImageErrors(prev => ({ ...prev, [String(n.id)]: true }))}
                                                            />
                                                        ) : senderName ? (
                                                            <span className="text-xs sm:text-sm font-medium tracking-wide">{initials}</span>
                                                        ) : (
                                                            style.icon
                                                        )}
                                                    </div>
                                                    <div className="flex-1 min-w-0 pt-0.5">
                                                        <div className="flex items-start justify-between gap-1.5 sm:gap-2">
                                                            <div className="min-w-0 flex-1">
                                                                <h4 className="text-xs sm:text-[0.9375rem] font-bold text-gray-900 break-words leading-tight">
                                                                    {senderName || 'System'}
                                                                </h4>
                                                                {(n.title || !senderName) && (
                                                                    <p className="text-[11px] sm:text-[0.875rem] text-gray-500 mb-0.5 leading-snug break-words">
                                                                        {n.title || 'System'}
                                                                    </p>
                                                                )}
                                                            </div>
                                                            <div className="flex flex-col sm:flex-row items-end sm:items-center gap-1 sm:gap-2 shrink-0">
                                                                <div className="flex items-center gap-1.5">
                                                                    <span className={`text-[0.5625rem] sm:text-[0.625rem] font-bold uppercase tracking-wider px-1 sm:px-1.5 py-0.5 rounded ${style.bg} ${style.textClass}`}>
                                                                        {n.notification_type === 'qucik_update' ? 'INFO' : (n.notification_type || 'INFO')}
                                                                    </span>
                                                                    {!n.is_read && (
                                                                        <span className="w-2 h-2 sm:w-2.5 sm:h-2.5 bg-primary rounded-full shrink-0" title="Unread" />
                                                                    )}
                                                                </div>
                                                                <span className="text-[0.625rem] sm:text-[0.6875rem] font-medium text-gray-400 whitespace-nowrap">
                                                                    {new Date(n.created_at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}
                                                                </span>
                                                            </div>
                                                        </div>
                                                        <p className="text-xs sm:text-[0.875rem] text-gray-800 break-words whitespace-pre-wrap leading-relaxed mt-1">{n.message}</p>
                                                    </div>
                                                </div>
                                            );
                                        })}
                                    </div>
                                )}
                            </div>

                            {/* Pagination Controls */}
                            {totalPages > 1 && !loadingNotifications && !isLocatingNotification && (
                                <div className="px-3 sm:px-4 py-2 border-t border-gray-100 flex items-center justify-between bg-gray-50/80 shrink-0">
                                    <button
                                        onClick={() => {
                                            manualPageChangeRef.current = true;
                                            setIsLocatingNotification(false);
                                            setPage(p => Math.max(1, p - 1));
                                        }}
                                        disabled={page === 1}
                                        className="px-2.5 sm:px-3 py-1 sm:py-1.5 text-xs font-semibold bg-white border border-gray-200 rounded shadow-sm text-gray-700 hover:bg-gray-50 hover:text-primary transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                                    >
                                        Previous
                                    </button>
                                    <span className="text-[11px] sm:text-xs font-medium text-gray-500">
                                        Page <span className="font-bold text-gray-700">{page}</span> of <span className="font-bold text-gray-700">{totalPages}</span>
                                    </span>
                                    <button
                                        onClick={() => {
                                            manualPageChangeRef.current = true;
                                            setIsLocatingNotification(false);
                                            setPage(p => Math.min(totalPages, p + 1));
                                        }}
                                        disabled={page >= totalPages}
                                        className="px-2.5 sm:px-3 py-1 sm:py-1.5 text-xs font-semibold bg-white border border-gray-200 rounded shadow-sm text-gray-700 hover:bg-gray-50 hover:text-primary transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                                    >
                                        Next
                                    </button>
                                </div>
                            )}
                        </div>
                    </div>
                </div>
            </div>

            {/* Chat History Modal */}
            {chatHistoryModal.isOpen && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-3 sm:p-4 animate-in fade-in duration-200">
                    <div className="bg-white rounded-2xl shadow-2xl w-full max-w-lg overflow-hidden flex flex-col h-[30rem] sm:h-[37.5rem] max-h-[90vh] animate-in zoom-in-95 duration-200">
                        <div className="px-4 sm:px-6 py-3 sm:py-4 border-b border-gray-100 flex items-center justify-between bg-white relative z-10 shadow-sm shrink-0">
                            <div className="flex items-center gap-2.5 sm:gap-3 min-w-0">
                                <div className="w-8 h-8 sm:w-10 sm:h-10 rounded-full bg-primary/10 flex items-center justify-center shadow-inner shrink-0">
                                    <MessageSquare className="w-4 h-4 sm:w-5 sm:h-5 text-primary" />
                                </div>
                                <div className="min-w-0">
                                    <h3 className="font-bold text-gray-900 text-sm sm:text-base truncate">Chat History</h3>
                                    <p className="text-[11px] sm:text-xs text-gray-500 font-medium truncate">with <span className="text-primary-dark">{chatHistoryModal.user_name}</span></p>
                                </div>
                            </div>
                            <button
                                onClick={() => setChatHistoryModal({ isOpen: false })}
                                className="p-1.5 sm:p-2 hover:bg-gray-100 rounded-full transition-colors group shrink-0 cursor-pointer"
                            >
                                <XCircle className="w-5 h-5 sm:w-6 sm:h-6 text-gray-400 group-hover:text-rose-500 transition-colors" />
                            </button>
                        </div>

                        <div className="flex-1 overflow-y-auto p-3 sm:p-6 bg-[#F9FAFB] custom-scrollbar flex flex-col gap-3 sm:gap-4">
                            {loadingHistory ? (
                                <div className="flex flex-col items-center justify-center flex-1 py-12 gap-3 h-full">
                                    <div className="w-7 h-7 sm:w-8 sm:h-8 border-3 border-primary/30 border-t-primary rounded-full animate-spin"></div>
                                    <span className="text-xs sm:text-sm font-medium text-gray-500 animate-pulse">Loading history...</span>
                                </div>
                            ) : chatHistory.length === 0 ? (
                                <div className="flex-1 flex flex-col items-center justify-center text-center p-6 sm:p-8 opacity-80">
                                    <div className="w-12 h-12 sm:w-16 sm:h-16 bg-white rounded-full flex items-center justify-center mb-3 sm:mb-4 shadow-sm border border-gray-100">
                                        <MessageSquare className="w-6 h-6 sm:w-8 sm:h-8 text-gray-300" />
                                    </div>
                                    <p className="text-xs sm:text-sm text-gray-500 font-medium">No messages yet.</p>
                                </div>
                            ) : (
                                chatHistory.map((item, idx) => {
                                    const isSentByMe = item.is_sent_by_me === true || item.is_sent_by_me === 'true' || item.is_sent_by_me === 1;

                                    return (
                                        <div key={idx} className={`flex ${isSentByMe ? 'justify-end' : 'justify-start'}`}>
                                            <div className={`max-w-[85%] sm:max-w-[80%] rounded-2xl px-3 sm:px-4 py-2.5 sm:py-3 shadow-sm ${isSentByMe
                                                ? 'bg-primary text-white rounded-tr-sm'
                                                : 'bg-white border border-gray-100 text-gray-800 rounded-tl-sm'
                                                }`}>
                                                {!isSentByMe && (
                                                    <div className="text-[0.625rem] sm:text-[0.6875rem] font-bold text-primary-dark mb-0.5 sm:mb-1">
                                                        {item.user_name || chatHistoryModal.user_name || 'User'}
                                                    </div>
                                                )}
                                                {item.title && (
                                                    <div className={`text-xs sm:text-[0.8125rem] font-bold mb-0.5 sm:mb-1 ${isSentByMe ? 'text-white' : 'text-gray-900'}`}>
                                                        {item.title}
                                                    </div>
                                                )}
                                                {item.message && (
                                                    <p className={`text-xs sm:text-[0.875rem] leading-relaxed break-words ${isSentByMe ? 'text-white/90' : 'text-gray-700'}`}>
                                                        {item.message}
                                                    </p>
                                                )}
                                                {!item.title && !item.message && (
                                                    <p className={`text-xs sm:text-[0.875rem] leading-relaxed break-words ${isSentByMe ? 'text-white/90' : 'text-gray-700'}`}>
                                                        {JSON.stringify(item)}
                                                    </p>
                                                )}
                                                <div className={`text-[0.5625rem] sm:text-[0.625rem] mt-1 sm:mt-1.5 text-right ${isSentByMe ? 'text-white/70' : 'text-gray-400'}`}>
                                                    {item.created_at ? new Date(item.created_at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : ''}
                                                </div>
                                            </div>
                                        </div>
                                    );
                                })
                            )}
                        </div>

                    </div>
                </div>
            )}
        </div>
    );
}


