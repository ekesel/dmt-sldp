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

interface TooltipCoordinate {
  x?: number;
  y?: number;
}

interface ChartViewBox {
  x?: number;
  y?: number;
  width?: number;
  height?: number;
}

interface SprintDotProps {
  key?: React.Key;
  cx?: number;
  cy?: number;
  payload?: ChartRow;
}

interface CustomTooltipProps {
  active?: boolean;
  payload?: TooltipPayloadEntry[];
  label?: string;
  coordinate?: TooltipCoordinate;
  viewBox?: ChartViewBox;
  projects: TrendProject[];
  points: TrendPoint[];
  valueKey: "story_points" | "compliance";
  metricLabel?: string;
  valuePrefix: string;
  valueSuffix: string;
  hoveredProjectKey: string | null;
  dotYByPointRef: React.MutableRefObject<WeakMap<TrendPoint, Record<string, number>>>;
  yAxisDomain: [number, number] | ["auto", "auto"];
}

interface YAxisScale {
  domain: [number, number];
  ticks: number[];
}

const PROJECT_COLORS = [
  "#0ea5e9",
  "#f97316",
  "#22c55e",
  "#a855f7",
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
  const [hoveredProjectKey, setHoveredProjectKey] = React.useState<string | null>(null);
  const dotYByPointRef = React.useRef<WeakMap<TrendPoint, Record<string, number>>>(new WeakMap());

  const chartData = React.useMemo(
    () => buildChartData(points, projects, valueKey),
    [points, projects, valueKey],
  );

  if (!points.length) {
    return (
      <div className="h-56 sm:h-64 w-full flex items-center justify-center text-sm text-muted-foreground">
        No recent sprints
      </div>
    );
  }

  let yAxisLabel = "Compliance (%)";
  let yAxisTickSuffix = valueSuffix;
  let yAxisDomain: [number, number] | ["auto", "auto"] = ["auto", "auto"];
  let yAxisTicks: number[] | undefined;

  if (valueKey === "story_points") {
    yAxisLabel = "Story Points (SP)";
    if (!yAxisTickSuffix) {
      yAxisTickSuffix = " SP";
    }
    const scale = getStoryPointsYAxisScale(chartData, projects);
    yAxisDomain = scale.domain;
    yAxisTicks = scale.ticks;
  } else if (!yAxisTickSuffix) {
    yAxisTickSuffix = "%";
  }

  const handleProjectHoverStart = (projectKey: string) => {
    setHoveredProjectKey(projectKey);
  };

  const handleProjectHoverEnd = (projectKey: string) => {
    setHoveredProjectKey((current) => {
      if (current === projectKey) {
        return null;
      }
      return current;
    });
  };

  const recordDotY = (point: TrendPoint | undefined, projectKey: string, cy: number | undefined) => {
    if (!point || typeof cy !== "number" || !Number.isFinite(cy)) {
      return;
    }
    let mapForPoint = dotYByPointRef.current.get(point);
    if (!mapForPoint) {
      mapForPoint = {};
      dotYByPointRef.current.set(point, mapForPoint);
    }
    mapForPoint[projectKey] = cy;
  };

  const tooltipElement = (
    <TrendingChartTooltip
      projects={projects}
      points={points}
      valueKey={valueKey}
      metricLabel={label}
      valuePrefix={valuePrefix}
      valueSuffix={valueSuffix}
      hoveredProjectKey={hoveredProjectKey}
      dotYByPointRef={dotYByPointRef}
      yAxisDomain={yAxisDomain}
    />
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
          onMouseEnter={() => handleProjectHoverStart(dataKey)}
          onMouseLeave={() => handleProjectHoverEnd(dataKey)}
          dot={({ key: dotKey, cx, cy, payload }: SprintDotProps) => {
            recordDotY(payload?._point, dataKey, cy);
            return (
              <SprintNameDot
                key={dotKey}
                cx={cx}
                cy={cy}
                payload={payload}
                color={color}
                project={project}
                projectKey={dataKey}
                radius={4}
                onHoverStart={handleProjectHoverStart}
                onHoverEnd={handleProjectHoverEnd}
              />
            );
          }}
          activeDot={({ key: dotKey, cx, cy, payload }: SprintDotProps) => {
            recordDotY(payload?._point, dataKey, cy);
            return (
              <SprintNameDot
                key={dotKey}
                cx={cx}
                cy={cy}
                payload={payload}
                color={color}
                project={project}
                projectKey={dataKey}
                radius={6}
                active
                onHoverStart={handleProjectHoverStart}
                onHoverEnd={handleProjectHoverEnd}
              />
            );
          }}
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
        onMouseEnter={() => handleProjectHoverStart(dataKey)}
        onMouseLeave={() => handleProjectHoverEnd(dataKey)}
        dot={({ key: dotKey, cx, cy, payload }: SprintDotProps) => {
          recordDotY(payload?._point, dataKey, cy);
          return (
            <SprintNameDot
              key={dotKey}
              cx={cx}
              cy={cy}
              payload={payload}
              color={color}
              project={project}
              projectKey={dataKey}
              radius={4}
              onHoverStart={handleProjectHoverStart}
              onHoverEnd={handleProjectHoverEnd}
            />
          );
        }}
        activeDot={({ key: dotKey, cx, cy, payload }: SprintDotProps) => {
          recordDotY(payload?._point, dataKey, cy);
          return (
            <SprintNameDot
              key={dotKey}
              cx={cx}
              cy={cy}
              payload={payload}
              color={color}
              project={project}
              projectKey={dataKey}
              radius={6}
              active
              onHoverStart={handleProjectHoverStart}
              onHoverEnd={handleProjectHoverEnd}
            />
          );
        }}
      />
    );
  });

  // Pass chart children as a flat array without a React.Fragment wrapper so Recharts'
  // internal react-is@18 check never drops the Y-axis, gridlines, or tooltip under Next 16.
  const chartChildren = [
    <CartesianGrid
      key="grid"
      strokeDasharray="3 3"
      vertical={false}
      stroke="var(--color-border)"
    />,
    <XAxis
      key="x-axis"
      dataKey="label"
      height={58}
      tickMargin={6}
      angle={-25}
      textAnchor="end"
      stroke="var(--color-muted-foreground)"
      axisLine={{ stroke: "var(--color-muted-foreground)" }}
      tickLine={{ stroke: "var(--color-muted-foreground)" }}
      tick={{ fill: "var(--color-muted-foreground)", fontSize: 10 }}
      interval={0}
      tickFormatter={(value: string) => formatXAxisLabel(value)}
    />,
    <YAxis
      key="y-axis"
      width={60}
      domain={yAxisDomain}
      ticks={yAxisTicks}
      allowDecimals={valueKey !== "story_points"}
      stroke="var(--color-muted-foreground)"
      axisLine={{ stroke: "var(--color-muted-foreground)" }}
      tickLine={{ stroke: "var(--color-muted-foreground)" }}
      tickMargin={6}
      tick={{ fill: "var(--color-foreground)", fontSize: 11, fontWeight: 500 }}
      tickFormatter={(value: number) => `${valuePrefix}${value}${yAxisTickSuffix}`}
    />,
    <Tooltip
      key="tooltip"
      cursor={false}
      allowEscapeViewBox={{ x: false, y: true }}
      wrapperStyle={{ zIndex: 50 }}
      content={tooltipElement}
    />,
    ...seriesElements,
  ];

  return (
    <div className="w-full min-w-0">
      <p className="mb-1 text-xs font-semibold text-muted-foreground" aria-label={`Y axis: ${yAxisLabel}`}>
        Y axis: {yAxisLabel}
      </p>
      <div className="h-56 sm:h-64 w-full min-w-0">
        <ResponsiveContainer width="100%" height="100%">
          {type === "line" ? (
            <LineChart data={chartData} margin={{ top: 12, right: 16, bottom: 8, left: 16 }}>
              {chartChildren}
            </LineChart>
          ) : (
            <AreaChart data={chartData} margin={{ top: 12, right: 16, bottom: 8, left: 16 }}>
              {chartChildren}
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

/** Renders a chart marker with accessible labeling and hover callbacks without a native SVG title popup. */
function SprintNameDot({
  cx,
  cy,
  payload,
  color,
  project,
  projectKey,
  radius,
  active = false,
  onHoverStart,
  onHoverEnd,
}: SprintDotProps & {
  color: string;
  project: TrendProject;
  projectKey: string;
  radius: number;
  active?: boolean;
  onHoverStart: (key: string) => void;
  onHoverEnd: (key: string) => void;
}) {
  if (cx == null || cy == null) {
    return null;
  }

  const sprintName = getPointSprintName(payload?._point, projectKey, project) || payload?._point.label || "Sprint unavailable";

  return (
    <circle
      cx={cx}
      cy={cy}
      r={radius}
      fill={color}
      stroke={active ? "var(--color-background)" : "none"}
      strokeWidth={active ? 2 : 0}
      aria-label={`${project.name}: ${sprintName}`}
      onMouseEnter={() => onHoverStart(projectKey)}
      onMouseLeave={() => onHoverEnd(projectKey)}
    />
  );
}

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

/** Bounds unusually long X-axis labels so rotated ticks stay clear of the Y-axis scale. */
function formatXAxisLabel(value: unknown): string {
  const text = String(value ?? "");
  if (text.length > 18) {
    return `${text.slice(0, 17)}…`;
  }
  return text;
}

/**
 * Computes a clean, zero-based integer Y-axis scale and tick list for story points
 * so velocity magnitude and zero baselines remain clearly readable across any range.
 */
function getStoryPointsYAxisScale(
  chartData: ChartRow[],
  projects: TrendProject[],
): YAxisScale {
  let maxVal = 0;
  for (const row of chartData) {
    for (const project of projects) {
      const val = row[String(project.id)];
      if (typeof val === "number" && Number.isFinite(val) && val > maxVal) {
        maxVal = val;
      }
    }
  }

  if (maxVal <= 0) {
    return { domain: [0, 5], ticks: [0, 1, 2, 3, 4, 5] };
  }

  const maxIntervals = 5;
  const bases = [1, 2, 2.5, 5];
  let magnitude = 1;
  let step = 1;

  // Pick the smallest human-friendly integer step (1, 2, 5, 10, 20, 25, 50, ...)
  // that covers maxVal in at most 5 intervals.
  let found = false;
  while (!found) {
    for (const base of bases) {
      const candidate = base * magnitude;
      if (!Number.isInteger(candidate) || candidate < 1) {
        continue;
      }
      if (Math.ceil(maxVal / candidate) <= maxIntervals) {
        step = candidate;
        found = true;
        break;
      }
    }
    magnitude *= 10;
  }

  const top = Math.max(4, Math.ceil(maxVal / step) * step);
  const ticks: number[] = [];
  for (let tick = 0; tick <= top; tick += step) {
    ticks.push(tick);
  }

  return { domain: [0, top], ticks };
}

/** Custom tooltip displaying only the hovered project's sprint name, end date, and metric value. */
function TrendingChartTooltip({
  active,
  payload,
  label: xLabel,
  coordinate,
  viewBox,
  projects,
  points,
  valueKey,
  metricLabel,
  valuePrefix,
  valueSuffix,
  hoveredProjectKey,
  dotYByPointRef,
  yAxisDomain,
}: CustomTooltipProps) {
  if (!active || !payload?.length) {
    return null;
  }

  const available = payload.filter((item) => item.value != null);
  if (!available.length) {
    return null;
  }

  const fallbackPoint = resolveTrendPoint(available[0]?.payload, xLabel, points);
  const selectedItem = selectHoveredEntry(
    available,
    hoveredProjectKey,
    coordinate?.y,
    viewBox,
    points,
    projects,
    valueKey,
    yAxisDomain,
    dotYByPointRef.current,
    xLabel,
    fallbackPoint,
  );
  if (!selectedItem) {
    return null;
  }

  const key = String(selectedItem.dataKey ?? "");
  const project = projects.find((candidate) => String(candidate.id) === key);
  const point = resolveTrendPoint(selectedItem.payload, xLabel, points) || fallbackPoint;
  const sprintName = getPointSprintName(point, key, project) || point?.label || xLabel;
  const endDate = getPointEndDate(point, key, project);

  return (
    <div className="bg-popover border border-border p-3 rounded-lg shadow-xl text-xs">
      {xLabel ? <p className="text-muted-foreground font-bold mb-1">{xLabel}</p> : null}
      <div style={{ color: selectedItem.color }}>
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
            {selectedItem.value}
            {valueSuffix}
          </span>
        </p>
      </div>
    </div>
  );
}

/**
 * Selects the single project entry matching the directly hovered line/dot or,
 * when hovering nearby in the plot area, the series vertically closest to the cursor.
 */
function selectHoveredEntry(
  available: TooltipPayloadEntry[],
  hoveredProjectKey: string | null,
  cursorY: number | undefined,
  viewBox: ChartViewBox | undefined,
  points: TrendPoint[],
  projects: TrendProject[],
  valueKey: "story_points" | "compliance",
  yAxisDomain: [number, number] | ["auto", "auto"],
  dotYByPoint: WeakMap<TrendPoint, Record<string, number>>,
  xLabel: string | undefined,
  fallbackPoint: TrendPoint | undefined,
): TooltipPayloadEntry | undefined {
  if (available.length <= 1) {
    return available[0];
  }

  if (hoveredProjectKey) {
    const directMatch = available.find((item) => String(item.dataKey ?? "") === hoveredProjectKey);
    if (directMatch) {
      return directMatch;
    }
  }

  if (typeof cursorY !== "number" || !Number.isFinite(cursorY)) {
    return available[0];
  }

  const [domainMin, domainMax] = resolveNumericRange(yAxisDomain, points, projects, valueKey);
  const plotTop = viewBox?.y ?? 0;
  const plotHeight = viewBox?.height ?? 0;

  let closestEntry = available[0];
  let smallestDistance = Number.POSITIVE_INFINITY;

  for (const entry of available) {
    const entryKey = String(entry.dataKey ?? "");
    const point = resolveTrendPoint(entry.payload, xLabel, points) || fallbackPoint;
    let entryY = point ? dotYByPoint.get(point)?.[entryKey] : undefined;

    if (typeof entryY !== "number" || !Number.isFinite(entryY)) {
      const numericValue = typeof entry.value === "number" ? entry.value : Number(entry.value);
      if (plotHeight > 0 && Number.isFinite(numericValue) && domainMax > domainMin) {
        const ratio = (numericValue - domainMin) / (domainMax - domainMin);
        entryY = plotTop + plotHeight * (1 - ratio);
      }
    }

    if (typeof entryY === "number" && Number.isFinite(entryY)) {
      const distance = Math.abs(cursorY - entryY);
      if (distance < smallestDistance) {
        smallestDistance = distance;
        closestEntry = entry;
      }
    }
  }

  return closestEntry;
}

/** Resolves numeric min/max bounds for fallback vertical cursor proximity matching. */
function resolveNumericRange(
  yAxisDomain: [number, number] | ["auto", "auto"],
  points: TrendPoint[],
  projects: TrendProject[],
  valueKey: "story_points" | "compliance",
): [number, number] {
  if (typeof yAxisDomain[0] === "number" && typeof yAxisDomain[1] === "number") {
    return [yAxisDomain[0], yAxisDomain[1]];
  }

  let minVal = Number.POSITIVE_INFINITY;
  let maxVal = Number.NEGATIVE_INFINITY;
  for (const point of points) {
    const metricMap = point?.[valueKey];
    if (!metricMap) {
      continue;
    }
    for (const project of projects) {
      const val = metricMap[String(project.id)];
      if (typeof val === "number" && Number.isFinite(val)) {
        if (val < minVal) {
          minVal = val;
        }
        if (val > maxVal) {
          maxVal = val;
        }
      }
    }
  }

  if (!Number.isFinite(minVal) || !Number.isFinite(maxVal)) {
    return [0, 1];
  }
  return [minVal, maxVal];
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

  const direct =
    extractSprintText(point.sprint_name) ||
    extractSprintText(point.sprint);
  if (direct) {
    return direct;
  }

  return null;
}

/** Normalizes a string or object sprint value to a trimmed non-empty string. */
function extractSprintText(value: unknown): string | null {
  if (typeof value === "string") {
    const trimmed = value.trim();
    return trimmed ? trimmed : null;
  }
  if (value && typeof value === "object") {
    const sprintObject = value as { name?: unknown; sprint_name?: unknown };
    const candidate = sprintObject.name ?? sprintObject.sprint_name;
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
