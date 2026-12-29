import "@mantine/core/styles.css";
import "@mantine/notifications/styles.css";

import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Navigate } from "react-router";
import { RouterProvider } from "react-router/dom";
import { queryClient, session } from "./api";
import { LanguageProvider } from "./i18n";
import { AccountPage } from "./pages/accounts/AccountPage";
import { AccountsPage } from "./pages/accounts/AccountsPage";
import { LoginPage } from "./pages/LoginPage";
import { SignUpPage } from "./pages/SignUpPage";
import { DraftPage } from "./pages/uploads/DraftPage";
import { Protected, PublicOnly, SessionGate } from "./routes";
import { Shell } from "./Shell";

// One refresh decides whether a session survives from before the reload.
void session.restore();

const router = createBrowserRouter([
  {
    element: <SessionGate />,
    children: [
      {
        element: <PublicOnly />,
        children: [
          { path: "/login", element: <LoginPage /> },
          { path: "/register", element: <SignUpPage /> },
        ],
      },
      {
        // Every other route is protected and rendered inside the shell.
        element: <Protected />,
        children: [
          {
            element: <Shell />,
            children: [
              { index: true, element: <Navigate to="/accounts" replace /> },
              { path: "/accounts", element: <AccountsPage /> },
              { path: "/accounts/:accountId", element: <AccountPage /> },
              { path: "/uploads/:batchId", element: <DraftPage /> },
              { path: "*", element: <Navigate to="/" replace /> },
            ],
          },
        ],
      },
    ],
  },
]);

const root = document.getElementById("root");
if (root === null) {
  throw new Error("index.html has no #root element");
}

createRoot(root).render(
  <StrictMode>
    <MantineProvider>
      <LanguageProvider>
        <Notifications />
        <QueryClientProvider client={queryClient}>
          <RouterProvider router={router} />
        </QueryClientProvider>
      </LanguageProvider>
    </MantineProvider>
  </StrictMode>,
);
