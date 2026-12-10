import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// 构建结果放到仓库根目录的 static/，由 server.py 直接提供；文件名固定（不带 hash），
// 这样提交进仓库的构建结果 diff 稳定，CI 也能检查它和源码是否一致。
export default defineConfig({
  plugins: [react()],
  base: '/',
  build: {
    outDir: '../static',
    emptyOutDir: true,
    assetsDir: 'assets',
    rollupOptions: {
      output: {
        entryFileNames: 'assets/app.js',
        chunkFileNames: 'assets/[name].js',
        assetFileNames: 'assets/[name][extname]',
      },
    },
  },
  server: {
    // npm run dev：页面在 5173，接口转给本机的 server.py（它只认 127.0.0.1 的 Host，所以要 changeOrigin）
    proxy: { '/api': { target: 'http://127.0.0.1:8765', changeOrigin: true } },
  },
});
