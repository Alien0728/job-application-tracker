import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';

// 构建结果放到仓库根目录的 static/，由 server.py 直接提供；文件名固定（不带 hash），
// 这样提交进仓库的构建结果 diff 稳定，CI 也能检查它和源码是否一致。
export default defineConfig(({ mode }) => ({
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
    // npm run dev：页面在 5173，接口转给本机的 server.py（它只认 127.0.0.1 的 Host，所以要 changeOrigin）。
    // 默认是 8765；想连别的端口（比如用测试数据库另开的服务）就设 JOB_TRACKER_API=http://127.0.0.1:端口
    proxy: { '/api': { target: loadEnv(mode, '.', 'JOB_TRACKER_').JOB_TRACKER_API || 'http://127.0.0.1:8765', changeOrigin: true } },
  },
}));
