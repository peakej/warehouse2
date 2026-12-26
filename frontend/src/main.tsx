import { loadLabels, savedLanguage } from "@/lib/labels";
import "./styles/globals.css";

const rootElement = document.getElementById("root");

if (!rootElement) {
  throw new Error("Root element not found");
}

// Labels load first and the application second, because many screens read
// their labels as soon as they are imported.
await loadLabels(savedLanguage());
const { start } = await import("@/app/start");
start(rootElement);
