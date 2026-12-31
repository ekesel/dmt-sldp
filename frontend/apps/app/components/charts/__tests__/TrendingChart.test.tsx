/**
 * @vitest-environment jsdom
 */
import React from "react";
import { render, screen, cleanup, fireEvent, within } from "@testing-library/react";
import { describe, it, expect, afterEach, vi } from "vitest";
import { TrendingChart, TrendPoint, TrendProject } from "../TrendingChart";

vi.mock("recharts", async () => {
  const original = await vi.importActual<typeof import("recharts")>("recharts");
  return {
    ...original,
    ResponsiveContainer: ({ children }: { children: React.ReactNode }) => (
      <div style={{ width: 800, height: 200 }}>
        {React.isValidElement(children)
          ? React.cloneElement(children as React.ReactElement<{ width?: number; height?: number }>, {
              width: 800,
              height: 200,
            })
          : children}
      </div>
    ),
  };
});

/** Triggers mouseover on the Recharts wrapper with explicit layout geometry for JSDOM. */
function hoverChartAt(container: HTMLElement, pageX: number, pageY: number): HTMLElement {
  const wrapper = container.querySelector(".recharts-wrapper") as HTMLElement | null;
  if (!wrapper) {
    throw new Error("Could not find .recharts-wrapper element");
  }
  Object.defineProperty(wrapper, "offsetWidth", { configurable: true, value: 800 });
  Object.defineProperty(wrapper, "offsetHeight", { configurable: true, value: 200 });
  wrapper.getBoundingClientRect = () => ({
    left: 0,
    top: 0,
    right: 800,
    bottom: 200,
    width: 800,
    height: 200,
    x: 0,
    y: 0,
    toJSON: () => ({}),
  });

  const event = new MouseEvent("mouseover", { bubbles: true, cancelable: true });
  Object.defineProperty(event, "pageX", { value: pageX });
  Object.defineProperty(event, "pageY", { value: pageY });
  fireEvent(wrapper, event);

  const tooltip = container.querySelector(".recharts-tooltip-wrapper") as HTMLElement | null;
  if (!tooltip) {
    throw new Error("Could not find .recharts-tooltip-wrapper element");
  }
  return tooltip;
}

