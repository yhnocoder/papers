import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { afterEach, test } from "node:test";
import worker from "../worker/index.ts";

const originalFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = originalFetch;
});

function answerWith(response: Response): Request[] {
  const requests: Request[] = [];
  globalThis.fetch = async (input, init) => {
    requests.push(new Request(input, init));
    return response;
  };
  return requests;
}

async function runCron(): Promise<void> {
  const controller = { cron: "30 6 * * *", scheduledTime: Date.now(), noRetry() {} };
  await worker.scheduled(controller as unknown as ScheduledController, {
    GITHUB_TOKEN: "github_pat_example",
  } as Env);
}

test("the cron asks GitHub to dispatch the catalog harvest workflow on main", async () => {
  const requests = answerWith(
    Response.json({
      workflow_run_id: 1,
      run_url: "https://api.github.com/repos/yhnocoder/papers/actions/runs/1",
      html_url: "https://github.com/yhnocoder/papers/actions/runs/1",
    }),
  );

  await runCron();

  assert.equal(requests.length, 1);
  const [request] = requests;
  assert.equal(request.method, "POST");
  assert.equal(
    request.url,
    "https://api.github.com/repos/yhnocoder/papers/actions/workflows/catalog-harvest.yml/dispatches",
  );
  assert.equal(request.headers.get("authorization"), "Bearer github_pat_example");
  assert.equal(request.headers.get("accept"), "application/vnd.github+json");
  assert.equal(request.headers.get("x-github-api-version"), "2026-03-10");
  assert.ok(request.headers.get("user-agent"));
  assert.deepEqual(await request.json(), { ref: "main" });
});

test("the cron fails when GitHub refuses the dispatch", async () => {
  answerWith(
    Response.json(
      {
        message: "Resource not accessible by personal access token",
        documentation_url:
          "https://docs.github.com/rest/actions/workflows#create-a-workflow-dispatch-event",
        status: "403",
      },
      { status: 403 },
    ),
  );

  await assert.rejects(runCron(), /403/);
});

test("the dispatched workflow exists and can be started by hand", async () => {
  const workflow = await readFile(
    join(import.meta.dirname, "../../../.github/workflows/catalog-harvest.yml"),
    "utf8",
  );
  assert.match(workflow, /^\s+workflow_dispatch:/m);
});
