import sceneBundle from '../../../calibration/src/anodizing-modules/operator-ui/sceneBundle.js';
import sourceStamp from '../../../calibration/src/anodizing-modules/operator-ui/sourceStamp.js';
import { writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import tailwindcss from '@tailwindcss/vite';
import vue from '@vitejs/plugin-vue';
import { defineConfig } from 'vite';

const root = fileURLToPath(new URL('../../../', import.meta.url));
const output = fileURLToPath(new URL('../app/anodizing_web/operator_dist/', import.meta.url));
export default defineConfig({
  base: '/dev/',
  resolve: {
    alias: { '@station': fileURLToPath(new URL('../../../calibration/src/anodizing-modules/operator-ui', import.meta.url)) },
    dedupe: ['vue', 'openvue', '@openvue/core'],
  },
  plugins: [
    sceneBundle,
    vue(),
    tailwindcss(),
    sourceStamp(root, output),
    {
      name: 'operator-asset-allowlist',
      writeBundle(_options, bundle) {
        const assets = Object.keys(bundle).filter(name => name.startsWith('assets/')).sort();
        writeFileSync(output + 'asset-allowlist.json', JSON.stringify(assets, null, 2) + '\n');
      },
    },
  ],
  test: { setupFiles: ['./test-setup.js'], testTimeout: 20000 },
  build: {
    outDir: output,
    emptyOutDir: true,
    assetsInlineLimit: 0,
    // Shared editor chunks must have separate URLs in the console and Calibration.
    rollupOptions: { output: { chunkFileNames: 'assets/console-[name]-[hash].js' } },
  },
});
