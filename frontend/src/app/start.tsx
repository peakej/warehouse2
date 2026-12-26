import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";

import { router } from "@/app/router";
import { ThemeProvider } from "@/app/theme-provider";
import { ToastProvider } from "@/components/ui/toast";
import { auth } from "@/features/auth";
import { setMfaRequiredHandler } from "@/lib/api/client";

setMfaRequiredHandler(async () => {
  await router.invalidate();
  const session = await auth.getSession();
  if (session?.status === "mfa_required") {
    await router.navigate({ to: "/mfa", replace: true });
  }
});

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
      refetchOnWindowFocus: false,
    },
  },
});

/** Draws the application. Import this file only after the labels have loaded. */
export function start(rootElement: HTMLElement) {
  createRoot(rootElement).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <ToastProvider>
            <RouterProvider router={router} />
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
}
