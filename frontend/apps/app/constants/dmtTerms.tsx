import React from "react";

export interface DMTTerm {
  id: string;
  title: string;
  description: React.ReactNode;
}

// AI GENERATED CODE START
/** Props for one labelled block of a term: where it applies and how it is calculated there. */
interface ScopeProps {
  /** Where this applies, e.g. "Dashboard (project)" or "Metrics (developer)". */
  label: string;
  /** Explanation for that place. */
  children: React.ReactNode;
}

/**
 * One labelled section inside a term, so Dashboard (project-level) and Metrics (developer-level)
 * rules read separately.
 */
const Scope = ({ label, children }: ScopeProps) => (
  <div className="space-y-1">
    <p className="font-semibold text-accent">{label}</p>
    {children}
  </div>
);

/** Props for a bullet list of rules. */
interface RulesProps {
  /** One rule per entry. */
  items: React.ReactNode[];
}

/** Bullet list used for "what counts" rules inside a term. */
const Rules = ({ items }: RulesProps) => (
  <ul className="list-disc pl-4 space-y-1">
    {items.map((item, i) => (
      <li key={i}>{item}</li>
    ))}
  </ul>
);

const DASHBOARD = "Dashboard (project level)";
const METRICS = "Metrics (developer level)";
const DEFAULT_WINDOW =
  "By default the card uses the last 5 completed sprints; picking sprints or a date range uses those instead.";
const RESOLVED_BUG_RULES: React.ReactNode[] = [
  <>A bug counts once it is moved to <strong>Done</strong>. &quot;Dev Approved&quot; or &quot;In Testing&quot; do not count yet.</>,
  <>Not counted: bugs closed without a fix (Not a bug, Duplicate, Invalid, Won&apos;t fix, Closed).</>,
  <>Jira: the bug must be resolved between the sprint&apos;s start and its close date.</>,
  <>ClickUp: a bug already done before the sprint started is not counted again.</>,
];

