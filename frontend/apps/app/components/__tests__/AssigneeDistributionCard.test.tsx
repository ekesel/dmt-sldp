/**
 * @vitest-environment jsdom
 */
import { render, screen, cleanup } from "@testing-library/react";
import { describe, it, expect, afterEach } from "vitest";
import React from "react";
import { AssigneeDistributionCard } from "../AssigneeDistributionCard";
import { AssigneeEntry } from "../../hooks/useDashboardData";

describe("AssigneeDistributionCard", () => {
  afterEach(() => {
    cleanup();
  });

  const baseAssignee: AssigneeEntry = {
    id: 1,
    name: "Ekansh",
    email: "ekansh@samta.ai",
    is_portal_user: true,
    total: 29,
    in_progress: 3,
    completed: 24,
    avg_cycle_time_days: 2.4,
    seniority: "senior",
    capacity: 1.3,
    ideal_min: 20,
    ideal_max: 38,
    workload_status: "Balanced",
    workload_note: "Ideal 20–38 tasks in 5 sprints · has 29",
    allocation_note: "OCS 80% · DMT 20%",
    has_allocation: true,
    allocation_warning: null,
    use_allocation: true,
  };

  describe("Row counts", () => {
    it("shows To do so the row adds up to the tooltip total", () => {
      render(<AssigneeDistributionCard assignees={[{ ...baseAssignee, todo: 2 }]} />);
      expect(screen.getByTitle("To do").textContent).toBe("2");
      expect(screen.getByTitle("In progress").textContent).toBe("3");
      expect(screen.getByTitle("Completed").textContent).toBe("24");
    });

    it("derives To do from the total when the API leaves it out", () => {
      render(<AssigneeDistributionCard assignees={[baseAssignee]} />);
      expect(screen.getByTitle("To do").textContent).toBe("2"); // 29 - 3 - 24
    });
  });

  describe("1. Workload Status Badge Tooltip", () => {
    it("displays the badge using workload_status", () => {
      render(<AssigneeDistributionCard assignees={[baseAssignee]} />);
      expect(screen.getByText("Balanced")).toBeInTheDocument();
    });

    it("displays Overloaded badge with appropriate status label", () => {
      const overloadedAssignee: AssigneeEntry = {
        ...baseAssignee,
        workload_status: "Overloaded",
        workload_note: "Ideal 10–15 tasks · has 25",
      };
      render(<AssigneeDistributionCard assignees={[overloadedAssignee]} />);
      expect(screen.getByText("Overloaded")).toBeInTheDocument();
    });

    it("displays Underutilised/Underutilized badge with appropriate status label", () => {
      const underutilizedAssignee: AssigneeEntry = {
        ...baseAssignee,
        workload_status: "Underutilised",
        workload_note: "Ideal 15–20 tasks · has 5",
      };
      render(<AssigneeDistributionCard assignees={[underutilizedAssignee]} />);
      expect(screen.getByText("Underutilised")).toBeInTheDocument();
    });

    it("shows both workload_note (line 1) and allocation_note (line 2) on status tooltip", () => {
      render(<AssigneeDistributionCard assignees={[baseAssignee]} />);
      const workloadNoteEl = screen.getByText("Ideal 20–38 tasks in 5 sprints · has 29");
      const allocationNoteEl = screen.getByText("OCS 80% · DMT 20%");
      expect(workloadNoteEl).toBeInTheDocument();
      expect(allocationNoteEl).toBeInTheDocument();
      // Ensure they are displayed directly without modification
      expect(workloadNoteEl.textContent).toBe(baseAssignee.workload_note);
      expect(allocationNoteEl.textContent).toBe(baseAssignee.allocation_note);
    });

    it("if workload_status and workload_note are null, do not render the badge or tooltip", () => {
      const nullAssignee: AssigneeEntry = {
        ...baseAssignee,
        total: 0,
        in_progress: 0,
        completed: 0,
        workload_status: null,
        workload_note: null,
        allocation_note: null,
      };
      render(<AssigneeDistributionCard assignees={[nullAssignee]} />);
      expect(screen.queryByText("Balanced")).not.toBeInTheDocument();
      expect(screen.queryByText("Overloaded")).not.toBeInTheDocument();
      expect(screen.queryByText("Underutilised")).not.toBeInTheDocument();
      expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
    });

    it("renders line 1 even if allocation_note is null", () => {
      const noAllocNoteAssignee: AssigneeEntry = {
        ...baseAssignee,
        allocation_note: null,
      };
      render(<AssigneeDistributionCard assignees={[noAllocNoteAssignee]} />);
      expect(screen.getByText("Balanced")).toBeInTheDocument();
      expect(screen.getByText("Ideal 20–38 tasks in 5 sprints · has 29")).toBeInTheDocument();
    });
  });

  describe("2. Missing Allocation Warning Icon", () => {
    it("shows warning icon only when has_allocation === false", () => {
      const unallocatedAssignee: AssigneeEntry = {
        ...baseAssignee,
        has_allocation: false,
        allocation_warning: "No allocation on DMT (counted at 100%). Workload status may not be accurate.",
      };
      render(<AssigneeDistributionCard assignees={[unallocatedAssignee]} />);
      const warningIcon = screen.getByTestId("allocation-warning-icon");
      expect(warningIcon).toBeInTheDocument();
    });

    it("does not show warning icon when has_allocation is true", () => {
      render(<AssigneeDistributionCard assignees={[baseAssignee]} />);
      expect(screen.queryByTestId("allocation-warning-icon")).not.toBeInTheDocument();
    });

    it("does not show warning icon when has_allocation is undefined", () => {
      const undefinedAllocAssignee: AssigneeEntry = {
        ...baseAssignee,
        has_allocation: undefined,
      };
      render(<AssigneeDistributionCard assignees={[undefinedAllocAssignee]} />);
      expect(screen.queryByTestId("allocation-warning-icon")).not.toBeInTheDocument();
    });

    it("shows allocation_warning tooltip text when allocation_warning is present", () => {
      const warningText = "No allocation in Oct 2026 (OCS) but has work in these sprints · Only 50% allocated. Workload status may not be accurate.";
      const unallocatedAssignee: AssigneeEntry = {
        ...baseAssignee,
        has_allocation: false,
        allocation_warning: warningText,
      };
      render(<AssigneeDistributionCard assignees={[unallocatedAssignee]} />);
      const tooltip = screen.getByText(warningText);
      expect(tooltip).toBeInTheDocument();
    });

    it("does not show an empty tooltip if allocation_warning is null", () => {
      const unallocatedAssignee: AssigneeEntry = {
        ...baseAssignee,
        has_allocation: false,
        allocation_warning: null,
      };
      render(<AssigneeDistributionCard assignees={[unallocatedAssignee]} />);
      // Warning icon is shown
      expect(screen.getByTestId("allocation-warning-icon")).toBeInTheDocument();
      // But no warning tooltip is rendered
      expect(screen.queryByText(/Workload status may not be accurate/i)).not.toBeInTheDocument();
    });

    it("does not show an empty tooltip if allocation_warning is empty string", () => {
      const unallocatedAssignee: AssigneeEntry = {
        ...baseAssignee,
        has_allocation: false,
        allocation_warning: "   ",
      };
      render(<AssigneeDistributionCard assignees={[unallocatedAssignee]} />);
      expect(screen.getByTestId("allocation-warning-icon")).toBeInTheDocument();
    });

    it("never displays warning icon when Use Allocation is OFF in Workload Settings (person.use_allocation = false)", () => {
      const unallocatedAssignee: AssigneeEntry = {
        ...baseAssignee,
        has_allocation: false,
        use_allocation: false,
        allocation_warning: "No allocation set",
      };
      render(<AssigneeDistributionCard assignees={[unallocatedAssignee]} />);
      expect(screen.queryByTestId("allocation-warning-icon")).not.toBeInTheDocument();
    });

    it("never displays warning icon when Use Allocation is OFF via prop (useAllocation = false)", () => {
      const unallocatedAssignee: AssigneeEntry = {
        ...baseAssignee,
        has_allocation: false,
        use_allocation: true,
        allocation_warning: "No allocation set",
      };
      render(<AssigneeDistributionCard assignees={[unallocatedAssignee]} useAllocation={false} />);
      expect(screen.queryByTestId("allocation-warning-icon")).not.toBeInTheDocument();
    });
  });

  describe("3. Single and Multiple Sprint Scenarios", () => {
    it("handles single sprint workload note and allocation note safely", () => {
      const singleSprintAssignee: AssigneeEntry = {
        ...baseAssignee,
        workload_note: "Ideal 3–4 tasks · has 5",
        allocation_note: "OCS 80% · DMT 20%",
      };
      render(
        <AssigneeDistributionCard
          assignees={[singleSprintAssignee]}
          sprintRangeLabel="Sprint 101"
        />
      );
      expect(screen.getByText("Ideal 3–4 tasks · has 5")).toBeInTheDocument();
      expect(screen.getByText("OCS 80% · DMT 20%")).toBeInTheDocument();
      expect(screen.getByText("Sprint 101")).toBeInTheDocument();
    });

    it("handles multiple sprints scenario with sprint range label", () => {
      const multiSprintAssignee: AssigneeEntry = {
        ...baseAssignee,
        workload_note: "Ideal 15–20 tasks in 3 sprints · has 18",
        allocation_note: "DMT 100%",
      };
      render(
        <AssigneeDistributionCard
          assignees={[multiSprintAssignee]}
          sprintRangeLabel="Sprint 101 - Sprint 103"
        />
      );
      expect(screen.getByText("Ideal 15–20 tasks in 3 sprints · has 18")).toBeInTheDocument();
      expect(screen.getByText("DMT 100%")).toBeInTheDocument();
      expect(screen.getByText("Sprint 101 - Sprint 103")).toBeInTheDocument();
    });
  });
});
