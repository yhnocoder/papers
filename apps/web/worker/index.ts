import { dispatchHarvest } from "./harvest.ts";
import { serve } from "./site.ts";

export default {
  fetch: serve,
  async scheduled(_controller, env) {
    await dispatchHarvest(env.GITHUB_TOKEN);
  },
} satisfies ExportedHandler<Env>;
