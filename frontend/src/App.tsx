import { Route, Routes } from "react-router-dom";

import { HealthPage } from "./pages/HealthPage";

export function App() {
  return (
    <Routes>
      <Route path="/" element={<HealthPage />} />
      <Route path="*" element={<p>找不到頁面</p>} />
    </Routes>
  );
}
