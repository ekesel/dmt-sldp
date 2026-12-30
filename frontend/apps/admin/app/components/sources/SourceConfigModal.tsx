'use client';

import React, { useState, useEffect } from 'react';
import { Modal, Badge } from '../UIComponents';
import { sources as sourcesApi } from '@dmt/api';
import { Loader2 } from 'lucide-react';
import { toast } from 'react-hot-toast';
import { PasswordInput } from '@dmt/ui';
import { getMaskedApiToken } from '../../lib/maskToken';

interface SourceConfigModalProps {
    isOpen: boolean;
    onClose: () => void;
    projectId: string;
    source?: any;
    onSuccess: () => void;
}

const SOURCE_TYPES = [
    { value: 'jira', label: 'Jira', group: 'Project Management' },
    { value: 'clickup', label: 'ClickUp', group: 'Project Management' },
    { value: 'azure_devops', label: 'Azure DevOps (Boards)', group: 'Project Management' },
    { value: 'github', label: 'GitHub (Code & PRs)', group: 'Git / Code Analysis' },
    { value: 'azure_devops_git', label: 'Azure DevOps (Git & PRs)', group: 'Git / Code Analysis' },
];

export function SourceConfigModal({ isOpen, onClose, projectId, source, onSuccess }: SourceConfigModalProps) {
    const [formData, setFormData] = useState({
        name: '',
        source_type: '',
        base_url: '',
        api_key: '',
        username: '',
        active_folder_id: '',
        active_folder_name: '',
        repos: '', // comma separated list
    });
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [folders, setFolders] = useState<{ id: string; name: string }[]>([]);
    const [isLoadingFolders, setIsLoadingFolders] = useState(false);

    useEffect(() => {
        if (source) {
            setFormData({
                name: source.name,
                source_type: source.source_type,
                base_url: source.base_url || '',
                api_key: '', // Don't show existing API key
                username: source.username || '',
                active_folder_id: source.config_json?.active_folder_id || '',
                active_folder_name: source.config_json?.active_folder_name || '',
                repos: source.config_json?.repos?.join(', ') || '',
            });

            // Fetch available folders for this source
            const fetchFolders = async () => {
                setIsLoadingFolders(true);
                try {
                    const response = await (sourcesApi as any).remoteFolders(source.id);
                    if (response.status === 'success' && response.folders) {
                        setFolders(response.folders);
                    }
                } catch (error) {
                    console.error("Failed to load generic folders:", error);
                } finally {
                    setIsLoadingFolders(false);
                }
            };
            fetchFolders();
        } else {
            setFormData({ name: '', source_type: '', base_url: '', api_key: '', username: '', active_folder_id: '', active_folder_name: '', repos: '' });
            setFolders([]);
        }
    }, [source, isOpen]);

    const handleFolderChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
        const selectedId = e.target.value;
        const selectedFolder = folders.find(f => f.id === selectedId);
        setFormData(prev => ({
            ...prev,
            active_folder_id: selectedId,
            active_folder_name: selectedFolder ? selectedFolder.name : ''
        }));
    };

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setIsSubmitting(true);

        try {
            const payload = {
                ...formData,
                project: projectId,
                config_json: {
                    ...(source?.config_json || {}),
                    active_folder_id: formData.active_folder_id,
                    active_folder_name: formData.active_folder_name,
                    repos: formData.repos ? formData.repos.split(',').map(r => r.trim()).filter(Boolean) : []
                }
            };

            // Remove flat mapped items so they aren't rejected by strict serializers if they aren't models fields
            delete (payload as any).active_folder_id;
            delete (payload as any).active_folder_name;
            delete (payload as any).repos;

            if (source && !formData.api_key) {
                delete (payload as any).api_key;
            }

            if (source) {
                await (sourcesApi as any).update(source.id, payload);
                toast.success("Source updated successfully");
            } else {
                await (sourcesApi as any).create(payload);
                toast.success("Source created successfully");
            }
            onSuccess();
            onClose();
        } catch (error: any) {
            console.error(error);
            toast.error("Failed to save source configuration");
        } finally {
            setIsSubmitting(false);
        }
    };

    let maskedToken: string | null = null;
    let apiTokenPlaceholder = 'Enter API Token';
    let apiTokenInputClassName = 'bg-muted/50 px-3 py-1.5 text-sm';
    if (source) {
        maskedToken = getMaskedApiToken(source);
        apiTokenPlaceholder = maskedToken;
        apiTokenInputClassName = 'bg-muted/50 px-3 py-1.5 text-sm font-mono placeholder:tracking-widest placeholder:text-foreground/70';
    }

    return (
        <Modal
            isOpen={isOpen}
            onClose={onClose}
            title={source ? 'Edit Source' : 'Add Source'}
            description="Configure a new data source for this project."
            className="max-w-md"
            headerClassName="px-5 py-3.5"
            bodyClassName="px-5 py-4"
        >
            <form onSubmit={handleSubmit} className="space-y-3">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                        <label className="block text-xs font-medium text-muted-foreground mb-1">Name</label>
                        <input
                            value={formData.name}
                            onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                            className="w-full bg-muted/50 border border-border rounded-lg px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 transition"
                            placeholder="e.g. Corporate Jira"
                            required
                        />
                    </div>

                    <div>
                        <label className="block text-xs font-medium text-muted-foreground mb-1">Source Type</label>
                        <select
                            value={formData.source_type}
                            onChange={(e) => setFormData({ ...formData, source_type: e.target.value })}
                            disabled={!!source}
                            className="w-full bg-muted/50 border border-border rounded-lg px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 transition disabled:opacity-50"
                            required
                        >
                            <option value="">Select type</option>
                            <optgroup label="Project Management">
                                {SOURCE_TYPES.filter(t => t.group === 'Project Management').map(type => (
                                    <option key={type.value} value={type.value}>{type.label}</option>
                                ))}
                            </optgroup>
                            <optgroup label="Git / Code Analysis">
                                {SOURCE_TYPES.filter(t => t.group === 'Git / Code Analysis').map(type => (
                                    <option key={type.value} value={type.value}>{type.label}</option>
                                ))}
                            </optgroup>
                        </select>
                    </div>
                </div>

                <div>
                    <label className="block text-xs font-medium text-muted-foreground mb-1">Base URL</label>
                    <input
                        value={formData.base_url}
                        onChange={(e) => setFormData({ ...formData, base_url: e.target.value })}
                        className="w-full bg-muted/50 border border-border rounded-lg px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 transition"
                        placeholder="https://your-domain.atlassian.net"
                        required
                    />
                </div>

                {formData.source_type === 'github' && (
                    <div>
                        <label className="block text-xs font-medium text-muted-foreground mb-1 flex items-center justify-between">
                            Target Repositories
                            <span className="text-xs text-muted-foreground/50 font-normal">Comma separated</span>
                        </label>
                        <input
                            value={formData.repos}
                            onChange={(e) => setFormData({ ...formData, repos: e.target.value })}
                            className="w-full bg-muted/50 border border-border rounded-lg px-3 py-1.5 text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 transition font-mono text-xs"
                            placeholder="owner/repo-1, owner/repo-2"
                            required
                        />
                    </div>
                )}

                <div>
                    <label className="block text-xs font-medium text-muted-foreground mb-1">Username / Email (Optional)</label>
                    <input
                        value={formData.username}
                        onChange={(e) => setFormData({ ...formData, username: e.target.value })}
                        className="w-full bg-muted/50 border border-border rounded-lg px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 transition"
                        placeholder="user@example.com"
                    />
                </div>

                <div>
                    <div className="flex items-center justify-between gap-2 mb-1">
                        <label className="block text-xs font-medium text-muted-foreground">API Token / Key</label>
                        {source && maskedToken && (
                            <span
                                data-testid="source-masked-token"
                                className="font-mono text-xs px-2 py-0.5 rounded border border-border bg-muted text-foreground"
                            >
                                {maskedToken}
                            </span>
                        )}
                    </div>
                    <PasswordInput
                        value={formData.api_key}
                        onChange={(e) => setFormData({ ...formData, api_key: e.target.value })}
                        className={apiTokenInputClassName}
                        placeholder={apiTokenPlaceholder}
                        required={!source}
                    />
                    {source && (
                        <p className="text-xs text-muted-foreground mt-1">
                            Leave blank to keep existing token unchanged.
                        </p>
                    )}
                </div>

                {source && (formData.source_type === 'clickup' || formData.source_type.includes('azure')) && (
                    <div className="pt-2 border-t border-border/50">
                        <label className="block text-xs font-medium text-muted-foreground mb-1 flex items-center gap-2">
                            Active Sync Folder (Target Scope)
                            {isLoadingFolders && <Loader2 className="w-3 h-3 animate-spin text-primary" />}
                        </label>
                        <select
                            value={formData.active_folder_id}
                            onChange={handleFolderChange}
                            className="w-full bg-muted/50 border border-border rounded-lg px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 transition disabled:opacity-50"
                            disabled={isLoadingFolders}
                        >
                            <option value="">Sync All Scope (No Filter)</option>
                            {folders.map(f => (
                                <option key={f.id} value={f.id}>{f.name}</option>
                            ))}
                        </select>
                        <p className="text-xs text-muted-foreground mt-1">If selected, metrics will be restricted purely to this folder or team.</p>
                    </div>
                )}

                <div className="pt-2 flex gap-2.5">
                    <button
                        type="button"
                        onClick={onClose}
                        className="flex-1 px-3 py-1.5 text-sm bg-secondary hover:bg-secondary/80 text-secondary-foreground font-medium rounded-lg border border-border transition"
                    >
                        Cancel
                    </button>
                    <button
                        type="submit"
                        disabled={isSubmitting}
                        className="flex-1 px-3 py-1.5 text-sm bg-primary hover:bg-primary/90 text-primary-foreground font-medium rounded-lg transition disabled:opacity-50 flex items-center justify-center gap-2 shadow-lg shadow-primary/20"
                    >
                        {isSubmitting && <Loader2 className="w-4 h-4 animate-spin" />}
                        {source ? 'Save Changes' : 'Add Source'}
                    </button>
                </div>
            </form>
        </Modal>
    );
}
