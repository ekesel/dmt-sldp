"use client";
import React, { useEffect, useState } from 'react';
import { Card } from "@dmt/ui";
import { TrendingUp, Search, Users, ArrowRight } from "lucide-react";
import { developers, Developer, workloadWarnings, WorkloadWarning } from "@dmt/api";
import { WorkloadWarningsBanner } from "../../../components/WorkloadWarningsBanner";
import Link from 'next/link';

export default function MetricsPage() {
    const [developerList, setDeveloperList] = useState<Developer[]>([]);
    const [warnings, setWarnings] = useState<WorkloadWarning[]>([]);
    const [loading, setLoading] = useState(true);
    const [searchTerm, setSearchTerm] = useState('');

    useEffect(() => {
        const fetchDevelopers = async () => {
            try {
                const [data, warningsRes] = await Promise.all([
                    developers.list(),
                    workloadWarnings.get(null).catch(() => ({ warnings: [] })),
                ]);
                setWarnings(warningsRes?.warnings || []);
                // Deduplicate client-side by email (lowercase) to prevent React duplicate key errors
                const seen = new Set<string>();
                const deduped = data.filter((dev: Developer) => {
                    const key = (dev.developer_email || '').trim().toLowerCase();
                    if (seen.has(key)) return false;
                    seen.add(key);
                    return true;
                });
                // Pick the best name (prefer names with spaces over single-word ones)
                const withBestName = deduped.map((dev: Developer) => {
                    const all = data.filter(
                        (d: Developer) => d.developer_email?.trim().toLowerCase() === dev.developer_email?.trim().toLowerCase()
                    );
                    const bestName = all.reduce((best: string, d: Developer) => {
                        const n = d.developer_name || '';
                        return (n.length > best.length && n.includes(' ')) ? n : best;
                    }, dev.developer_name || dev.developer_email);
                    return { ...dev, developer_name: bestName };
                });
                setDeveloperList(withBestName);
            } catch (error) {
                console.error("Failed to fetch developers", error);
            } finally {
                setLoading(false);
            }
        };

        fetchDevelopers();
    }, []);

    const filteredDevelopers = developerList.filter(dev =>
        (dev.developer_name || '').toLowerCase().includes(searchTerm.toLowerCase()) ||
        (dev.developer_email || '').toLowerCase().includes(searchTerm.toLowerCase())
    );

    return (
        <div className="min-h-full bg-background p-2.5 sm:p-6 lg:p-8 pb-16 sm:pb-20 selection:bg-primary/30 overflow-x-hidden w-full">
            <div className="max-w-7xl mx-auto space-y-5 sm:space-y-8 lg:space-y-10 w-full">
                {warnings && warnings.length > 0 && (
                    <WorkloadWarningsBanner warnings={warnings} className="mb-4" />
                )}
                <header className="flex flex-col sm:flex-row justify-between items-start sm:items-end border-b border-border pb-5 sm:pb-8 gap-3.5 sm:gap-6">
                    <div>
                        <div className="flex items-center gap-1.5 sm:gap-2 text-primary text-xs sm:text-sm font-bold tracking-wider uppercase mb-1 sm:mb-2">
                            <TrendingUp size={15} />
                            Individual Performance
                        </div>
                        <h1 className="text-xl sm:text-3xl lg:text-4xl font-extrabold text-foreground tracking-tight flex items-center gap-2.5 sm:gap-3">
                            Developer Metrics
                        </h1>
                        <p className="text-muted-foreground mt-1 text-xs sm:text-base font-medium">Track individual contributions and compliance across all projects.</p>
                    </div>
                    <div className="flex items-center gap-2 sm:gap-3 px-3.5 sm:px-5 py-2 sm:py-3 rounded-2xl bg-muted/50 border border-border shrink-0 self-start sm:self-auto">
                        <Users size={16} className="text-primary sm:w-5 sm:h-5" />
                        <span className="text-lg sm:text-2xl font-black text-foreground">{filteredDevelopers.length}</span>
                        <span className="text-[10px] sm:text-xs font-bold text-muted-foreground uppercase tracking-wider">Members</span>
                    </div>
                </header>

                <div className="flex items-center gap-2.5 sm:gap-4 bg-muted/60 p-2.5 sm:p-4 rounded-xl sm:rounded-2xl border border-border shadow-inner">
                    <Search className="text-muted-foreground flex-shrink-0" size={16} />
                    <input
                        type="text"
                        placeholder="Search by name or email..."
                        className="bg-transparent border-none focus:outline-none text-foreground w-full placeholder-muted-foreground font-medium text-xs sm:text-base"
                        value={searchTerm}
                        onChange={(e) => setSearchTerm(e.target.value)}
                    />
                </div>

                {loading ? (
                    <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3.5 sm:gap-6">
                        {[1, 2, 3, 4, 5, 6].map(i => (
                            <div key={i} className="h-44 sm:h-48 bg-card border border-border rounded-xl sm:rounded-2xl animate-pulse" />
                        ))}
                    </div>
                ) : filteredDevelopers.length === 0 ? (
                    <div className="flex flex-col items-center justify-center py-14 sm:py-24 text-center bg-muted/20 rounded-2xl sm:rounded-3xl border-2 border-dashed border-border mt-5 sm:mt-8 shadow-sm px-4">
                        <div className="bg-primary/10 p-3.5 sm:p-5 rounded-full mb-3.5 sm:mb-5">
                            <Search className="w-7 h-7 sm:w-10 sm:h-10 text-primary opacity-80" />
                        </div>
                        <h3 className="text-lg sm:text-2xl font-extrabold text-foreground mb-1.5 sm:mb-2 tracking-tight">No developers found</h3>
                        <p className="text-muted-foreground font-medium max-w-md mx-auto text-xs sm:text-sm">
                            We couldn't find any developers matching &quot;{searchTerm}&quot;. Please try a different name or email.
                        </p>
                    </div>
                ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3.5 sm:gap-6">
                        {filteredDevelopers.map((dev) => {
                            // Use lowercase email as uniqueness key
                            const uniqueKey = (dev.developer_email || '').trim().toLowerCase() || dev.id;
                            const initial = (dev.developer_name || dev.developer_email || '?').charAt(0).toUpperCase();
                            type DevProject = NonNullable<Developer["projects"]>[0] & { is_active?: boolean };
                            const allProjects = [...(dev.projects || [])].sort((a: DevProject, b: DevProject) => {
                                const aActive = a.active === true || a.is_active === true;
                                const bActive = b.active === true || b.is_active === true;
                                if (aActive && !bActive) return -1;
                                if (!aActive && bActive) return 1;
                                return 0;
                            });
                            const projectCount = allProjects.length;
                            return (
                                <Card key={uniqueKey} className="p-3.5 sm:p-6 bg-card border-2 border-primary hover:ring-2 hover:ring-inset hover:ring-primary shadow-md transition-all duration-300 cursor-pointer group rounded-xl sm:rounded-2xl hover:shadow-xl hover:shadow-primary/5 min-w-0">
                                    <div className="flex items-center gap-3 sm:gap-4 mb-3 sm:mb-6">
                                        <div className="w-10 h-10 sm:w-14 sm:h-14 rounded-xl sm:rounded-2xl bg-primary/10 flex items-center justify-center text-primary font-black text-base sm:text-2xl group-hover:bg-primary group-hover:text-primary-foreground transition-all duration-300 border border-primary/20 group-hover:border-transparent shadow-inner relative overflow-hidden flex-shrink-0">
                                            <div className="absolute inset-0 bg-gradient-to-br from-primary/0 to-primary/30 opacity-0 group-hover:opacity-100 transition-opacity" />
                                            <span className="relative z-10">{initial}</span>
                                        </div>
                                        <div className="min-w-0 flex-1">
                                            <h3 className="font-black text-foreground text-sm sm:text-lg leading-tight truncate group-hover:text-primary transition-colors" title={dev.developer_name}>{dev.developer_name}</h3>
                                            <p className="text-xs sm:text-sm text-muted-foreground truncate font-medium mt-0.5" title={dev.developer_email}>{dev.developer_email}</p>
                                        </div>
                                    </div>
                                    <div className="flex items-center gap-1.5 sm:gap-2 flex-wrap mb-3.5 sm:mb-6">
                                        {allProjects.slice(0, 2).map((p: DevProject) => {
                                            const isActive = p.active === true || p.is_active === true;
                                            return (
                                                <span key={p.id} className={`px-2.5 py-1 rounded-full text-[10px] font-black uppercase tracking-wider border ${isActive ? 'bg-accent text-accent-foreground border-border' : 'bg-muted text-muted-foreground border-border/50'}`}>
                                                    {p.name}
                                                </span>
                                            );
                                        })}
                                        {projectCount > 2 && (
                                            <span 
                                                title={allProjects.slice(2).map((p: DevProject) => p.name).join(', ')}
                                                className="px-2.5 py-1 rounded-full bg-primary/10 text-primary text-[10px] font-black uppercase tracking-wider border border-primary/20 cursor-pointer"
                                            >
                                                +{projectCount - 2} more
                                            </span>
                                        )}
                                    </div>
                                    <div className="flex justify-between items-center pt-3 sm:pt-4 border-t border-border">
                                        <span className="text-[10px] sm:text-xs text-muted-foreground font-bold uppercase tracking-wider">{projectCount} Project{projectCount !== 1 ? 's' : ''}</span>
                                        <Link href={`/metrics/${encodeURIComponent(dev.id)}`} className="flex items-center gap-1.5 text-primary font-black text-xs uppercase tracking-widest hover:gap-3 transition-all duration-200 group-hover:underline underline-offset-2">
                                            Analyze <ArrowRight size={12} />
                                        </Link>
                                    </div>
                                </Card>
                            );
                        })}
                    </div>
                )}
            </div>
        </div>
    );
}
