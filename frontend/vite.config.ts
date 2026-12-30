import { fileURLToPath, URL } from 'node:url'
import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import AutoImport from 'unplugin-auto-import/vite'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'
import { createMockApiPlugin } from './mock/viteMockPlugin'

export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const apiTarget = env.VITE_API_TARGET || env.API_TARGET || 'http://127.0.0.1:5555'
  const useMock = command === 'serve' && (mode === 'mock' || env.VITE_USE_MOCK === 'true')

  const targetOrigin = (() => {
    try {
      return new URL(apiTarget).origin
    } catch {
      return 'http://127.0.0.1:5555'
    }
  })()

  return {
    plugins: [
      vue(),
      AutoImport({
        resolvers: [ElementPlusResolver()],
        dts: 'src/auto-imports.d.ts',
      }),
      Components({
        resolvers: [ElementPlusResolver()],
        dts: 'src/components.d.ts',
      }),
      ...(useMock ? [createMockApiPlugin()] : []),
    ],
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },
    server: {
      host: '0.0.0.0',
      port: 5173,
      proxy: useMock
        ? undefined
        : {
            '/api': {
              target: apiTarget,
              changeOrigin: true,
              configure: (proxy) => {
                proxy.on('proxyReq', (proxyReq) => {
                  if (proxyReq.getHeader('origin')) {
                    proxyReq.setHeader('origin', targetOrigin)
                  }
                })
              },
            },
          },
    },
    build: {
      outDir: 'dist',
      emptyOutDir: true,
    },
  }
})