export const dmtTerms: DMTTerm[] = [
  {
    id: "velocity",
    title: "Sprint Velocity",
    description: (
      <div className="space-y-3">
        <p><strong>Meaning:</strong> How much work was finished in a sprint, measured in <strong>Story Points</strong>. It answers: <em>How fast is the work getting done?</em></p>
        <Scope label={DASHBOARD}>
          <p>Story points of the stories/tasks completed in each sprint, then averaged over the sprints. {DEFAULT_WINDOW}</p>
          <Rules items={[
            "Counted: top-level stories and tasks in status Done. Bugs, epics/features and sub-tasks are not counted.",
            "ClickUp: items already done before the sprint started, and items moved to \"Closed\" (dropped), are not counted.",
            "Some boards use their own done rule set by the PM (for example VEDA: Done, Issues only).",
          ]} />
        </Scope>
        <Scope label={METRICS}>
          <p>Story points of the developer&apos;s own completed tasks and sub-tasks in the selected sprint (bugs not counted).</p>
          <Rules items={[
            "An item shared by several people gives each person only their own share of the points.",
            "All Projects: uses the last 5 completed sprints of each project, not just the latest sprint. Developer velocity counts main items only, not sub-tasks.",
          ]} />
        </Scope>
      </div>
    )
  },
  {
    id: "cycle_time",
    title: "Cycle Time",
    description: (
      <div className="space-y-3">
        <p><strong>Meaning:</strong> How long a task takes from the day work started to the day it was done. It answers: <em>Once we start a task, how quickly is it finished?</em></p>
        <Scope label={DASHBOARD}>
          <p>For every completed story/task: <strong>working days</strong> from start date to done date. Weekends and company holidays are not counted (Monday → Tuesday = 1 day, same day = 0).</p>
          <Rules items={[
            "Items without a start date are skipped.",
            "Jira: the done date is Jira's resolution date, so moving a done issue again (for example on release day) does not stretch it.",
            "Each sprint's average is weighted by how many items it completed. " + DEFAULT_WINDOW,
            "Some boards count from the creation date instead (for example VEDA: created → closed in Azure DevOps).",
          ]} />
        </Scope>
      </div>
    )
  },
  {
    id: "compliance",
    title: "DMT Compliance",
    description: (
      <div className="space-y-3">
        <p><strong>Meaning:</strong> The share of work items that pass every DMT check (see <em>DMT Compliance Rules</em>).</p>
        <Scope label={DASHBOARD}>
          <p><strong>Compliance % = compliant items ÷ all items × 100</strong>, using the top-level stories and tasks of the sprints in any status (bugs not counted). The items of all sprints in the window are added together before dividing. {DEFAULT_WINDOW}</p>
        </Scope>
        <Scope label={METRICS}>
          <p><strong>Compliance % = the developer&apos;s compliant items ÷ all their items × 100</strong> for the selected sprint, any status (bugs not counted).</p>
          <Rules items={["All Projects: average of the rates in the last 5 completed sprints of each allocated project."]} />
        </Scope>
      </div>
    )
  },
  {
    id: "objective_ai",
    title: "Objective AI/Code AI Usage",
    description: (
      <div className="space-y-3">
        <p><strong>Meaning:</strong> How much of the submitted code was written with AI, measured automatically from the code itself (not self-reported).</p>
        <p><strong>How a PR is scored:</strong> the code changes of each pull request are scanned and given an AI percentage. Only PRs whose changes were actually scanned and that added code are used.</p>
        <Scope label={DASHBOARD}>
          <p>Average AI % of the scanned PRs created during each sprint, then averaged over the sprints. {DEFAULT_WINDOW}</p>
        </Scope>
        <Scope label={METRICS}>
          <p>Average AI % of the developer&apos;s scanned PRs created during the selected sprint. If none of their PRs were scanned, the AI % stored on their work items (from linked PRs) is used.</p>
        </Scope>
      </div>
    )
  },
  {
    id: "bugs_resolved",
    title: "Bugs Resolved",
    description: (
      <div className="space-y-3">
        <p><strong>Meaning:</strong> How many bugs the team fixed.</p>
        <Scope label={DASHBOARD}>
          <p>Total resolved bugs of the sprints in the window (added up, not averaged). {DEFAULT_WINDOW}</p>
          <Rules items={RESOLVED_BUG_RULES} />
        </Scope>
        <p>The developer&apos;s own count is explained under <em>Quality Gap / Bugs</em>.</p>
      </div>
    )
  },
  {
    id: "throughput",
    title: "Throughput",
    description: (
      <div className="space-y-2">
        <p><strong>Meaning:</strong> How many items were finished in a sprint, no matter how big or small. It answers: <em>How many items did we finish?</em></p>
        <p><strong>How it is calculated:</strong> count of stories/tasks completed in the sprint (same items as Sprint Velocity, counted instead of adding their points). Resolved bugs are shown separately.</p>
      </div>
    )
  },
  {
    id: "item_volume",
    title: "Item Volume",
    description: (
      <div className="space-y-2">
        <p><strong>Meaning:</strong> The number of tasks in a sprint. It does not look at size, it only counts them.</p>
        <Rules items={[
          <><strong>Total Volume:</strong> all items planned in the sprint.</>,
          <><strong>Completed Volume:</strong> the items moved to Done.</>,
        ]} />
      </div>
    )
  },
  {
    id: "defect_density",
    title: "Defect Density",
    description: (
      <div className="space-y-2">
        <p><strong>Meaning:</strong> Bugs found compared to the work delivered. It answers: <em>Are we keeping quality while working fast?</em></p>
        <p><strong>How it is meant to be calculated:</strong> bugs found ÷ story points delivered × 100.</p>
        <p><strong>Note:</strong> this value is not calculated yet, so it shows 0 in Sprint Comparison.</p>
      </div>
    )
  },
  {
    id: "forecast",
    title: "Delivery Forecast (Monte Carlo Simulation)",
    description: (
      <div className="space-y-2">
        <p><strong>Meaning:</strong> Predicts when the remaining items will be finished. It answers: <em>When will this be done?</em></p>
        <p><strong>How it is calculated:</strong> for each remaining item it picks a random duration (created → resolved, in calendar days) from the project&apos;s last 200 resolved items, adds them up, and repeats this 10,000 times. The dates shown are the 50%, 75%, 85% and 95% points of those runs (95% = very likely done by then).</p>
      </div>
    )
  },
  {
    id: "pr_health",
    title: "PR Health (Code Review Speed)",
    description: (
      <div className="space-y-2">
        <p><strong>Meaning:</strong> How long a pull request waits for its first review after it is opened.</p>
        <p><strong>How it is meant to be calculated:</strong> for each PR, the hours from creation to the first review, averaged over the sprint&apos;s PRs.</p>
        <p><strong>Note:</strong> review time is not calculated yet, so PR Review Speed shows 0 in Sprint Comparison.</p>
      </div>
    )
  },
  {
    id: "ai_usage",
    title: "AI Usage",
    description: (
      <div className="space-y-3">
        <p><strong>Meaning:</strong> The AI assistance percentage that people report on their work items (self-reported, unlike Code AI Usage).</p>
        <Scope label={DASHBOARD}>
          <p>Average AI % of the sprint&apos;s stories/tasks that reported some AI use (items with 0% are left out), then averaged over the sprints.</p>
        </Scope>
        <Scope label={METRICS}>
          <p>Average AI % of all the developer&apos;s items in the selected sprint (bugs not counted). Items with no AI value count as 0%.</p>
          <Rules items={["All Projects: average across the last 5 completed sprints of each allocated project."]} />
        </Scope>
      </div>
    )
  },
  {
    id: "quality_gap",
    title: "Quality Gap / Bugs",
    description: (
      <div className="space-y-3">
        <p><strong>Meaning:</strong> The bugs the developer fixed in the selected sprint.</p>
        <Scope label={METRICS}>
          <p>Resolved bugs assigned to the developer in the selected sprint. In ClickUp, a bug shared with other assignees counts for each of them.</p>
          <Rules items={[
            ...RESOLVED_BUG_RULES,
            "All Projects: sum of each allocated project’s results across the last 5 completed sprints.",
          ]} />
        </Scope>
      </div>
    )
  },
  {
    id: "relative_velocity",
    title: "Relative Velocity",
    description: (
      <div className="space-y-3">
        <p><strong>Meaning:</strong> The developer&apos;s velocity next to the team average.</p>
        <Scope label={METRICS}>
          <Rules items={[
            <><strong>You:</strong> your story points in the selected sprint (the same value as the Velocity card).</>,
            <><strong>Team average:</strong> average story points of all active developers in the same sprint and project.</>,
            "All Projects: your points across the last 5 completed sprints of each project, against the same sum averaged over all developers.",
          ]} />
        </Scope>
      </div>
    )
  },
  {
    id: "workload",
    title: "Workload",
    description: (
      <div className="space-y-3">
        <p><strong>Meaning:</strong> How much work the developer has in the selected sprint compared to their ideal range.</p>
        <Scope label={METRICS}>
          <p>Uses the same numbers as the <em>Team Workload</em> card on the Dashboard for that one sprint.</p>
          <Rules items={[
            "Count = all items assigned in the sprint: Done + In Progress + To Do.",
            "Also counted: unfinished Jira items carried over from an earlier sprint, and ClickUp items shared with co-assignees.",
            "Not counted: epics, and items closed without work (Closed, Duplicate, Not a bug, Won't fix).",
            "In Review, Testing, QA, Blocked and On Hold count as In Progress.",
            "Ideal range = level × allocation on the project (for example Mid at 100% = 3–5 items). It is shown even when there are no items.",
            "Above the range = Overloaded · below = Underutilised · inside = Balanced.",
            "All Projects: the running sprint of every project, judged together.",
          ]} />
        </Scope>
      </div>
    )
  },
  {
    id: "team_workload",
    title: "Team Workload",
    description: (
      <div className="space-y-3">
        <p><strong>Meaning:</strong> Shows whether each member&apos;s work in the selected sprints is inside their ideal range.</p>
        <Scope label={DASHBOARD}>
          <Rules items={[
            "Sprints: the last 5 completed sprints by default, or the sprints/date range you pick.",
            "Tasks = all items assigned in these sprints (Done + In Progress + To Do), counted the same way as Workload on the Metrics page.",
            "Capacity per sprint = level weight × allocation % (Junior 0.7 · Mid 1.0 · Senior 1.3). Allocation below 10% counts as 10%.",
            "Ideal range per sprint = Min × capacity up to Max × capacity minus 1 item, both rounded up, then added over the sprints. With the defaults (Min 3, Max 6) a Mid at 100% has 3–5 items per sprint.",
            "Above the range = Overloaded · below = Underutilised · inside = Balanced.",
          ]} />
          <p>Level, allocation and settings are the ones in effect during each sprint. Weights and Min/Max come from Company Baseline. Never allocated to the project = counted at 100%. A month with no allocation after being on the project = the share left free by their other projects.</p>
          <p>Hover a status to see the member&apos;s tasks vs. ideal range and the allocation used; the warning icon shows allocation gaps.</p>
        </Scope>
      </div>
    )
  },
  {
    id: "what_dmt_means",
    title: "What DMT Means",
    description: (
      <div className="space-y-2">
        <p><strong>DMT</strong> stands for <strong>Done Means Tested</strong>.</p>
        <p>A work item only counts as truly &quot;Done&quot; when it meets the DMT checks: clear acceptance criteria, unit testing done, a linked pull request and a reviewer&apos;s DMT sign-off.</p>
      </div>
    )
  },
  {
    id: "dmt_rules",
    title: "DMT Compliance Rules",
    description: (
      <div className="space-y-2">
        <p>Checks get stricter as an item moves forward:</p>
        <Rules items={[
          <><strong>Backlog:</strong> no checks. Sub-tasks are never checked; DMT is tracked on their parent item.</>,
          <><strong>From To Do onwards:</strong> AC Quality must be filled in. On projects that do not allow AI, any AI use needs an approved AI Exception (and an AI Exception needs the AI use reported).</>,
          <><strong>In Review / Testing / QA / Done:</strong> also Unit Testing must be Done, and stories and bugs need a linked pull request and the reviewer&apos;s DMT sign-off.</>,
        ]} />
        <p>An item passes only when every check for its stage passes.</p>
      </div>
    )
  },
  {
    id: "dmt_compliance",
    title: "Overall Health (Project Compliance Rate)",
    description: (
      <div className="space-y-2">
        <p><strong>Meaning:</strong> The project&apos;s overall &quot;passing grade&quot;: the share of work items that pass all DMT checks.</p>
        <p><strong>How it is calculated:</strong> compliant items ÷ all items × 100 for the selected sprint (no sprint picked = each project&apos;s latest started sprint), counting top-level stories and tasks in any status (bugs, epics and sub-tasks not counted). Critical, Warnings and Compliant Items use the same items.</p>
      </div>
    )
  },
  {
    id: "critical_violations",
    title: "Critical / Blocking Violations",
    description: (
      <div className="space-y-2">
        <p><strong>Meaning:</strong> Failed DMT checks on items that are already <strong>Done</strong>, so the item was closed with requirements missing.</p>
        <p><strong>How it is counted:</strong> one per failed check, so one item missing two checks adds 2.</p>
      </div>
    )
  },
  {
    id: "warnings",
    title: "Warnings / Non-blocking Flags",
    description: (
      <div className="space-y-2">
        <p><strong>Meaning:</strong> Failed DMT checks on items still in <strong>To Do</strong> or <strong>In Progress</strong>, so there is still time to fix them.</p>
        <p><strong>How it is counted:</strong> one per failed check.</p>
      </div>
    )
  },
  {
    id: "compliant_items",
    title: "Compliant Items",
    description: (
      <div className="space-y-2">
        <p><strong>Meaning:</strong> Items that pass every DMT check, shown against the total number of items (the same items as Overall Health).</p>
      </div>
    )
  },
  {
    id: "active_violations",
    title: "Active Violations (Detailed Issue List)",
    description: (
      <div className="space-y-2">
        <p><strong>Meaning:</strong> The list of open failed checks: which item, who it is assigned to, which rule failed and what must be fixed (for example missing AC Quality, unit testing not done, no PR link, no DMT sign-off).</p>
      </div>
    )
  },
  {
    id: "dmt_standards_benchmark",
    title: "DMT Standards (Benchmark)",
    description: (
      <div className="space-y-3 text-sm">
        <p><strong>Meaning:</strong> Answers <em>&quot;Is this developer following DMT rules better or worse than the rest of the project?&quot;</em></p>
        <Scope label={METRICS}>
          <Rules items={[
            <><strong>Your Output:</strong> the developer&apos;s compliance % for the selected sprint (same as the DMT Compliance card).</>,
            <><strong>Project Average:</strong> the project&apos;s compliance % for the same sprint (compliant items ÷ all items).</>,
            "All Projects: average of your rates, against the average rate of all developers.",
          ]} />
          <p>Example: You = 12.5%, Project Average = 19.9% means the developer is below the project.</p>
        </Scope>
      </div>
    )
  },
  // AI GENERATED CODE END
  {
    id: "leaderboard",
    title: "Leaderboard (Gamification)",
    description: (
      <div className="space-y-4 text-sm">
        <div>
          <h4 className="font-bold text-accent">What it means</h4>
          <p className="mt-1">The Leaderboard helps motivate the team by giving awards and titles to the top performers each month based on their work, quality, reviews, and AI usage.</p>
        </div>

        <div>
          {/* AI GENERATED CODE START */}
          <p><strong>How it is calculated:</strong> Scores use the developers&apos; sprint results (the same numbers as the Metrics page) from sprints whose end date falls in the <strong>current calendar month</strong>. The past month section does the same for the previous month. Each award shows the top 10.</p>
          {/* AI GENERATED CODE END */}
        </div>

        <div>
          <h4 className="font-bold text-accent mb-2">Awards and Rules</h4>
          {/* AI GENERATED CODE START */}
          <ul className="space-y-2.5 sm:space-y-3">
            <li id="velocity_king" className="bg-muted/30 p-2.5 sm:p-3 rounded-lg sm:rounded-xl transition-all duration-500 border border-border break-words">
              <strong className="text-accent">Velocity King</strong>
              <p className="mt-1 text-primary">Most story points completed.</p>
              <p><strong>How it is calculated:</strong> story points completed by each developer in those sprints, added up (see Sprint Velocity, Metrics).</p>
            </li>
            <li id="quality_champion" className="bg-muted/30 p-2.5 sm:p-3 rounded-lg sm:rounded-xl transition-all duration-500 border border-border break-words">
              <strong className="text-accent">Quality Champion</strong>
              <p className="mt-1 text-primary">Highest DMT compliance.</p>
              <p><strong>How it is calculated:</strong> average of each developer&apos;s sprint compliance % (see DMT Compliance, Metrics). On a tie, the higher average code coverage wins.</p>
            </li>
            <li id="top_reviewer" className="bg-muted/30 p-2.5 sm:p-3 rounded-lg sm:rounded-xl transition-all duration-500 border border-border break-words">
              <strong className="text-accent">Top Reviewer</strong>
              <p className="mt-1 text-primary">Most pull requests reviewed.</p>
              <p><strong>How it is calculated:</strong> number of PR reviews each developer gave during those sprints, added up. Only real reviews count (an approval or a change request).</p>
            </li>
            <li id="throughput_champion" className="bg-muted/30 p-2.5 sm:p-3 rounded-lg sm:rounded-xl transition-all duration-500 border border-border break-words">
              <strong className="text-accent">Throughput Champion</strong>
              <p className="mt-1 text-primary">Most work items completed, regardless of size.</p>
              <p><strong>How it is calculated:</strong> number of items each developer completed in those sprints, added up (bugs not counted).</p>
            </li>
            <li id="coverage_champion" className="bg-muted/30 p-2.5 sm:p-3 rounded-lg sm:rounded-xl transition-all duration-500 border border-border break-words">
              <strong className="text-accent">Coverage Champion</strong>
              <p className="mt-1 text-primary">Highest average code coverage.</p>
              <p><strong>How it is calculated:</strong> average code coverage of each developer&apos;s items per sprint, then averaged over the sprints. Developers with no coverage data are left out.</p>
            </li>
            <li id="ai_specialist" className="bg-muted/30 p-2.5 sm:p-3 rounded-lg sm:rounded-xl transition-all duration-500 border border-border break-words">
              <strong className="text-accent">AI Specialist</strong>
              <p className="mt-1 text-primary">Highest self-reported AI usage.</p>
              <p><strong>How it is calculated:</strong> average of each developer&apos;s sprint AI Usage % (see AI Usage, Metrics).</p>
            </li>
            <li id="objective_ai_master" className="bg-muted/30 p-2.5 sm:p-3 rounded-lg sm:rounded-xl transition-all duration-500 border border-border break-words">
              <strong className="text-accent">Objective AI Master</strong>
              <p className="mt-1 text-primary">Highest AI share in submitted code, measured automatically.</p>
              <p><strong>How it is calculated:</strong> average of each developer&apos;s sprint Code AI % from their scanned pull requests (see Objective AI/Code AI Usage, Metrics).</p>
            </li>
            <li id="clean_coder" className="bg-muted/30 p-2.5 sm:p-3 rounded-lg sm:rounded-xl transition-all duration-500 border border-border break-words">
              <strong className="text-accent">Clean Coder</strong>
              <p className="mt-1 text-primary">Fewest bugs on their work. Lower is better.</p>
              <p><strong>How it is calculated:</strong> the developer&apos;s Bugs count (see Quality Gap / Bugs) added up over those sprints, among developers who completed at least one item. The lowest total wins.</p>
            </li>
          </ul>
          {/* AI GENERATED CODE END */}
        </div>
      </div>
    )
  }
];
