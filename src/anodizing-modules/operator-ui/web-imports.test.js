import { readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { rollup } from 'rollup';
import { it } from 'vitest';

it('links every ES module import in the AGV web assets', async () => {
  const input = ['web', 'agv_assets'].flatMap(dir => {
    const root = new URL('../app/anodizing_web/' + dir + '/', import.meta.url);
    return readdirSync(root, { recursive: true })
      .filter(name => /\.(js|mjs)$/.test(name))
      .map(name => fileURLToPath(new URL(name, root)));
  });
  const bundle = await rollup({
    input, treeshake: false,
    onwarn(warning, handle) {
      if (['UNRESOLVED_IMPORT', 'NON_EXISTENT_EXPORT'].includes(warning.code)) {
        throw new Error(warning.message);
      }
      handle(warning);
    },
  });
  await bundle.close();
});
