import { describe, it, expect, beforeAll, afterEach, afterAll } from "vitest";
import { setupServer } from "msw/node";
import { http, HttpResponse } from "msw";
import { developers } from "../index";

const server = setupServer();

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe("developers.getEffort", () => {
  it("requests All Projects effort without project_id or sprint params when projectId is null", async () => {
    let capturedUrl = "";
    server.use(
      http.get("*/developers/:id/effort/", ({ request }) => {
        capturedUrl = request.url;
        return HttpResponse.json({
          planned_hours: 40,
          actual_hours: 36,
          variance_percent: -10,
          tasks_missing_hours: 0,
          tasks: [],
        });
      }),
    );

    const res = await developers.getEffort("dev@example.com", null, undefined);
    const parsed = new URL(capturedUrl);

    expect(parsed.pathname).toContain("/developers/dev@example.com/effort/");
    expect(parsed.searchParams.has("project_id")).toBe(false);
    expect(parsed.searchParams.has("sprint_ids")).toBe(false);
    expect(parsed.searchParams.has("sprint_id")).toBe(false);
    expect(res.actual_hours).toBe(36);
  });

  it("passes sprint_ids=all when All Sprints is selected for a project", async () => {
    let capturedParams: Record<string, string> = {};
    server.use(
      http.get("*/developers/:id/effort/", ({ request }) => {
        capturedParams = Object.fromEntries(new URL(request.url).searchParams);
        return HttpResponse.json({
          planned_hours: 20,
          actual_hours: 22,
          variance_percent: 10,
          tasks_missing_hours: 1,
          tasks: [],
        });
      }),
    );

    await developers.getEffort("dev@example.com", "5", "all");

    expect(capturedParams).toEqual({
      project_id: "5",
      sprint_ids: "all",
    });
  });

  it("passes comma-separated sprint_ids for single or multiple selected sprints", async () => {
    const capturedCalls: Array<Record<string, string>> = [];
    server.use(
      http.get("*/developers/:id/effort/", ({ request }) => {
        capturedCalls.push(Object.fromEntries(new URL(request.url).searchParams));
        return HttpResponse.json({
          planned_hours: 16,
          actual_hours: 16,
          variance_percent: 0,
          tasks_missing_hours: 0,
          tasks: [],
        });
      }),
    );

    await developers.getEffort("dev@example.com", "5", [34]);
    await developers.getEffort("dev@example.com", "5", [34, 35]);

    expect(capturedCalls).toEqual([
      { project_id: "5", sprint_ids: "34" },
      { project_id: "5", sprint_ids: "34,35" },
    ]);
  });

  it("passes sprint_id when called with a scalar sprint ID", async () => {
    let capturedParams: Record<string, string> = {};
    server.use(
      http.get("*/developers/:id/effort/", ({ request }) => {
        capturedParams = Object.fromEntries(new URL(request.url).searchParams);
        return HttpResponse.json({
          planned_hours: 8,
          actual_hours: 8,
          variance_percent: 0,
          tasks_missing_hours: 0,
          tasks: [],
        });
      }),
    );

    await developers.getEffort("dev@example.com", 5, 34);

    expect(capturedParams).toEqual({
      project_id: "5",
      sprint_id: "34",
    });
  });
});
