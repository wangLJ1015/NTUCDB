/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** real（預設）連到 /api 的後端；mock 使用前端內建的模擬後端（pages.md 4.1，P9 起預設關閉） */
  readonly VITE_API_MODE?: string;
  /** 與後端共用的目前學期設定（.env 的 CURRENT_ACADEMIC_YEAR、CURRENT_TERM） */
  readonly CURRENT_ACADEMIC_YEAR?: string;
  readonly CURRENT_TERM?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
