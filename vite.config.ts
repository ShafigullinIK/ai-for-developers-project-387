import { defineConfig } from "vite";

export default defineConfig({
  build: {
    outDir: "build/static/frontend",
    rolldownOptions: {
      input: {
        app: "frontend/main.ts",
        "upcoming-bookings": "frontend/upcoming-bookings.ts",
        "new-call-type": "frontend/new-call-type.ts",
      },
      output: { entryFileNames: "[name].js" },
    },
  },
});
