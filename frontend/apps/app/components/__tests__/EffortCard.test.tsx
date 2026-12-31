/**
 * @vitest-environment jsdom
 */
import React from "react";
import { render, screen, fireEvent, waitFor, cleanup, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import DeveloperDetailsPage from "../../app/(dashboard)/metrics/[id]/page";
import { developers, sprints, Developer, DeveloperEffortResponse } from "@dmt/api";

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
  sprints: {
    list: vi.fn(),
  },
}));

function makeParamsPromise(id: string): Promise<MockParams> {
  const value: MockParams = { id };
  const promise = Promise.resolve(value);
  resolvedParamsMap.set(promise, value);
  return promise;
}

function getEffortKpiCard(): HTMLElement {
  const heading = screen.getByRole("heading", { name: "Effort" });
  let current: HTMLElement | null = heading.parentElement;
  while (current && !current.className.includes("bg-card")) {
    current = current.parentElement;
  }
  if (!current) {
    throw new Error("Could not find Effort KPI card container");
  }
  return current;
}

const mockDeveloper: Developer = {
  id: "dev@example.com",
  developer_name: "Dev One",
  developer_email: "dev@example.com",
  projects: [{ id: 1, name: "Project A", active: true }],
};

const sampleEffortResponse: DeveloperEffortResponse = {
  planned_hours: 48,
  actual_hours: 54,
  variance_percent: 12.5,
  tasks_missing_hours: 1,
  tasks: [
    {
      id: 101,
      title: "Build login API",
      project_name: "Project A",
      sprint_name: "Sprint 35",
      planned_hours: 48,
      actual_hours: 54,
      variance_percent: 12.5,
    },
    {
      id: 102,
      title: "Update email template",
      project_name: "Project B",
      sprint_name: "Sprint 34",
      planned_hours: 8,
      actual_hours: null,
      variance_percent: null,
    },
  ],
};

