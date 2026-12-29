"use client";
import React from 'react';
import {
    AreaChart, Area, XAxis, YAxis, CartesianGrid,
    Tooltip, ResponsiveContainer
} from 'recharts';

interface VelocityData {
    sprint_name: string;
    velocity: number;
    total_story_points_completed: number;
}

interface VelocityChartProps {
    data: VelocityData[];
}

export const VelocityChart: React.FC<VelocityChartProps> = ({ data }) => {
    const [isMounted, setIsMounted] = React.useState(false);

    React.useEffect(() => {
        setIsMounted(true);
    }, []);

    if (!isMounted) {
        return <div className="w-full h-full min-h-[260px]" />;
    }

    if (!data || data.length === 0) {
        return <div className="w-full h-full min-h-[240px] flex items-center justify-center text-muted-foreground text-sm">No velocity data available</div>;
    }

    // Dynamic minimum width so each sprint has ample space (at least 90px per sprint),
    // and ensuring on narrow viewports (e.g. mobile 320px) there is at least 520px
    // of horizontal space so that sprint names, data points, and area curve stay legible.
    const minWidth = Math.max(data.length * 90, 520);

    // Dynamically calculate label interval to prevent overlapping labels when there are many data points
    const labelInterval = data.length <= 8 ? 0 : data.length <= 15 ? 1 : data.length <= 25 ? 2 : Math.ceil(data.length / 8);

    return (
        <div
            className="h-full min-h-[240px]"
            style={{ width: '100%', minWidth: `${minWidth}px` }}
        >
            <ResponsiveContainer width="100%" height="100%" minHeight={240}>
                <AreaChart data={data} margin={{ top: 10, right: 20, left: 25, bottom: 20 }}>
                    <defs>
                        <linearGradient id="colorVel" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="var(--color-primary)" stopOpacity={0.3} />
                            <stop offset="95%" stopColor="var(--color-primary)" stopOpacity={0} />
                        </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" vertical={false} />
                    <XAxis
                        dataKey="sprint_name"
                        stroke="var(--color-muted-foreground)"
                        fontSize={11}
                        tickLine={false}
                        axisLine={false}
                        interval={labelInterval}
                        height={110}
                        tick={(props: any) => {
                            const { x, y, payload, index } = props;
                            const value = payload.value || '';
                            let line1 = value;
                            let line2 = '';
                            
                            if (value.length > 18) {
                                // Prioritize splitting right before an opening bracket so dates/descriptions stay grouped
                                const bracketIndex = value.indexOf(' (');
                                if (bracketIndex >= 4 && bracketIndex <= 28) {
                                    line1 = value.substring(0, bracketIndex);
                                    line2 = value.substring(bracketIndex + 1);
                                } else {
                                    const mid = Math.floor(value.length / 2);
                                    let splitIndex = value.lastIndexOf(' ', mid + 6);
                                    if (splitIndex === -1 || splitIndex < 8) {
                                        splitIndex = value.indexOf(' ', mid - 4);
                                    }
                                    if (splitIndex !== -1) {
                                        line1 = value.substring(0, splitIndex);
                                        line2 = value.substring(splitIndex + 1);
                                    } else {
                                        line1 = value.substring(0, mid);
                                        line2 = value.substring(mid);
                                    }
                                }
                            }

                            // Calculate horizontal reach of rotated text (cos 25° ≈ 0.906)
                            // to ensure labels near the left boundary are never cut off.
                            const maxLen = Math.max(line1.length, line2.length);
                            const textReach = maxLen * 6.5 * 0.906;
                            const minSafeX = textReach + 8;
                            const adjustedX = (index === 0 && x < minSafeX) ? minSafeX : x;

                            return (
                                <g transform={`translate(${adjustedX},${y})`}>
                                    <text
                                        x={0}
                                        y={0}
                                        dy={16}
                                        textAnchor="end"
                                        fill="var(--color-muted-foreground)"
                                        fontSize={11}
                                        transform="rotate(-25)"
                                    >
                                        <tspan x={0} dy="0em">{line1}</tspan>
                                        {line2 && <tspan x={0} dy="1.2em">{line2}</tspan>}
                                    </text>
                                </g>
                            );
                        }}
                    />
                    <YAxis
                        width={55}
                        stroke="var(--color-muted-foreground)"
                        fontSize={11}
                        tickLine={false}
                        axisLine={false}
                        tickFormatter={(value) => `${value} SP`}
                    />
                    <Tooltip
                        contentStyle={{
                            backgroundColor: 'var(--color-popover)',
                            border: '1px solid var(--color-border)',
                            borderRadius: '0.5rem',
                            color: 'var(--color-popover-foreground)'
                        }}
                    />
                    <Area
                        type="monotone"
                        dataKey="velocity"
                        stroke="var(--color-primary)"
                        fillOpacity={1}
                        fill="url(#colorVel)"
                    />
                </AreaChart>
            </ResponsiveContainer>
        </div>
    );
};
