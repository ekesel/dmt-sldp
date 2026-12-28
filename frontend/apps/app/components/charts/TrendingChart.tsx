"use client";
import React from "react";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  AreaChart,
  Area,
} from "recharts";

export interface TrendProject {
  id: number;
  name: string;
}

type SprintNameValue = string | { name?: string | null; sprint_name?: string | null } | null | undefined;

export interface TrendPoint {
  label: string;
  sprints?: Record<string, SprintNameValue> | null;
  sprint_names?: Record<string, SprintNameValue> | null;
  sprint?: Record<string, SprintNameValue> | string | null;
  sprint_name?: string | null;
  end_dates?: Record<string, string | null | undefined> | null;
  story_points?: Record<string, number | null | undefined> | null;
  compliance?: Record<string, number | null | undefined> | null;
}

export interface TrendingChartProps {
  projects: TrendProject[];
  points: TrendPoint[];
  valueKey: "story_points" | "compliance";
  label?: string;
  type?: "line" | "area";
  valuePrefix?: string;
  valueSuffix?: string;
}

interface ChartRow {
  label: string;
  _point: TrendPoint;
  [projectKey: string]: string | number | null | TrendPoint;
}

interface TooltipPayloadEntry {
  dataKey?: string | number;
  value?: number | null;
  color?: string;
  payload?: ChartRow;
}

interface CustomTooltipProps {
  active?: boolean;
  payload?: TooltipPayloadEntry[];
  label?: string;
  projects: TrendProject[];
  points: TrendPoint[];
  valueKey: "story_points" | "compliance";
  metricLabel?: string;
  valuePrefix: string;
  valueSuffix: string;
}

const PROJECT_COLORS = [
  "#0ea5e9",
  "#a855f7",
  "#22c55e",
  "#f97316",
  "#ec4899",
  "#14b8a6",
  "#eab308",
];

/**
 * Draws one chronological series per project from the developer trends response
 * and displays each project's sprint name, end date, and metric value on hover.
 */
export const TrendingChart: React.FC<TrendingChartProps> = ({
  projects,
  points,
  valueKey,
  label,
  type = "line",
  valuePrefix = "",
  valueSuffix = "",
}) => {
  if (!points.length) {
    return (
      <div className="h-44 sm:h-52 w-full flex items-center justify-center text-sm text-muted-foreground">
        No recent sprints
      </div>
    );
  }

  const chartData = buildChartData(points, projects, valueKey);
  const tooltipElement = (
    <TrendingChartTooltip
      projects={projects}
      points={points}
      valueKey={valueKey}
      metricLabel={label}
      valuePrefix={valuePrefix}
      valueSuffix={valueSuffix}
    />
  );

  const sharedAxes = (
    <>
      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--color-border)" />
      <XAxis
        dataKey="label"
        tick={{ fill: "var(--color-muted-foreground)", fontSize: 10 }}
        interval={0}
      />
      <YAxis hide domain={["auto", "auto"]} />
      <Tooltip
        allowEscapeViewBox={{ x: false, y: true }}
        wrapperStyle={{ zIndex: 50 }}
        content={tooltipElement}
      />
    </>
  );

  const seriesElements = projects.map((project, index) => {
    const color = PROJECT_COLORS[index % PROJECT_COLORS.length];
    const dataKey = String(project.id);

    if (type === "area") {
      return (
        <Area
          key={project.id}
          type="monotone"
          dataKey={dataKey}
          name={project.name}
          stroke={color}
          fill={color}
          fillOpacity={0.12}
          strokeWidth={2}
          connectNulls
          dot={{ fill: color, r: 4 }}
          activeDot={{ r: 6, stroke: "var(--color-background)", strokeWidth: 2 }}
        />
      );
    }

    return (
      <Line
        key={project.id}
        type="monotone"
        dataKey={dataKey}
        name={project.name}
        stroke={color}
        strokeWidth={3}
        connectNulls
        dot={{ fill: color, r: 4, strokeWidth: 0 }}
        activeDot={{ r: 6, stroke: "var(--color-background)", strokeWidth: 2 }}
      />
    );
  });

  return (
    <div className="w-full min-w-0">
      <div className="h-44 sm:h-52 w-full min-w-0">
        <ResponsiveContainer width="100%" height="100%">
          {type === "line" ? (
            <LineChart data={chartData}>
              {sharedAxes}
              {seriesElements}
            </LineChart>
          ) : (
            <AreaChart data={chartData}>
              {sharedAxes}
              {seriesElements}
            </AreaChart>
          )}
        </ResponsiveContainer>
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1" aria-label="Project legend">
        {projects.map((project, index) => (
          <span
            key={project.id}
            className="inline-flex items-center gap-1.5 text-xs text-muted-foreground"
          >
            <span
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: PROJECT_COLORS[index % PROJECT_COLORS.length] }}
            />
            {project.name}
          </span>
        ))}
      </div>
    </div>
  );
};

