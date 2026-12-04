// 預覽頁的狀態目錄：列出 UI-5 要求的特殊狀態各在哪裡呈現，並附風格方向（UI-6）。
import { Link } from "react-router-dom";

import { PreviewFrame } from "./PreviewFrame";

const STATES: { name: string; where: string; to: string }[] = [
  { name: "首頁：系所目錄、發表評價與投稿成績的入口、分數說明", where: "首頁", to: "/preview/home" },
  { name: "QueryPending（系所目錄等待 M01）", where: "首頁「系所目錄」", to: "/preview/home?case=pending" },
  { name: "此評價由 AI 生成（BR-18）", where: "課程頁「站外文章」", to: "/preview/course?case=typical" },
  { name: "匿名、已刪除的使用者", where: "課程頁「評語」", to: "/preview/course?case=typical" },
  { name: "已停開", where: "課程頁「歷年成績分布」下方", to: "/preview/course?case=typical" },
  { name: "成績的部分等第或人數沒有提供（「—」）", where: "課程頁「歷年成績分布」", to: "/preview/course?case=typical" },
  { name: "原文連結失效", where: "課程頁「站外文章」", to: "/preview/course?case=typical" },
  { name: "近期未開課", where: "課程頁課名下方；搜尋結果", to: "/preview/course?case=sparse" },
  { name: "尚未產生摘要", where: "課程頁 AI 摘要帶", to: "/preview/course?case=sparse" },
  { name: "QueryPending（評價區塊等待 U04）", where: "課程頁「評語」「站外文章」", to: "/preview/course?case=sparse" },
  { name: "QueryPending（搜尋等待 U01）", where: "搜尋結果", to: "/preview/search?case=pending" },
  { name: "舊課名命中", where: "搜尋「資料庫」中的「巨量資料分析與應用」", to: "/preview/search?q=資料庫" },
  { name: "搜尋零結果", where: "搜尋結果", to: "/preview/search?q=量子烹飪" },
  { name: "沒有評價的課程", where: "搜尋「管理」", to: "/preview/search?q=管理" },
  { name: "極長課名、教師名與評價；極短評價；沒有成績與站外文章", where: "課程頁", to: "/preview/course?case=long" },
];

export function PreviewIndex() {
  return (
    <PreviewFrame>
      <div className="page preview-index">
        <h1 className="preview-index__title">帳冊・朱印米紙</h1>
        <p className="preview-index__lead">
          P7 定案風格的預覽頁：首頁、課程頁與搜尋結果。所有資料都是虛構的模擬資料；顏色、字級、間距都來自
          <span className="mono"> src/design/tokens.css</span>，P8 直接沿用。
        </p>

        <section className="preview-index__section" aria-labelledby="direction-title">
          <h2 id="direction-title" className="section-title">
            風格方向
          </h2>
          <dl className="direction">
            <div>
              <dt>使用情境</dt>
              <dd>選課前一晚，學生把幾門候選課開在分頁裡來回比較，想很快看出哪門課的負擔、給分與口碑。</dd>
            </div>
            <div>
              <dt>性格</dt>
              <dd>像記帳的、蓋過章的、有出處的：每個數字都有欄位，每則評語都標出來源。</dd>
            </div>
            <div>
              <dt>世界觀</dt>
              <dd>
                舊式帳冊與成績簿。米色紙張是底，墨色是字，朱紅只留給平均分數、4.3 以上的分數與「A 以上」；中性色都從同一個暖褐色系調出來。
              </dd>
            </div>
            <div>
              <dt>亮點</dt>
              <dd>課程頁上排的大字平均分數與附點的四項分數，以及只列數字、加上「A 以上」與「及格」的歷年成績。</dd>
            </div>
          </dl>
        </section>

        <section className="preview-index__section" aria-labelledby="states-title">
          <h2 id="states-title" className="section-title">
            特殊狀態在哪裡
          </h2>
          <table className="state-table">
            <thead>
              <tr>
                <th scope="col">狀態</th>
                <th scope="col">位置</th>
              </tr>
            </thead>
            <tbody>
              {STATES.map((s) => (
                <tr key={s.name}>
                  <th scope="row">
                    <Link to={s.to}>{s.name}</Link>
                  </th>
                  <td className="mute">{s.where}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
    </PreviewFrame>
  );
}
