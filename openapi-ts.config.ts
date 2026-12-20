import { defineConfig } from "@hey-api/openapi-ts";

export default defineConfig({
  input: "build/openapi/openapi.yaml",
  output: "frontend/generated",
  plugins: ["@hey-api/client-fetch", "@hey-api/typescript", "@hey-api/sdk"],
});
