import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router-dom";

import { createQueryClient } from "./api/queryClient";
import { router } from "./router";
import "./design/tokens.css";
import "./design/base.css";
import "./components/components.css";
import "./styles/layout.css";
import "./styles/pages.css";

const queryClient = createQueryClient();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
