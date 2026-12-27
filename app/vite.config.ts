import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
// Rust's errors stay on the screen, and Rust's own build folder isn't watched.
export default defineConfig({ plugins: [react()], clearScreen: false, server: { watch: { ignored: ["**/src-tauri/**"] } } });
