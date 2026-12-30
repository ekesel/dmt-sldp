/**
 * @vitest-environment jsdom
 */
import React from "react";
import { render, screen, fireEvent, waitFor, cleanup, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import DeveloperDetailsPage from "../../app/(dashboard)/metrics/[id]/page";
import { developers, sprints, Developer } from "@dmt/api";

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

function getSprintHistoryTable(): HTMLElement {
  const heading = screen.getByRole("heading", { name: "Sprint History" });
  const section = heading.closest("div")?.parentElement;
  if (!section) {
    throw new Error("Could not find Sprint History section");
  }
  return within(section).getByRole("table");
}

const mockDeveloper: Developer = {
  id: "dev@example.com",
  developer_name: "Dev One",
  developer_email: "dev@example.com",
  projects: [
    { id: 1, name: "Licensing", active: true },
    { id: 2, name: "Shared Assessment", active: true },
    { id: 3, name: "Legacy Portal", active: false },
  ],
};

const allProjectsResponse = [
  {
    is_summary: true,
    sprint_name: "All Projects (Current)",
    project_names: ["Licensing", "Shared Assessment"],
    story_points_completed: 9,
    ai_usage_percent: 28,
    code_ai_usage_percent: 22,
    prs_merged: 14,
    prs_reviewed: 8,
    dmt_compliance_rate: 85,
    defects_attributed: 0,
    workload: null,
  },
  // Licensing: 6 sprints supplied so we verify only last 5 sprints are averaged & expanded
  {
    project_id: 1,
    project_name: "Licensing",
    sprint_name: "Sprint 6",
    sprint_end_date: "2026-12-20",
    story_points_completed: 10,
    code_ai_usage_percent: 40,
    ai_usage_percent: 50,
    prs_merged: 4,
    prs_reviewed: 2,
    dmt_compliance_rate: 100,
  },
  {
    project_id: 1,
    project_name: "Licensing",
    sprint_name: "Sprint 5",
    sprint_end_date: "2026-12-06",
    story_points_completed: 8,
    code_ai_usage_percent: 30,
    ai_usage_percent: 40,
    prs_merged: 2,
    prs_reviewed: 1,
    dmt_compliance_rate: 80,
  },
  {
    project_id: 1,
    project_name: "Licensing",
    sprint_name: "Sprint 4",
    sprint_end_date: "2026-11-22",
    story_points_completed: 6,
    code_ai_usage_percent: 20,
    ai_usage_percent: 30,
    prs_merged: 2,
    prs_reviewed: 1,
    dmt_compliance_rate: null,
  },
  {
    project_id: 1,
    project_name: "Licensing",
    sprint_name: "Sprint 3",
    sprint_end_date: "2026-11-08",
    story_points_completed: 4,
    code_ai_usage_percent: 20,
    ai_usage_percent: 20,
    prs_merged: 1,
    prs_reviewed: 0,
    dmt_compliance_rate: 90,
  },
  {
    project_id: 1,
    project_name: "Licensing",
    sprint_name: "Sprint 2",
    sprint_end_date: "2026-10-25",
    story_points_completed: 2,
    code_ai_usage_percent: 10,
    ai_usage_percent: 10,
    prs_merged: 1,
    prs_reviewed: 2,
    dmt_compliance_rate: 90,
  },
  {
    project_id: 1,
    project_name: "Licensing",
    sprint_name: "Sprint 1 (Oldest)",
    sprint_end_date: "2026-10-11",
    story_points_completed: 99,
    code_ai_usage_percent: 99,
    ai_usage_percent: 99,
    prs_merged: 99,
    prs_reviewed: 99,
    dmt_compliance_rate: 0,
  },
  // Shared Assessment: 2 active sprints
  {
    project_id: 2,
    project_name: "Shared Assessment",
    sprint_name: "SM Sprint 25",
    sprint_end_date: "2026-12-15",
    story_points_completed: 4,
    code_ai_usage_percent: 15,
    ai_usage_percent: 20,
    prs_merged: 2,
    prs_reviewed: 1,
    dmt_compliance_rate: 70,
  },
  {
    project_id: 2,
    project_name: "Shared Assessment",
    sprint_name: "SM Sprint 24",
    sprint_end_date: "2026-12-01",
    story_points_completed: 2,
    code_ai_usage_percent: 5,
    ai_usage_percent: 10,
    prs_merged: 0,
    prs_reviewed: 1,
    dmt_compliance_rate: 50,
  },
  // Inactive project should stay excluded when explicit active projects exist
  {
    project_id: 3,
    project_name: "Legacy Portal",
    sprint_name: "Legacy Sprint 9",
    sprint_end_date: "2026-11-10",
    story_points_completed: 12,
    code_ai_usage_percent: 0,
    ai_usage_percent: 0,
    prs_merged: 1,
    prs_reviewed: 0,
    dmt_compliance_rate: 100,
  },
];

describe("DeveloperDetailsPage All Projects Sprint History table", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(developers.list).mockResolvedValue([mockDeveloper]);
    vi.mocked(sprints.list).mockResolvedValue([
      { id: 101, name: "Sprint 6", start_date: "2026-12-07", end_date: "2026-12-20", status: "closed" },
    ]);
    vi.mocked(developers.getMetrics).mockImplementation(
      async (_id: string, projectId?: string | null) => {
        if (!projectId) {
          return allProjectsResponse;
        }
        return [
          {
            is_summary: true,
            sprint_name: "All Sprints",
            story_points_completed: 6,
            ai_usage_percent: 30,
            code_ai_usage_percent: 24,
            prs_merged: 10,
            prs_reviewed: 6,
            dmt_compliance_rate: 90,
            workload: null,
          },
          allProjectsResponse[1],
          allProjectsResponse[2],
        ];
      },
    );
    vi.mocked(developers.getComparison).mockResolvedValue({
      sprint_name: "All Projects (Current)",
      velocity: { you: 9, team_avg: 7 },
      compliance: { you: 85, team_avg: 80 },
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

  it("shows active projects with 5-sprint averages first and expands only the selected project's last 5 sprints", async () => {
    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      expect(screen.getByText("Licensing")).toBeInTheDocument();
    });

    const table = getSprintHistoryTable();

    // Top summary row shows the overall average across the active projects
    const bodyRows = table.querySelectorAll("tbody tr");
    expect(bodyRows[0]).toHaveAttribute("data-testid", "active-projects-average-row");
    const topAverageRow = within(table).getByTestId("active-projects-average-row");
    expect(within(topAverageRow).getByText("All Active Projects")).toBeInTheDocument();
    expect(within(topAverageRow).getByText("Avg (2 Projects)")).toBeInTheDocument();
    expect(within(topAverageRow).getByText("4.5")).toBeInTheDocument();
    expect(within(topAverageRow).getByText("17.0%")).toBeInTheDocument();
    expect(within(topAverageRow).getByText("22.5%")).toBeInTheDocument();
    expect(within(topAverageRow).getByText("1.5")).toBeInTheDocument();
    expect(within(topAverageRow).getByText("1.1")).toBeInTheDocument();
    expect(within(topAverageRow).getByText("75%")).toBeInTheDocument();

    // Active projects shown, inactive excluded
    expect(within(table).getByText("Licensing")).toBeInTheDocument();
    expect(within(table).getByText("Shared Assessment")).toBeInTheDocument();
    expect(within(table).queryByText("Legacy Portal")).not.toBeInTheDocument();

    // Individual sprints stay hidden until project dropdown opens
    expect(within(table).queryByText("Sprint 6")).not.toBeInTheDocument();
    expect(within(table).queryByText("SM Sprint 25")).not.toBeInTheDocument();

    // Verify Licensing 5-sprint average row:
    // Points (10+8+6+4+2)/5=6, ObjAI=24.0%, CustomAI=30%, PRsMerged=2, Reviews=1.2, Compliance=(100+80+90+90)/4=90%
    const licensingButton = within(table).getByRole("button", { name: /Expand sprints for Licensing/i });
    expect(licensingButton).toHaveAttribute("aria-expanded", "false");
    const licensingRow = licensingButton.closest("tr");
    expect(licensingRow).not.toBeNull();
    expect(within(licensingRow!).getByText("Avg (Last 5 Sprints)")).toBeInTheDocument();
    expect(within(licensingRow!).getByText("6")).toBeInTheDocument();
    expect(within(licensingRow!).getByText("24.0%")).toBeInTheDocument();
    expect(within(licensingRow!).getByText("30%")).toBeInTheDocument();
    expect(within(licensingRow!).getByText("2")).toBeInTheDocument();
    expect(within(licensingRow!).getByText("1.2")).toBeInTheDocument();
    expect(within(licensingRow!).getByText("90%")).toBeInTheDocument();

    // Verify Shared Assessment 2-sprint average row
    const sharedButton = within(table).getByRole("button", { name: /Expand sprints for Shared Assessment/i });
    const sharedRow = sharedButton.closest("tr");
    expect(within(sharedRow!).getByText("Avg (Last 2 Sprints)")).toBeInTheDocument();
    expect(within(sharedRow!).getByText("3")).toBeInTheDocument();
    expect(within(sharedRow!).getByText("10.0%")).toBeInTheDocument();
    expect(within(sharedRow!).getByText("15%")).toBeInTheDocument();
    expect(within(sharedRow!).getByText("60%")).toBeInTheDocument();

    // Open Licensing dropdown -> only Licensing's last 5 sprints appear (Sprint 6..2), not Sprint 1 (Oldest),
    // and Shared Assessment stays collapsed
    fireEvent.click(licensingButton);
    const collapseButton = within(table).getByRole("button", { name: /Collapse sprints for Licensing/i });
    expect(collapseButton).toHaveAttribute("aria-expanded", "true");
    expect(within(table).getByText("Sprint 6")).toBeInTheDocument();
    expect(within(table).getByText("Sprint 5")).toBeInTheDocument();
    expect(within(table).getByText("Sprint 4")).toBeInTheDocument();
    expect(within(table).getByText("Sprint 3")).toBeInTheDocument();
    expect(within(table).getByText("Sprint 2")).toBeInTheDocument();
    expect(within(table).queryByText("Sprint 1 (Oldest)")).not.toBeInTheDocument();
    expect(within(table).queryByText("SM Sprint 25")).not.toBeInTheDocument();

    // Collapsing hides the child sprint rows again
    fireEvent.click(collapseButton);
    expect(within(table).getByRole("button", { name: /Expand sprints for Licensing/i })).toHaveAttribute("aria-expanded", "false");
    expect(within(table).queryByText("Sprint 6")).not.toBeInTheDocument();

    // Switch to specific project -> normal flat Sprint History rows render
    fireEvent.click(screen.getByRole("button", { name: /All Projects Combined/i }));
    fireEvent.click(screen.getAllByRole("button", { name: /Licensing/i })[0]);

    await waitFor(() => {
      const updatedTable = getSprintHistoryTable();
      expect(within(updatedTable).queryByTestId("active-projects-average-row")).not.toBeInTheDocument();
      expect(within(updatedTable).queryByText("Avg (Last 5 Sprints)")).not.toBeInTheDocument();
      expect(within(updatedTable).getByText("Sprint 6")).toBeInTheDocument();
      expect(within(updatedTable).getByText("Sprint 5")).toBeInTheDocument();
    });

    // Switch back to All Projects Combined -> returns to collapsed active-project summary view
    fireEvent.click(screen.getByRole("button", { name: /Licensing\s*Active/i }));
    fireEvent.click(screen.getByRole("button", { name: /All Projects Combined/i }));

    await waitFor(() => {
      const updatedTable = getSprintHistoryTable();
      expect(within(updatedTable).getByTestId("active-projects-average-row")).toBeInTheDocument();
      expect(within(updatedTable).getByRole("button", { name: /Expand sprints for Licensing/i })).toHaveAttribute("aria-expanded", "false");
      expect(within(updatedTable).queryByText("Sprint 6")).not.toBeInTheDocument();
    });
  });

  it("displays dash for compliance average when all project sprints have null compliance", async () => {
    vi.mocked(developers.list).mockResolvedValue([
      {
        ...mockDeveloper,
        projects: [{ id: 1, name: "Licensing", active: false }],
      },
    ]);
    vi.mocked(developers.getMetrics).mockResolvedValue([
      allProjectsResponse[0],
      {
        project_id: 1,
        project_name: "Licensing",
        sprint_name: "Sprint A",
        sprint_end_date: "2026-12-10",
        story_points_completed: 5,
        code_ai_usage_percent: 10,
        ai_usage_percent: 20,
        prs_merged: 2,
        prs_reviewed: 1,
        dmt_compliance_rate: null,
      },
    ]);

    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      const table = getSprintHistoryTable();
      const row = within(table).getByRole("button", { name: /Expand sprints for Licensing/i }).closest("tr");
      expect(row).not.toBeNull();
      expect(within(row!).getByText("-")).toBeInTheDocument();
      expect(within(row!).queryByText("0%")).not.toBeInTheDocument();
    });
  });
});
