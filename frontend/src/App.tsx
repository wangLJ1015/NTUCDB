import { Route, Routes } from "react-router-dom";

import { HealthPage } from "./pages/HealthPage";
import { CoursePreview } from "./pages/preview/CoursePreview";
import { HomePreview } from "./pages/preview/HomePreview";
import { PreviewIndex } from "./pages/preview/PreviewIndex";
import { SearchPreview } from "./pages/preview/SearchPreview";

export function App() {
  return (
    <Routes>
      <Route path="/" element={<HealthPage />} />
      {/* P7 風格預覽頁（模擬資料）；P8 實作正式頁面時沿用同一組 token 與元件 */}
      <Route path="/preview" element={<PreviewIndex />} />
      <Route path="/preview/home" element={<HomePreview />} />
      <Route path="/preview/course" element={<CoursePreview />} />
      <Route path="/preview/search" element={<SearchPreview />} />
      <Route path="*" element={<p>找不到頁面</p>} />
    </Routes>
  );
}
