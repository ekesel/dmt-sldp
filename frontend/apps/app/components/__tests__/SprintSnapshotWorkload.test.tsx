/**
 * @vitest-environment jsdom
 */
import React from "react";
import { render, screen, waitFor, cleanup, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import DeveloperDetailsPage from "../../app/(dashboard)/metrics/[id]/page";
import { developers, Developer } from "@dmt/api";

interface MockParams {
  id: string;
}

const resolvedParamsMap = new WeakMap<Promise<MockParams>, MockParams>();

vi.mock("react", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react")>();
  const actualUse = (actual as { use?: <T>(value: Promise<T>) => T }).use;
  return {
    ...actual,
    use: <T,>(promise: Promise<T>): T => {
      if (actualUse) {
        return actualUse(promise);
      }
      const mapped = resolvedParamsMap.get(promise as unknown as Promise<MockParams>);
      if (mapped) {
        return mapped as unknown as T;
      }
      throw new Error("Mock params not registered");
    },
  };
});

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    back: vi.fn(),
    push: vi.fn(),
  }),
}));

vi.mock("../charts/TrendingChart", () => ({
  TrendingChart: () => <div data-testid="trending-chart" />,
}));

vi.mock("../HelpSidebar", () => ({
  HelpSidebar: () => null,
}));

vi.mock("@dmt/api", () => ({
  developers: {
    list: vi.fn(),
    getMetrics: vi.fn(),
    getComparison: vi.fn(),
    getTrends: vi.fn(),
    getEffort: vi.fn(),
  },
}));

function makeParamsPromise(id: string): Promise<MockParams> {
  const value: MockParams = { id };
  const promise = Promise.resolve(value);
  resolvedParamsMap.set(promise, value);
  return promise;
}

const mockDeveloper: Developer = {
  id: "dev@example.com",
  developer_name: "Dev One",
  developer_email: "dev@example.com",
  projects: [{ id: 1, name: "Shared Assessment", active: true }],
};

describe("DeveloperDetailsPage Sprint Snapshot and Workload scroll cards", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(developers.list).mockResolvedValue([mockDeveloper]);
    vi.mocked(developers.getMetrics).mockResolvedValue([
      {
        is_summary: true,
        sprint_name: "All Projects (Current)",
        prs_merged: 25,
        prs_reviewed: 0,
        commits_count: 32,
        items_completed: 13,
        defects_attributed: 53,
        story_points_completed: 12,
        ai_usage_percent: 30,
        dmt_compliance_rate: 40,
        workload: {
          total: 13,
          in_progress: 2,
          completed: 9,
          todo: 2,
          status: "Balanced",
          ideal_min: 10,
          ideal_max: 16,
          allocation_warning: "No allocation in Oct 2026 but has work in these sprints.",
        },
      },
    ]);
    vi.mocked(developers.getComparison).mockResolvedValue({
      sprint_name: "All Projects (Current)",
      velocity: { you: 12, team_avg: 10 },
      compliance: { you: 40, team_avg: 50 },
    });
    vi.mocked(developers.getTrends).mockResolvedValue({ projects: [], points: [] });
    vi.mocked(developers.getEffort).mockResolvedValue({
      planned_hours: 40,
      actual_hours: 38,
      variance_percent: -5,
      tasks_missing_hours: 0,
      tasks: [],
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("renders Sprint Snapshot and Workload metrics in horizontally scrollable non-truncated two-column regions", async () => {
    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      expect(screen.getByRole("region", { name: "Sprint Snapshot metrics" })).toBeInTheDocument();
    });

    const snapshotRegion = screen.getByRole("region", { name: "Sprint Snapshot metrics" });
    expect(snapshotRegion).toHaveClass("overflow-x-auto", "overflow-y-hidden", "chart-scrollbar");
    expect(snapshotRegion).toHaveAttribute("tabindex", "0");

    const snapshotGrid = snapshotRegion.firstElementChild as HTMLElement;
    expect(snapshotGrid).toHaveClass("grid", "grid-cols-2", "w-full", "min-w-max");

    const snapshotLabels = [
      "PRs Merged",
      "Commits",
      "Defects",
      "PRs Reviewed",
      "Items Completed",
    ];
    for (const label of snapshotLabels) {
      const labelEl = within(snapshotRegion).getByText(label);
      expect(labelEl).not.toHaveClass("truncate");
      expect(labelEl.parentElement).toHaveClass("whitespace-nowrap");
    }
    expect(within(snapshotRegion).getByText("25")).toBeInTheDocument();
    expect(within(snapshotRegion).getByText("32")).toBeInTheDocument();
    expect(within(snapshotRegion).getByText("53")).toBeInTheDocument();
    expect(within(snapshotRegion).getByText("0")).toBeInTheDocument();
    expect(within(snapshotRegion).getByText("13")).toBeInTheDocument();

    const workloadRegion = screen.getByRole("region", { name: "Workload breakdown metrics" });
    expect(workloadRegion).toHaveClass("overflow-x-auto", "overflow-y-hidden", "chart-scrollbar");
    expect(workloadRegion).toHaveAttribute("tabindex", "0");

    const workloadGrid = workloadRegion.firstElementChild as HTMLElement;
    expect(workloadGrid).toHaveClass("grid", "grid-cols-2", "w-full", "min-w-max");

    const workloadLabels = ["Total", "In Progress", "Completed", "To Do"];
    for (const label of workloadLabels) {
      const labelEl = within(workloadRegion).getByText(label);
      expect(labelEl).not.toHaveClass("truncate");
      expect(labelEl.parentElement).toHaveClass("whitespace-nowrap");
    }
    expect(within(workloadRegion).getByText("13")).toBeInTheDocument();
    expect(within(workloadRegion).getAllByText("2")).toHaveLength(2);
    expect(within(workloadRegion).getByText("9")).toBeInTheDocument();

    const workloadCard = workloadRegion.closest(".bg-blue-600\\/10") as HTMLElement;
    const workloadHeader = within(workloadCard).getByRole("heading", { name: "Workload" }).parentElement;
    expect(workloadHeader).toHaveClass("flex-wrap");
  });
});
