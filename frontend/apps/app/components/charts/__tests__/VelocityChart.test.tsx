/**
 * @vitest-environment jsdom
 */
import { render, screen, cleanup } from "@testing-library/react";
import { describe, it, expect, afterEach, vi } from "vitest";
import React from "react";
import { VelocityChart } from "../VelocityChart";

// Mock ResponsiveContainer so recharts renders in JSDOM
vi.mock("recharts", async () => {
  const original = await vi.importActual<any>("recharts");
  return {
    ...original,
    ResponsiveContainer: ({ children }: any) => (
      <div style={{ width: 800, height: 400 }}>
        {React.isValidElement(children)
          ? React.cloneElement(children, { width: 800, height: 400 } as any)
          : children}
      </div>
    ),
  };
});

describe("VelocityChart", () => {
  afterEach(() => {
    cleanup();
  });

  const sampleData = [
    { sprint_name: "Sep Batch 2", velocity: 4, total_story_points_completed: 4 },
    { sprint_name: "Oct Batch 1", velocity: 8, total_story_points_completed: 8 },
    { sprint_name: "Oct Batch 2", velocity: 2, total_story_points_completed: 2 },
  ];

  it("renders without crashing with velocity data", () => {
    render(<VelocityChart data={sampleData} />);
    expect(screen.getByText("Sep Batch 2")).toBeInTheDocument();
    expect(screen.getByText("Oct Batch 1")).toBeInTheDocument();
    expect(screen.getByText("Oct Batch 2")).toBeInTheDocument();
  });

  it("shows empty state when data is empty", () => {
    render(<VelocityChart data={[]} />);
    expect(screen.getByText("No velocity data available")).toBeInTheDocument();
  });

  it("properly splits long sprint names", () => {
    const longData = [
      { sprint_name: "Sprint 2026-10-01 Long Title", velocity: 10, total_story_points_completed: 10 },
    ];
    render(<VelocityChart data={longData} />);
    expect(screen.getByText("Sprint 2026-10-01")).toBeInTheDocument();
    expect(screen.getByText("Long Title")).toBeInTheDocument();
  });
});
