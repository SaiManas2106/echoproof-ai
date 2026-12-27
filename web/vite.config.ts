import { defineConfig } from "vite";

export default defineConfig({
  base: "./",
  build: {
    emptyOutDir: false,
    cssCodeSplit: false,
    modulePreload: false,
    rollupOptions: {
      input: "lab.html",
      output: {
        manualChunks(id) {
          if (id.includes("/src/samples/")) return "examples";
        },
      },
    },
  },
});
