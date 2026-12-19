export const harvestWorkflowDispatchUrl =
  "https://api.github.com/repos/yhnocoder/papers/actions/workflows/catalog-harvest.yml/dispatches";

export async function dispatchHarvest(token: string): Promise<void> {
  const response = await fetch(harvestWorkflowDispatchUrl, {
    method: "POST",
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      "User-Agent": "papers-harvest-trigger",
      "X-GitHub-Api-Version": "2026-03-10",
    },
    body: JSON.stringify({ ref: "main" }),
  });
  if (!response.ok) {
    throw new Error(
      `GitHub refused to start the catalog harvest: ${response.status} ${await response.text()}`,
    );
  }
}