describe("TrendingChart", () => {
  afterEach(() => {
    cleanup();
  });

  it("shows the sprint name when hovering over the graph line", () => {
    const projects: TrendProject[] = [{ id: 1, name: "Project Alpha" }];
    const points: TrendPoint[] = [
      {
        label: "Dec 1",
        sprints: { "1": "Alpha Sprint 10" },
        end_dates: { "1": "2026-12-01" },
        story_points: { "1": 8 },
        compliance: { "1": 90 },
      },
      {
        label: "Dec 15",
        sprints: { "1": "Alpha Sprint 11" },
        end_dates: { "1": "2026-12-15" },
        story_points: { "1": 13 },
        compliance: { "1": 96 },
      },
    ];

    const { container } = render(
      <TrendingChart
        projects={projects}
        points={points}
        valueKey="story_points"
        type="line"
        label="Story Points"
      />,
    );

    // Hover along the line segment closer to the second point rather than only on the dot
    const tooltip = hoverChartAt(container, 600, 80);

    expect(tooltip).toHaveStyle({ visibility: "visible" });
    expect(within(tooltip).getByText("Project Alpha")).toBeInTheDocument();
    expect(within(tooltip).getByText(/Alpha Sprint 11/)).toBeInTheDocument();
    expect(within(tooltip).queryByText("2026-12-15")).not.toBeInTheDocument();
    expect(within(tooltip).queryByText(/End date unavailable/)).not.toBeInTheDocument();
    expect(within(tooltip).getByText("13")).toBeInTheDocument();
  });

  it("shows the exact sprint name even when multiple points share the same axis label", () => {
    const projects: TrendProject[] = [
      { id: 1, name: "Project Alpha" },
      { id: 2, name: "Project Beta" },
    ];
    const points: TrendPoint[] = [
      {
        label: "Dec",
        sprints: { "1": "Alpha Dec Sprint" },
        end_dates: { "1": "2026-12-05" },
        story_points: { "1": 10, "2": null },
        compliance: { "1": 88, "2": null },
      },
      {
        label: "Dec",
        sprints: { "2": "Beta Dec Sprint" },
        end_dates: { "2": "2026-12-20" },
        story_points: { "1": null, "2": 14 },
        compliance: { "1": null, "2": 95 },
      },
    ];

    const { container } = render(
      <TrendingChart
        projects={projects}
        points={points}
        valueKey="compliance"
        type="line"
        valueSuffix="%"
        label="Compliance"
      />,
    );

    const tooltip = hoverChartAt(container, 750, 80);

    expect(within(tooltip).getByText("Project Beta")).toBeInTheDocument();
    expect(within(tooltip).getByText(/Beta Dec Sprint/)).toBeInTheDocument();
    expect(within(tooltip).queryByText(/Sprint unavailable/)).not.toBeInTheDocument();
    expect(within(tooltip).getByText("95%")).toBeInTheDocument();
  });

  it("shows only the hovered project's sprint data, including zero values", () => {
    const projects: TrendProject[] = [
      { id: 1, name: "Project Alpha" },
      { id: 2, name: "Project Beta" },
    ];
    const points: TrendPoint[] = [
      {
        label: "Sprint Slot",
        sprints: { "1": "Alpha Sprint 1", "2": "Beta Sprint 4" },
        end_dates: { "1": "2026-12-10", "2": "2026-12-11" },
        story_points: { "1": 0, "2": 7 },
        compliance: { "1": 100, "2": 85 },
      },
    ];

    const { container } = render(
      <TrendingChart
        projects={projects}
        points={points}
        valueKey="story_points"
        type="area"
        label="Story Points"
      />,
    );

    // Hover near the bottom (0 SP line for Project Alpha)
    const alphaTooltip = hoverChartAt(container, 400, 130);
    expect(within(alphaTooltip).getByText("Project Alpha")).toBeInTheDocument();
    expect(within(alphaTooltip).getByText(/Alpha Sprint 1/)).toBeInTheDocument();
    expect(within(alphaTooltip).getByText("0")).toBeInTheDocument();
    expect(within(alphaTooltip).queryByText("Project Beta")).not.toBeInTheDocument();
    expect(within(alphaTooltip).queryByText(/Beta Sprint 4/)).not.toBeInTheDocument();

    // Hover near the top (7 SP line for Project Beta)
    const betaTooltip = hoverChartAt(container, 400, 25);
    expect(within(betaTooltip).getByText("Project Beta")).toBeInTheDocument();
    expect(within(betaTooltip).getByText(/Beta Sprint 4/)).toBeInTheDocument();
    expect(within(betaTooltip).getByText("7")).toBeInTheDocument();
    expect(within(betaTooltip).queryByText("Project Alpha")).not.toBeInTheDocument();
    expect(within(betaTooltip).queryByText(/Alpha Sprint 1/)).not.toBeInTheDocument();
  });

  it("does not crash when sprints or end_dates are omitted on a point", () => {
    const projects: TrendProject[] = [{ id: 1, name: "Project Alpha" }];
    const points: TrendPoint[] = [
      {
        label: "Dec 15",
        story_points: { "1": 13 },
        compliance: { "1": 96 },
      },
    ];

    const { container } = render(
      <TrendingChart
        projects={projects}
        points={points}
        valueKey="story_points"
        type="line"
        label="Story Points"
      />,
    );

    const tooltip = hoverChartAt(container, 400, 80);

    expect(within(tooltip).getByText("Project Alpha")).toBeInTheDocument();
    expect(within(tooltip).getByText(/Sprint unavailable/)).toBeInTheDocument();
  });

  it("renders empty state when there are no trend points", () => {
    render(
      <TrendingChart
        projects={[]}
        points={[]}
        valueKey="story_points"
        type="line"
        label="Story Points"
      />,
    );

    expect(screen.getByText("No recent sprints")).toBeInTheDocument();
  });

  it("renders a zero-based Story Points Y-axis scale with SP ticks even for high values", () => {
    const projects: TrendProject[] = [{ id: 1, name: "Project Alpha" }];
    const points: TrendPoint[] = [
      {
        label: "Sprint 1",
        sprints: { "1": "Alpha Sprint 1" },
        story_points: { "1": 12 },
      },
      {
        label: "Sprint 2",
        sprints: { "1": "Alpha Sprint 2" },
        story_points: { "1": 16.2 },
      },
      {
        label: "Sprint 3",
        sprints: { "1": "Alpha Sprint 3" },
        story_points: { "1": 17.2 },
      },
    ];

    const { container } = render(
      <TrendingChart
        projects={projects}
        points={points}
        valueKey="story_points"
        type="line"
        valueSuffix=" SP"
        label="Story Points"
      />,
    );

    expect(screen.getByText("Y axis: Story Points (SP)")).toBeInTheDocument();
    expect(screen.queryByText(/X axis:/i)).not.toBeInTheDocument();
    expect(container.querySelector(".recharts-yAxis")).not.toBeNull();
    expect(container.querySelector(".recharts-xAxis")).not.toBeNull();
    expect(container.querySelector(".recharts-cartesian-grid")).not.toBeNull();

    const xTickLabels = Array.from(
      container.querySelectorAll(".recharts-xAxis .recharts-cartesian-axis-tick-value"),
    ).map((node) => node.textContent?.trim());
    expect(xTickLabels).toEqual(["Sprint 1", "Sprint 2", "Sprint 3"]);

    const yTickLabels = Array.from(
      container.querySelectorAll(".recharts-yAxis .recharts-cartesian-axis-tick-value"),
    ).map((node) => node.textContent?.trim());

    expect(yTickLabels).toEqual(["0 SP", "5 SP", "10 SP", "15 SP", "20 SP"]);
  });

  it("renders a clean 0-to-5 SP Y-axis scale when all story points are null or zero", () => {
    const projects: TrendProject[] = [{ id: 1, name: "Project Alpha" }];
    const points: TrendPoint[] = [
      {
        label: "Sprint 1",
        sprints: { "1": "Alpha Sprint 1" },
        story_points: { "1": null },
      },
      {
        label: "Sprint 2",
        sprints: { "1": "Alpha Sprint 2" },
        story_points: { "1": 0 },
      },
    ];

    const { container } = render(
      <TrendingChart
        projects={projects}
        points={points}
        valueKey="story_points"
        type="line"
        label="Story Points"
      />,
    );

    const yTickLabels = Array.from(
      container.querySelectorAll(".recharts-yAxis .recharts-cartesian-axis-tick-value"),
    ).map((node) => node.textContent?.trim());

    expect(yTickLabels).toEqual(["0 SP", "1 SP", "2 SP", "3 SP", "4 SP", "5 SP"]);
  });

  it("formats compliance Y-axis ticks with percentage signs", () => {
    const projects: TrendProject[] = [{ id: 1, name: "Project Alpha" }];
    const points: TrendPoint[] = [
      {
        label: "Sprint 1",
        sprints: { "1": "Alpha Sprint 1" },
        compliance: { "1": 88 },
      },
      {
        label: "Sprint 2",
        sprints: { "1": "Alpha Sprint 2" },
        compliance: { "1": 95 },
      },
    ];

    const { container } = render(
      <TrendingChart
        projects={projects}
        points={points}
        valueKey="compliance"
        type="line"
        valueSuffix="%"
        label="Compliance"
      />,
    );

    expect(screen.getByText("Y axis: Compliance (%)")).toBeInTheDocument();
    const yTickLabels = Array.from(
      container.querySelectorAll(".recharts-yAxis .recharts-cartesian-axis-tick-value"),
    ).map((node) => node.textContent?.trim());

    expect(yTickLabels.length).toBeGreaterThan(0);
    expect(yTickLabels.every((tick) => tick?.endsWith("%"))).toBe(true);
  });

  it("uses orange instead of purple for the second project series", () => {
    const projects: TrendProject[] = [
      { id: 1, name: "Project Alpha" },
      { id: 2, name: "Project Beta" },
    ];
    const points: TrendPoint[] = [
      {
        label: "Sprint 1",
        sprints: { "1": "Alpha 1", "2": "Beta 1" },
        story_points: { "1": 4, "2": 8 },
      },
    ];

    const { container } = render(
      <TrendingChart
        projects={projects}
        points={points}
        valueKey="story_points"
        type="line"
        label="Story Points"
      />,
    );

    const legend = screen.getByLabelText("Project legend");
    const swatches = legend.querySelectorAll("span.rounded-full");
    expect(swatches[0]).toHaveStyle({ backgroundColor: "rgb(14, 165, 233)" });
    expect(swatches[1]).toHaveStyle({ backgroundColor: "rgb(249, 115, 22)" });
    expect(container.querySelector('circle[fill="#f97316"]')).not.toBeNull();
    expect(container.querySelector('circle[fill="#a855f7"]')).toBeNull();
  });

  it("uses brown instead of purple for the fourth project series", () => {
    const projects: TrendProject[] = [
      { id: 1, name: "Project Alpha" },
      { id: 2, name: "Project Beta" },
      { id: 3, name: "Project Gamma" },
      { id: 4, name: "Project Delta" },
    ];
    const points: TrendPoint[] = [
      {
        label: "Sprint 1",
        sprints: { "1": "A1", "2": "B1", "3": "G1", "4": "D1" },
        story_points: { "1": 4, "2": 8, "3": 6, "4": 10 },
      },
    ];

    const { container } = render(
      <TrendingChart
        projects={projects}
        points={points}
        valueKey="story_points"
        type="line"
        label="Story Points"
      />,
    );

    const legend = screen.getByLabelText("Project legend");
    const swatches = legend.querySelectorAll("span.rounded-full");
    expect(swatches[0]).toHaveStyle({ backgroundColor: "rgb(14, 165, 233)" });
    expect(swatches[1]).toHaveStyle({ backgroundColor: "rgb(249, 115, 22)" });
    expect(swatches[2]).toHaveStyle({ backgroundColor: "rgb(34, 197, 94)" });
    expect(swatches[3]).toHaveStyle({ backgroundColor: "rgb(139, 90, 43)" });
    expect(container.querySelector('circle[fill="#8b5a2b"]')).not.toBeNull();
    expect(container.querySelector('circle[fill="#a855f7"]')).toBeNull();
  });

  it("shows only the directly hovered line's project data when hovering a multi-project line chart", () => {
    const projects: TrendProject[] = [
      { id: 1, name: "Licensing" },
      { id: 2, name: "Shared Assessment" },
    ];
    const points: TrendPoint[] = [
      {
        label: "2nd last sprint",
        sprints: { "1": "Sprint 4", "2": "SM Sprint 25" },
        end_dates: { "1": "2026-10-22", "2": "2026-12-01" },
        story_points: { "1": 0, "2": 4.3 },
      },
      {
        label: "Latest sprint",
        sprints: { "1": "Sprint 5", "2": "SM Sprint 26" },
        end_dates: { "1": "2026-11-05", "2": "2026-12-15" },
        story_points: { "1": 0, "2": 8 },
      },
    ];

    const { container } = render(
      <TrendingChart
        projects={projects}
        points={points}
        valueKey="story_points"
        type="line"
        valueSuffix=" SP"
        label="Story Points"
      />,
    );

    const tooltip = hoverChartAt(container, 200, 75);
    const orangeDot = container.querySelector('circle[fill="#f97316"]');
    expect(orangeDot).not.toBeNull();
    expect(container.querySelector("circle title")).toBeNull();
    expect(container.querySelector(".recharts-tooltip-cursor")).toBeNull();
    fireEvent.mouseEnter(orangeDot!);

    expect(within(tooltip).getByText("Shared Assessment")).toBeInTheDocument();
    expect(within(tooltip).getByText(/SM Sprint 25/)).toBeInTheDocument();
    expect(within(tooltip).getByText("4.3 SP")).toBeInTheDocument();
    expect(within(tooltip).queryByText("Licensing")).not.toBeInTheDocument();
    expect(within(tooltip).queryByText(/Sprint 4/)).not.toBeInTheDocument();
  });
});
