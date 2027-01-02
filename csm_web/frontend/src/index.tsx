// Disable order warnings for style imports in this file
/* eslint import/order: ["error", {"warnOnUnassignedImports": false}] */

// Global styles (imported before any components to allow for overrides)
import "./css/base/styles.scss";
import "./css/fontawesome-styles.scss";

import React from "react";
import { createBrowserRouter, RouterProvider } from "react-router-dom";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { ReactQueryDevtools } from "@tanstack/react-query-devtools";
import App from "./components/App";

// react-query setup
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // 5 minute stale time
      staleTime: 1000 * 60 * 5
    }
  }
});

// a data router, which useBlocker needs; the routes themselves are in App
const router = createBrowserRouter([{ path: "*", element: <App /> }]);

const root = createRoot(document.getElementById("app") as HTMLElement);
root.render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
      <ReactQueryDevtools />
    </QueryClientProvider>
  </React.StrictMode>
);
