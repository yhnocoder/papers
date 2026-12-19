import { dispatchHarvest } from "./harvest.ts";

export default {
  async scheduled(_controller, env) {
    await dispatchHarvest(env.GITHUB_TOKEN);
  },
} satisfies ExportedHandler<Env>;
