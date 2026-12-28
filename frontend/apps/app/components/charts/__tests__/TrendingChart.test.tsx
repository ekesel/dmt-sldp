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
    expect(within(tooltip).getByText("2026-12-15")).toBeInTheDocument();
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

  it("shows sprint names for all active projects at the hovered point, including zero values", () => {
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

    const tooltip = hoverChartAt(container, 400, 80);

    expect(within(tooltip).getByText(/Alpha Sprint 1/)).toBeInTheDocument();
    expect(within(tooltip).getByText(/Beta Sprint 4/)).toBeInTheDocument();
    expect(within(tooltip).getByText("0")).toBeInTheDocument();
    expect(within(tooltip).getByText("7")).toBeInTheDocument();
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
});
