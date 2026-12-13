import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const backendTarget = process.env.VITE_BACKEND_PROXY_TARGET || "http://127.0.0.1:5000";

function attachProxyErrorHandler(proxy) {
  proxy.on("error", (_err, _req, res) => {
    if (res && !res.headersSent && typeof res.writeHead === "function") {
      res.writeHead(502, { "Content-Type": "application/json" });
      res.end(
        JSON.stringify({
          error: "Unable to connect to SMARTCARE server.",
          error_code: "BACKEND_UNREACHABLE",
        })
      );
    }
  });
}

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    proxy: {
      "/api": {
        target: backendTarget,
        changeOrigin: true,
        secure: false,
        configure: attachProxyErrorHandler,
      },
      "/socket.io": {
        target: backendTarget,
        // Keep the real host: the server accepts live connections only from its own address or CORS_ORIGINS.
        changeOrigin: false,
        ws: true,
        configure: attachProxyErrorHandler,
      },
    },
  },
});
