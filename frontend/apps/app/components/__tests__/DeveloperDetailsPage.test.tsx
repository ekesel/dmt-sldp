/**
 * @vitest-environment jsdom
 */
import React from "react";
import { render, screen, fireEvent, waitFor, cleanup, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import DeveloperDetailsPage from "../../app/(dashboard)/metrics/[id]/page";
import { AssigneeDistributionCard } from "../AssigneeDistributionCard";
import { AssigneeEntry } from "../../hooks/useDashboardData";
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

interface MockWorkload {
  total: number;
  in_progress: number;
  completed: number;
  todo: number;
  status: string;
  // AI GENERATED CODE START
  ideal_min: number | null;
  ideal_max: number | null;
  allocation_warning?: string | null;
  // AI GENERATED CODE END
}

interface MockMetricRow {
  sprint_name: string;
  project_name?: string;
  project_names?: string[];
  story_points_completed: number;
  items_completed: number;
  commits_count: number;
  prs_authored: number;
  prs_merged: number;
  prs_reviewed: number;
  defects_attributed: number;
  dmt_compliance_rate: number;
  ai_usage_percent: number;
  code_ai_usage_percent: number;
  is_selected?: boolean;
  workload: MockWorkload | null;
}

interface MockComparison {
  sprint_name: string;
  velocity: { you: number; team_avg: number };
  compliance: { you: number; team_avg: number };
}

interface MockSprint {
  id: number;
  name: string;
  start_date: string;
  end_date: string;
  status: string;
}

function makeParamsPromise(id: string): Promise<MockParams> {
  const value: MockParams = { id };
  const promise = Promise.resolve(value);
  resolvedParamsMap.set(promise, value);
  return promise;
}

function getKpiCard(title: string): HTMLElement {
  const heading = screen.getAllByRole("heading", { name: title })[0];
  let current: HTMLElement | null = heading.parentElement;
  while (current && !current.className.includes("bg-card")) {
    current = current.parentElement;
  }
  if (!current) {
    throw new Error(`Could not find ${title} KPI card container`);
  }
  return current;
}

function getWorkloadKpiCard(): HTMLElement {
  return getKpiCard("Workload");
}

const mockDeveloper: Developer = {
  id: "dev@example.com",
  developer_name: "Dev One",
  developer_email: "dev@example.com",
  projects: [
    { id: 1, name: "Project Alpha", active: true },
  ],
};

const allProjectsMetrics: MockMetricRow[] = [
  {
    sprint_name: "All Projects (Current)",
    project_names: ["Project Alpha", "Project Beta"],
    story_points_completed: 21,
    items_completed: 11,
    commits_count: 18,
    prs_authored: 6,
    prs_merged: 5,
    prs_reviewed: 4,
    defects_attributed: 1,
    dmt_compliance_rate: 92,
    ai_usage_percent: 45,
    code_ai_usage_percent: 38,
    workload: {
      total: 14,
      completed: 9,
      in_progress: 3,
      todo: 2,
      status: "Overloaded",
      ideal_min: 6,
      ideal_max: 10,
    },
  },
];

const projectSprints: MockSprint[] = [
  {
    id: 20,
    name: "Sprint 2",
    start_date: "2026-12-01",
    end_date: "2026-12-14",
    status: "active",
  },
  {
    id: 10,
    name: "Sprint 1",
    start_date: "2026-11-15",
    end_date: "2026-11-29",
    status: "closed",
  },
  {
    id: 5,
    name: "Sprint 0",
    start_date: "2026-11-01",
    end_date: "2026-11-14",
    status: "closed",
  },
  {
    id: 4,
    name: "Sprint Null",
    start_date: "2026-10-15",
    end_date: "2026-10-31",
    status: "closed",
  },
];

const sprint2Row: MockMetricRow = {
  sprint_name: "Sprint 2",
  project_name: "Project Alpha",
  story_points_completed: 13,
  items_completed: 2,
  commits_count: 10,
  prs_authored: 3,
  prs_merged: 3,
  prs_reviewed: 2,
  defects_attributed: 1,
  dmt_compliance_rate: 95,
  ai_usage_percent: 50,
  code_ai_usage_percent: 40,
  workload: {
    total: 7,
    completed: 2,
    in_progress: 3,
    todo: 2,
    status: "Overloaded",
    ideal_min: 3,
    ideal_max: 5,
  },
};

const sprint1Row: MockMetricRow = {
  sprint_name: "Sprint 1",
  project_name: "Project Alpha",
  story_points_completed: 8,
  items_completed: 2,
  commits_count: 7,
  prs_authored: 2,
  prs_merged: 2,
  prs_reviewed: 3,
  defects_attributed: 0,
  dmt_compliance_rate: 88,
  ai_usage_percent: 30,
  code_ai_usage_percent: 25,
  workload: {
    total: 4,
    completed: 2,
    in_progress: 1,
    todo: 1,
    status: "Balanced",
    ideal_min: 3,
    ideal_max: 5,
  },
};

const sprint0Row: MockMetricRow = {
  sprint_name: "Sprint 0",
  project_name: "Project Alpha",
  story_points_completed: 0,
  items_completed: 0,
  commits_count: 0,
  prs_authored: 0,
  prs_merged: 0,
  prs_reviewed: 0,
  defects_attributed: 0,
  dmt_compliance_rate: 100,
  ai_usage_percent: 0,
  code_ai_usage_percent: 0,
  workload: {
    total: 0,
    completed: 0,
    in_progress: 0,
    todo: 0,
    status: "Underutilised",
    ideal_min: 3,
    ideal_max: 5,
  },
};

const sprintNullWorkloadRow: MockMetricRow = {
  ...sprint0Row,
  sprint_name: "Sprint Null",
  workload: null,
};

describe("DeveloperDetailsPage Workload KPI card", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(developers.list).mockResolvedValue([mockDeveloper]);
    vi.mocked(sprints.list).mockResolvedValue(projectSprints);

    vi.mocked(developers.getMetrics).mockImplementation(
      async (_id: string, projectId?: string | null, sprintIds?: number[] | "all") => {
        const sprintId = Array.isArray(sprintIds) ? sprintIds[0] : undefined;
        if (!projectId) {
          return allProjectsMetrics;
        }
        if (sprintId === 10) {
          return [
            { ...sprint2Row, is_selected: false },
            { ...sprint1Row, is_selected: true },
          ];
        }
        if (sprintId === 5) {
          return [
            { ...sprint2Row, is_selected: false },
            { ...sprint0Row, is_selected: true },
          ];
        }
        if (sprintId === 4) {
          return [
            { ...sprint2Row, is_selected: false },
            { ...sprintNullWorkloadRow, is_selected: true },
          ];
        }
        return [
          { ...sprint2Row, is_selected: sprintId === 20 },
          { ...sprint1Row, is_selected: false },
        ];
      },
    );

    vi.mocked(developers.getComparison).mockImplementation(
      async (_id: string, projectId?: string | null, sprintIds?: number[] | "all"): Promise<MockComparison> => {
        const sprintId = Array.isArray(sprintIds) ? sprintIds[0] : undefined;
        if (!projectId) {
          return {
            sprint_name: "All Projects (Current)",
            velocity: { you: 21, team_avg: 18 },
            compliance: { you: 92, team_avg: 85 },
          };
        }
        if (sprintId === 10) {
          return {
            sprint_name: "Sprint 1",
            velocity: { you: 8, team_avg: 7 },
            compliance: { you: 88, team_avg: 84 },
          };
        }
        if (sprintId === 5) {
          return {
            sprint_name: "Sprint 0",
            velocity: { you: 0, team_avg: 5 },
            compliance: { you: 100, team_avg: 80 },
          };
        }
        if (sprintId === 4) {
          return {
            sprint_name: "Sprint Null",
            velocity: { you: 0, team_avg: 5 },
            compliance: { you: 100, team_avg: 80 },
          };
        }
        return {
          sprint_name: "Sprint 2",
          velocity: { you: 13, team_avg: 10 },
          compliance: { you: 95, team_avg: 86 },
        };
      },
    );
  });

  afterEach(() => {
    cleanup();
  });

  it("displays workload.total instead of completed tasks and preserves 'Items across active sprints' for All Projects", async () => {
    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      expect(screen.getByText("Dev One")).toBeInTheDocument();
    });

    const card = getWorkloadKpiCard();
    expect(within(card).getByText("14")).toBeInTheDocument();
    expect(within(card).queryByText("9")).not.toBeInTheDocument();
    expect(within(card).queryByText("11")).not.toBeInTheDocument();
    expect(within(card).getByText("Overloaded")).toBeInTheDocument();
    expect(within(card).getByText("Items across active sprints")).toBeInTheDocument();
    expect(within(card).getByText("Ideal: 6–10")).toBeInTheDocument();
  });

  it("displays 'Assigned in {sprint}' and updates number and status cleanly when switching sprints", async () => {
    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      expect(screen.getByText("Dev One")).toBeInTheDocument();
    });

    // Switch Project dropdown from "All Projects Combined" to "Project Alpha"
    fireEvent.click(screen.getByRole("button", { name: /All Projects Combined/i }));
    fireEvent.click(screen.getByRole("button", { name: /Project Alpha/i }));

    await waitFor(() => {
      const card = getWorkloadKpiCard();
      expect(within(card).getByText("Assigned in Sprint 2")).toBeInTheDocument();
      expect(within(card).getByText("7")).toBeInTheDocument();
      expect(within(card).getByText("Overloaded")).toBeInTheDocument();
    });

    expect(screen.queryByText(/Completed in/i)).not.toBeInTheDocument();

    // Switch SprintSelector from Sprint 2 to Sprint 1
    fireEvent.click(screen.getByRole("button", { name: /Sprint 2/i }));
    fireEvent.click(screen.getByRole("button", { name: /Sprint 1/i }));

    await waitFor(() => {
      const card = getWorkloadKpiCard();
      expect(within(card).getByText("Assigned in Sprint 1")).toBeInTheDocument();
      expect(within(card).getByText("4")).toBeInTheDocument();
      expect(within(card).getByText("Balanced")).toBeInTheDocument();
    });

    expect(screen.queryByText("Completed in Sprint 1")).not.toBeInTheDocument();

    // Switch to Sprint 0 where workload.total is 0 -> displays 0 and Underutilised
    fireEvent.click(screen.getByRole("button", { name: /Sprint 1/i }));
    fireEvent.click(screen.getByRole("button", { name: /Sprint 0/i }));

    await waitFor(() => {
      const card = getWorkloadKpiCard();
      expect(within(card).getByText("Assigned in Sprint 0")).toBeInTheDocument();
      expect(within(card).getByText("0")).toBeInTheDocument();
      expect(within(card).getByText("Underutilised")).toBeInTheDocument();
    });

    // Switch to Sprint Null where workload is null -> falls back to 0
    fireEvent.click(screen.getByRole("button", { name: /Sprint 0/i }));
    fireEvent.click(screen.getByRole("button", { name: /Sprint Null/i }));

    await waitFor(() => {
      const card = getWorkloadKpiCard();
      expect(within(card).getByText("Assigned in Sprint Null")).toBeInTheDocument();
      expect(within(card).getByText("0")).toBeInTheDocument();
    });

    // Switch back to All Projects Combined -> restores All Projects label and total
    fireEvent.click(screen.getByRole("button", { name: /Project Alpha/i }));
    fireEvent.click(screen.getByRole("button", { name: /All Projects Combined/i }));

    await waitFor(() => {
      const card = getWorkloadKpiCard();
      expect(within(card).getByText("Items across active sprints")).toBeInTheDocument();
      expect(within(card).getByText("14")).toBeInTheDocument();
      expect(within(card).getByText("Overloaded")).toBeInTheDocument();
    });
  });

  // AI GENERATED CODE START
  it("shows 'Not allocated' with the allocation warning and no ideal range", async () => {
    const warning = "No allocation on this project in May 2026. Workload status may not be accurate.";
    vi.mocked(developers.getMetrics).mockResolvedValue([
      {
        ...sprint0Row,
        is_selected: true,
        workload: { ...sprint0Row.workload!, status: "Not allocated", ideal_min: null, ideal_max: null, allocation_warning: warning },
      },
    ]);
    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      const card = getWorkloadKpiCard();
      expect(within(card).getByText("Not allocated")).toBeInTheDocument();
      expect(within(card).getByText(warning)).toBeInTheDocument();
      expect(within(card).queryByText(/Ideal:/)).not.toBeInTheDocument();
    });
  });

  // AI GENERATED CODE END
  it("matches the Team Workload dashboard total and status for the same sprint", async () => {
    const teamAssigneeForSprint1: AssigneeEntry = {
      id: 1,
      name: "Dev One",
      email: "dev@example.com",
      is_portal_user: true,
      total: 4,
      completed: 2,
      in_progress: 1,
      todo: 1,
      avg_cycle_time_days: 2.0,
      seniority: "mid",
      ideal_min: 3,
      ideal_max: 5,
      workload_status: "Balanced",
      workload_note: "4 tasks · ideal 3–5",
      has_allocation: true,
    };

    render(
      <div>
        <DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />
        <AssigneeDistributionCard
          assignees={[teamAssigneeForSprint1]}
          sprintRangeLabel="Sprint 1"
        />
      </div>,
    );

    await waitFor(() => {
      expect(screen.getAllByText("Dev One").length).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getByRole("button", { name: /All Projects Combined/i }));
    fireEvent.click(screen.getByRole("button", { name: /Project Alpha/i }));

    await waitFor(() => {
      const card = getWorkloadKpiCard();
      expect(within(card).getByText("Assigned in Sprint 2")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Sprint 2/i }));
    fireEvent.click(screen.getByRole("button", { name: /Sprint 1/i }));

    await waitFor(() => {
      const card = getWorkloadKpiCard();
      expect(within(card).getByText("Assigned in Sprint 1")).toBeInTheDocument();
      expect(within(card).getByText("4")).toBeInTheDocument();
      expect(within(card).getByText("Balanced")).toBeInTheDocument();
    });

    // Team Workload card displays to do (1) + in progress (1) + completed (2) = 4 and Balanced status
    const todoCount = Number(screen.getByTitle("To do").textContent);
    const inProgressCount = Number(screen.getByTitle("In progress").textContent);
    const completedCount = Number(screen.getByTitle("Completed").textContent);
    expect(todoCount + inProgressCount + completedCount).toBe(4);
    expect(screen.getByText("4 tasks · ideal 3–5")).toBeInTheDocument();
    expect(within(getWorkloadKpiCard()).getByText("4")).toBeInTheDocument();
    expect(within(getWorkloadKpiCard()).getByText("Balanced")).toBeInTheDocument();
  });

  it("ignores stale sprint responses when a newer sprint request finishes first", async () => {
    let resolveSprint2!: (value: MockMetricRow[]) => void;

    vi.mocked(developers.getMetrics).mockImplementation(
      (_id: string, projectId?: string | null, sprintIds?: number[] | "all") => {
        const sprintId = Array.isArray(sprintIds) ? sprintIds[0] : undefined;
        if (!projectId) {
          return Promise.resolve(allProjectsMetrics);
        }
        if (sprintId === 20) {
          return new Promise<MockMetricRow[]>((resolve) => {
            resolveSprint2 = resolve;
          });
        }
        if (sprintId === 10) {
          return Promise.resolve([{ ...sprint1Row, is_selected: true }]);
        }
        return Promise.resolve([{ ...sprint2Row, is_selected: false }]);
      },
    );

    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      expect(screen.getByText("Dev One")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /All Projects Combined/i }));
    fireEvent.click(screen.getByRole("button", { name: /Project Alpha/i }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Sprint 2/i })).toBeInTheDocument();
    });

    // Immediately switch to Sprint 1 while Sprint 2 metrics request is still pending
    fireEvent.click(screen.getByRole("button", { name: /Sprint 2/i }));
    fireEvent.click(screen.getByRole("button", { name: /Sprint 1/i }));

    await waitFor(() => {
      const card = getWorkloadKpiCard();
      expect(within(card).getByText("Assigned in Sprint 1")).toBeInTheDocument();
      expect(within(card).getByText("4")).toBeInTheDocument();
    });

    // Now resolve the older Sprint 2 request and verify Sprint 1 stays displayed
    resolveSprint2([{ ...sprint2Row, is_selected: true }]);
    await waitFor(() => {
      const card = getWorkloadKpiCard();
      expect(within(card).getByText("Assigned in Sprint 1")).toBeInTheDocument();
      expect(within(card).getByText("4")).toBeInTheDocument();
      expect(within(card).getByText("Balanced")).toBeInTheDocument();
    });
  });

  it("uses the page-load loader design during initial fetch and project/sprint updates", async () => {
    let resolveInitialMetrics!: (value: MockMetricRow[]) => void;
    let resolveReloadMetrics!: (value: MockMetricRow[]) => void;

    vi.mocked(developers.getMetrics).mockImplementation(
      (_id: string, projectId?: string) => {
        if (!projectId) {
          return new Promise<MockMetricRow[]>((resolve) => {
            resolveInitialMetrics = resolve;
          });
        }
        return new Promise<MockMetricRow[]>((resolve) => {
          resolveReloadMetrics = resolve;
        });
      },
    );

    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    // Even after developers.list() resolves immediately, initial load keeps the
    // page-load loader visible until metrics resolve.
    await waitFor(() => {
      expect(developers.list).toHaveBeenCalled();
    });
    expect(screen.getByText("Loading developer performance data...")).toBeInTheDocument();
    expect(screen.queryByText("Updating developer performance data...")).not.toBeInTheDocument();

    resolveInitialMetrics(allProjectsMetrics);
    await waitFor(() => {
      expect(screen.getByText("Dev One")).toBeInTheDocument();
    });

    // Switch project and verify the reload overlay uses the same loader design
    fireEvent.click(screen.getByRole("button", { name: /All Projects Combined/i }));
    fireEvent.click(screen.getByRole("button", { name: /Project Alpha/i }));

    await waitFor(() => {
      const status = screen.getByRole("status");
      expect(status).toHaveClass("bg-background");
      expect(status).not.toHaveClass("backdrop-blur-sm");
      expect(within(status).getByText("Loading developer performance data...")).toBeInTheDocument();
    });
    expect(screen.queryByText("Updating developer performance data...")).not.toBeInTheDocument();

    resolveReloadMetrics([{ ...sprint2Row, is_selected: true }]);
    await waitFor(() => {
      expect(screen.queryByRole("status")).not.toBeInTheDocument();
    });
  });

  it("applies Dashboard KPI card styling for headings, below text, percentage spacing, and hover highlight", async () => {
    render(<DeveloperDetailsPage params={makeParamsPromise("dev@example.com")} />);

    await waitFor(() => {
      expect(screen.getByText("Dev One")).toBeInTheDocument();
    });

    const workloadCard = getKpiCard("Workload");
    expect(workloadCard).toHaveClass("border-2", "border-primary", "hover:ring-2", "hover:ring-inset", "hover:ring-primary");

    const heading = within(workloadCard).getByRole("heading", { name: "Workload" });
    expect(heading).toHaveClass("text-primary", "font-bold", "uppercase", "text-xs", "sm:text-[0.8125rem]");
    expect(heading).not.toHaveClass("sm:text-sm", "md:text-base");

    const belowText = within(workloadCard).getByText("Items across active sprints");
    expect(belowText).toHaveClass("text-primary", "font-medium", "text-xs");
    expect(belowText).not.toHaveClass("uppercase");

    const aiCard = getKpiCard("AI Usage");
    const aiValue = within(aiCard).getByText("45%");
    expect(aiValue.tagName).toBe("P");
    expect(aiValue.querySelector("span")).toBeNull();

    const complianceCard = getKpiCard("Compliance");
    const complianceValue = within(complianceCard).getByText("92%");
    expect(complianceValue.tagName).toBe("P");
    expect(complianceValue.querySelector("span")).toBeNull();
  });
});
