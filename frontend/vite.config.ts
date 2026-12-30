import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'path'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': resolve(__dirname, 'src'),
    },
  },
  optimizeDeps: {
    exclude: ['pdfjs-dist'],
  },
  build: {
    rollupOptions: {
      output: {
        // 大依赖单独分包：框架层与重渲染库分离，充分利用浏览器缓存
        manualChunks: {
          vendor: ['vue', 'vue-router', 'pinia', 'axios'],
          katex: ['katex'],
          highlight: ['highlight.js'],
          markdown: ['marked'],
        },
      },
    },
    // monaco/mermaid 已是动态 import，会自动拆为异步 chunk
    chunkSizeWarningLimit: 1500,
  },
  server: {
    port: 5000,
    proxy: {
      '/api': {
        target: 'http://localhost:8200',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://localhost:8200',
        ws: true,
      },
    },
  },
})