describe("DeveloperDetailsPage Effort KPI card", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(developers.list).mockResolvedValue([mockDeveloper]);
    vi.mocked(developers.getMetrics).mockResolvedValue([
      {
        is_summary: true,
        sprint_name: "Sprint 35",
        story_points_completed: 10,
        ai_usage_percent: 40,
        dmt_compliance_rate: 90,
        defects_attributed: 0,
        workload: { total: 4, completed: 2, in_progress: 1, todo: 1, status: "Balanced" },
      },
    ]);
    vi.mocked(developers.getComparison).mockResolvedValue({
      sprint_name: "Sprint 35",
      velocity: { you: 10, team_avg: 8 },
      compliance: { you: 90, team_avg: 85 },
    });
    vi.mocked(developers.getTrends).mockResolvedValue({ projects: [], points: [] });
    vi.mocked(sprints.list).mockResolvedValue([
      { id: 35, name: "Sprint 35", start_date: "2026-12-01", end_date: "2026-12-14", status: "active" },
    ]);
    vi.mocked(developers.getEffort).mockResolvedValue(sampleEffortResponse);
  });

  afterEach(() => {
    cleanup();
  });

  it("fetches effort for All Projects on initial load and displays planned, actual, variance, and missing hours", async () => {
    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      const card = getEffortKpiCard();
      expect(within(card).getByText("54 h")).toBeInTheDocument();
      expect(within(card).getByText("48 h planned")).toBeInTheDocument();
      expect(within(card).getByText("54 h actual")).toBeInTheDocument();
      expect(within(card).getByText("+12.5% variance")).toBeInTheDocument();
      expect(within(card).getByText("1 task missing hours")).toBeInTheDocument();
      expect(within(card).getByText("Last 5 sprints · View tasks")).toBeInTheDocument();
    });

    expect(developers.getEffort).toHaveBeenCalledTimes(1);
    expect(developers.getEffort).toHaveBeenCalledWith("dev@example.com", null, undefined);
  });

  it("opens the tasks popup on card click without making a second API call and renders em dashes for nulls", async () => {
    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      expect(within(getEffortKpiCard()).getByText("48 h planned")).toBeInTheDocument();
    });

    fireEvent.click(getEffortKpiCard());

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Effort Task Breakdown")).toBeInTheDocument();
    expect(within(dialog).getByText("Build login API")).toBeInTheDocument();
    expect(within(dialog).getByText("Project A")).toBeInTheDocument();
    expect(within(dialog).getByText("Sprint 35")).toBeInTheDocument();
    expect(within(dialog).getByText("Update email template")).toBeInTheDocument();
    expect(within(dialog).getByText("Project B")).toBeInTheDocument();
    expect(within(dialog).getByText("Sprint 34")).toBeInTheDocument();
    expect(within(dialog).getByText("8 h")).toBeInTheDocument();
    expect(within(dialog).getAllByText("—").length).toBeGreaterThanOrEqual(2);

    // No second API call when opening the popup
    expect(developers.getEffort).toHaveBeenCalledTimes(1);

    fireEvent.click(within(dialog).getByRole("button", { name: "Close effort details" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("formats negative variance and displays em dashes instead of 0 when totals are null", async () => {
    vi.mocked(developers.getEffort).mockResolvedValue({
      planned_hours: 20,
      actual_hours: null,
      variance_percent: -10,
      tasks_missing_hours: 2,
      tasks: [],
    });

    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      const card = getEffortKpiCard();
      expect(within(card).getByText("20 h planned")).toBeInTheDocument();
      expect(within(card).getByText("— actual")).toBeInTheDocument();
      expect(within(card).getByText("-10% variance")).toBeInTheDocument();
      expect(within(card).getByText("2 tasks missing hours")).toBeInTheDocument();
      expect(within(card).queryByText("0 h actual")).not.toBeInTheDocument();
    });
  });

  it("displays API error messages cleanly on the Effort card", async () => {
    vi.mocked(developers.getEffort).mockResolvedValue({
      planned_hours: null,
      actual_hours: null,
      variance_percent: null,
      tasks_missing_hours: null,
      tasks: [],
      error: "Sprint not found",
    });

    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      const card = getEffortKpiCard();
      expect(within(card).getByText("Sprint not found")).toBeInTheDocument();
      expect(within(card).getByText("Effort unavailable")).toBeInTheDocument();
    });
  });

  it("queries effort for All Sprints, single selected sprint, multiple selected sprints, and handles rejected errors", async () => {
    vi.mocked(sprints.list).mockResolvedValue([
      { id: 35, name: "Sprint 35", start_date: "2026-12-01", end_date: "2026-12-14", status: "active" },
      { id: 34, name: "Sprint 34", start_date: "2026-11-15", end_date: "2026-11-29", status: "closed" },
    ]);

    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      expect(within(getEffortKpiCard()).getByText("48 h planned")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /All Projects Combined/i }));
    fireEvent.click(screen.getByRole("button", { name: /Project A/i }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /All Sprints/i })).toBeInTheDocument();
      expect(developers.getEffort).toHaveBeenLastCalledWith("dev@example.com", "1", "all");
    });

    vi.mocked(developers.getEffort).mockRejectedValueOnce(new Error("Missing sprint permission"));
    fireEvent.click(screen.getByRole("button", { name: /All Sprints/i }));
    fireEvent.click(screen.getByRole("button", { name: /Sprint 34/i }));

    await waitFor(() => {
      expect(developers.getEffort).toHaveBeenLastCalledWith("dev@example.com", "1", [34]);
      const card = getEffortKpiCard();
      expect(within(card).getByText("Missing sprint permission")).toBeInTheDocument();
    });

    // Selecting a second sprint passes both sprint IDs and shows the aggregated effort data
    fireEvent.click(screen.getByRole("button", { name: /Sprint 35/i }));

    await waitFor(() => {
      expect(developers.getEffort).toHaveBeenLastCalledWith("dev@example.com", "1", [34, 35]);
      const card = getEffortKpiCard();
      expect(within(card).getByText("48 h planned")).toBeInTheDocument();
      expect(within(card).getByText("Across 2 sprints · View tasks")).toBeInTheDocument();
    });
  });

  it("does not render raw HTML error documents on the Effort card", async () => {
    vi.mocked(developers.getEffort).mockRejectedValueOnce(
      new Error(
        '<!doctype html> <html lang="en"> <head> <title>Not Found</title> </head> <body> <h1>Not Found</h1> <p>The requested resource was not found on this server.</p> </body> </html>',
      ),
    );

    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      const card = getEffortKpiCard();
      expect(within(card).getByText("Failed to load effort data")).toBeInTheDocument();
      expect(within(card).getByText("Effort unavailable")).toBeInTheDocument();
      expect(within(card).queryByText(/<!doctype|<html/i)).not.toBeInTheDocument();
      const kpiGrid = card.parentElement;
      expect(kpiGrid).toHaveClass("lg:grid-cols-3", "lg:auto-rows-fr");
      expect(kpiGrid).not.toHaveClass("xl:grid-cols-6");
    });
  });

  it("displays 0% variance instead of a hyphen when variance_percent is null", async () => {
    vi.mocked(developers.getEffort).mockResolvedValue({
      planned_hours: 0,
      actual_hours: 0,
      variance_percent: null,
      tasks_missing_hours: 0,
      tasks: [],
    });

    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      const card = getEffortKpiCard();
      expect(within(card).getByText("0% variance")).toBeInTheDocument();
      expect(within(card).queryByText("— variance")).not.toBeInTheDocument();
    });
  });
});