/** Builds Recharts rows while preserving the original TrendPoint for exact tooltip lookup. */
function buildChartData(
  points: TrendPoint[],
  projects: TrendProject[],
  valueKey: "story_points" | "compliance",
): ChartRow[] {
  return points.map((point) => {
    const row: ChartRow = {
      label: point.label,
      _point: point,
    };
    const metricMap = point?.[valueKey];
    projects.forEach((project) => {
      const key = String(project.id);
      row[key] = metricMap?.[key] ?? null;
    });
    return row;
  });
}

/** Custom tooltip displaying project, sprint name, end date, and metric value for hovered point(s). */
function TrendingChartTooltip({
  active,
  payload,
  label: xLabel,
  projects,
  points,
  valueKey,
  metricLabel,
  valuePrefix,
  valueSuffix,
}: CustomTooltipProps) {
  if (!active || !payload?.length) {
    return null;
  }

  const available = payload.filter((item) => item.value != null);
  if (!available.length) {
    return null;
  }

  const fallbackPoint = resolveTrendPoint(available[0]?.payload, xLabel, points);

  return (
    <div className="bg-popover border border-border p-3 rounded-lg shadow-xl text-xs">
      {xLabel ? <p className="text-muted-foreground font-bold mb-1">{xLabel}</p> : null}
      {available.map((item) => {
        const key = String(item.dataKey ?? "");
        const project = projects.find((candidate) => String(candidate.id) === key);
        const point = resolveTrendPoint(item.payload, xLabel, points) || fallbackPoint;
        const sprintName = getPointSprintName(point, key, project, projects.length);
        const endDate = getPointEndDate(point, key, project);

        return (
          <div key={key} className="mb-1.5 last:mb-0" style={{ color: item.color }}>
            {project?.name ? <p className="font-bold">{project.name}</p> : null}
            <p className="text-foreground font-semibold">
              <span className="text-muted-foreground font-normal">Sprint: </span>
              {sprintName || "Sprint unavailable"}
            </p>
            <p className="text-muted-foreground">{endDate || "End date unavailable"}</p>
            <p>
              {metricLabel || valueKey}:{" "}
              <span className="text-foreground font-bold">
                {valuePrefix}
                {item.value}
                {valueSuffix}
              </span>
            </p>
          </div>
        );
      })}
    </div>
  );
}

/** Resolves the exact TrendPoint attached to the hovered row, falling back to label lookup. */
function resolveTrendPoint(
  row: ChartRow | undefined,
  xLabel: string | undefined,
  points: TrendPoint[],
): TrendPoint | undefined {
  if (row?._point) {
    return row._point;
  }
  if (xLabel === undefined) {
    return undefined;
  }
  return points.find((candidate) => candidate.label === xLabel);
}

/** Safely extracts a sprint name string from various TrendPoint sprint shapes. */
function getPointSprintName(
  point: TrendPoint | undefined,
  projectKey: string,
  project: TrendProject | undefined,
  projectCount: number,
): string | null {
  if (!point) {
    return null;
  }

  const candidateMaps = [point.sprints, point.sprint_names];
  for (const map of candidateMaps) {
    if (!map) {
      continue;
    }
    const byId = extractSprintText(map[projectKey]);
    if (byId) {
      return byId;
    }
    if (project?.name) {
      const byName = extractSprintText(map[project.name]);
      if (byName) {
        return byName;
      }
    }
  }

  if (point.sprint && typeof point.sprint === "object") {
    const byId = extractSprintText(point.sprint[projectKey]);
    if (byId) {
      return byId;
    }
  }

  if (projectCount <= 1) {
    const direct =
      extractSprintText(point.sprint_name) ||
      (typeof point.sprint === "string" ? extractSprintText(point.sprint) : null);
    if (direct) {
      return direct;
    }
  }

  return null;
}

/** Normalizes a string or object sprint value to a trimmed non-empty string. */
function extractSprintText(value: SprintNameValue): string | null {
  if (typeof value === "string") {
    const trimmed = value.trim();
    return trimmed ? trimmed : null;
  }
  if (value && typeof value === "object") {
    const candidate = value.name ?? value.sprint_name;
    if (typeof candidate === "string") {
      const trimmed = candidate.trim();
      return trimmed ? trimmed : null;
    }
  }
  return null;
}

/** Safely retrieves the sprint end date string for a project on the given point. */
function getPointEndDate(
  point: TrendPoint | undefined,
  projectKey: string,
  project: TrendProject | undefined,
): string | null {
  if (!point?.end_dates) {
    return null;
  }
  const byId = point.end_dates[projectKey];
  if (typeof byId === "string" && byId.trim()) {
    return byId.trim();
  }
  if (project?.name) {
    const byName = point.end_dates[project.name];
    if (typeof byName === "string" && byName.trim()) {
      return byName.trim();
    }
  }
  return null;
}
