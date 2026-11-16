"""台大課程網結果頁與 PTT 頁面的解析（以結構相同的小段 HTML 測試，不連網）。"""

from datetime import UTC, datetime

from etl.nol import group_offerings, parse_departments, parse_rows, parse_schedule, total_count
from etl.ptt import ListItem, parse_article, parse_index


def nol_row(serial, audience, dpt, code, cls, name, credits, ident, teacher_html, time_html):
    return (
        f'<tr align="center"><TD>{serial}</TD><TD>{audience}</TD><TD>{code}</TD><TD>{cls}</TD>'
        f'<TD>&nbsp;<A TARGET="_blank" HREF="print_table.php?course_id={ident}&class={cls}'
        f'&dpt_code={dpt}&ser_no={serial}&semester=115-1&lang=CH">{name}</A></TD> <td></td>'
        f"<TD>{credits}</TD><TD>{ident}</TD><TD>半年</TD><TD>必修</TD><TD>{teacher_html}</TD>"
        f"<TD>3</TD><TD>{time_html}</TD><TD>90</TD><TD>限制</TD><TD>備註</TD><TD>&nbsp;</td>"
        "<td> </td></tr>"
    )


TEACHER = '<A TARGET="_new" HREF="teacher.php?op=s2&td=201249">郭孝豪</A>'
TIME = (
    '二6,7<a href=http://map.ntu.edu.tw/x target=_new >(新204)</a><a><IMG SRC="b.png"> </a>'
    "四6,7,10<a href=http://map.ntu.edu.tw/x target=_new >(新204)</a>"
)
PAGE = (
    '<td>共查詢到<font color="#CC0033"> <b>3</b> </font>筆課程：</td><table>'
    '<tr bgcolor="#DDEDFF" align="center"><td>流水號</td><td>授課對象</td></tr>'
    + nol_row("17392", "數學系", "2010", "MATH1211", "&nbsp;", "微積分一", "5.0", "201 49570",
              TEACHER, TIME)
    + nol_row("17392", "物理系", "2020", "MATH1211", "&nbsp;", "微積分一", "5.0", "201 49570",
              TEACHER, TIME)
    + nol_row("&nbsp;", "生技系", "B020", "Common1011", "&nbsp;", "國文領域", "3.0",
              "000 10110", "&nbsp;", "&nbsp;")
    + "</table>"
)  # fmt: skip


def test_nol_rows_are_parsed() -> None:
    assert total_count(PAGE) == 3
    rows = parse_rows(PAGE, "115-1")
    assert len(rows) == 3
    first = rows[0]
    assert first.serial_no == "17392"
    assert first.course_code == "MATH1211"
    assert first.class_code == ""
    assert first.course_name == "微積分一"
    assert first.credits_text == "5.0"
    assert first.course_identifier == "201 49570"
    assert first.audience_dept_code == "2010"
    assert [(t.source_id, t.name) for t in first.teachers] == [("201249", "郭孝豪")]
    assert first.schedule_text == "二6,7 四6,7,10"
    assert first.location_text == "新204"


def test_rows_of_the_same_offering_are_merged_and_rows_without_serial_are_dropped() -> None:
    offerings = group_offerings(parse_rows(PAGE, "115-1"))
    assert len(offerings) == 1
    assert offerings[0].audience_dept_codes == ["2010", "2020"]
    assert (offerings[0].academic_year, offerings[0].term) == (115, 1)


def test_schedule_with_weeks_and_several_rooms() -> None:
    cell = (
        "第1,2,3,4,5,6,7,8                             週<br>一10<a>(普102)</a>"
        "三6,7<a>(普102)</a>五6,7<a>(新102)</a>"
    )
    assert parse_schedule(cell) == ("第1,2,3,4,5,6,7,8週 一10 三6,7 五6,7", "普102、新102")
    assert parse_schedule("&nbsp;") == ("", "")


def test_department_options() -> None:
    page = (
        '<option value="0">全部</option><option value="2000">2000 理學院     </option>'
        '<option value="2010">2010 數學系      </option>'
        '<option value="10A0">10A0 文學院院學士學位</option>'
    )
    assert parse_departments(page) == {
        "2000": "理學院",
        "2010": "數學系",
        "10A0": "文學院院學士學位",
    }


PTT_INDEX = """
<div class="btn-group btn-group-paging">
<a class="btn wide" href="/bbs/NTUcourse/index1401.html">&lsaquo; 上頁</a></div>
<div class="r-ent"><div class="title">
<a href="/bbs/NTUcourse/M.1783760423.A.F3A.html">[評價] 114-2 郭昱瑩 社會科學研究方法</a>
</div></div>
<div class="r-ent"><div class="title">(本文已被刪除) [someone]</div></div>
"""

PTT_ARTICLE = """
<div id="main-content" class="bbs-screen bbs-content"><div class="article-metaline">
<span class="article-meta-tag">作者</span><span class="article-meta-value">abc (A)</span></div>
<div class="article-metaline"><span class="article-meta-tag">標題</span>
<span class="article-meta-value">[評價] 114-2 郭昱瑩 社會科學研究方法</span></div>
      哪一學年度修課：

        114-2

      ψ 授課教師 (若為多人合授請寫開課教師，以方便收錄)

        郭昱瑩
--
※ 發信站: 批踢踢實業坊(ptt.cc), 來自: 1.2.3.4
<div class="push"><span class="push-tag">推 </span><span>xyz</span></div>
</div>
<div id="article-polling" data-pollurl="x"></div>
"""


def test_ptt_index_and_article() -> None:
    items, prev = parse_index(PTT_INDEX)
    assert prev == 1401
    assert len(items) == 1
    item = items[0]
    assert item.url == "https://www.ptt.cc/bbs/NTUcourse/M.1783760423.A.F3A.html"
    assert item.title == "[評價] 114-2 郭昱瑩 社會科學研究方法"
    assert item.posted_at == datetime.fromtimestamp(1783760423, UTC)

    article = parse_article(PTT_ARTICLE, item)
    assert article.title == "[評價] 114-2 郭昱瑩 社會科學研究方法"
    assert "114-2" in article.body
    assert "發信站" not in article.body
    assert "xyz" not in article.body  # 推文不算內文


def test_article_title_falls_back_to_the_list_item() -> None:
    item = ListItem(
        "https://www.ptt.cc/bbs/NTUcourse/M.1.A.AAA.html", "列表標題", datetime.now(UTC)
    )
    assert parse_article("<html>沒有 main-content</html>", item).title == "列表標題"


def test_program_options_without_a_space() -> None:
    """「各學程」頁的選項：代碼與名稱之間沒有空白，名稱在下一行。"""
    page = (
        '<option value="P010" selected>\n      P010中等學校教育學程          </option>\n'
        '<option value="P370" >\n      P370創意創業學程     </option>'
    )
    assert parse_departments(page) == {"P010": "中等學校教育學程", "P370": "創意創業學程"}


def test_several_teachers_in_one_cell_and_across_rows() -> None:
    """班次授課教師是多對多：同一格的多位教師、同一班次不同列的教師都保留。

    課程網的結果頁目前每列只列一位主授教師（合授教師只寫在備註），見 data_provenance.md
    的已知限制；這個測試確保結果頁若列出多位，解析與合併不會漏掉。
    """
    from etl.nol import NolRow, Teacher, parse_teachers

    cell = (
        '<A HREF="teacher.php?op=s2&td=201249">郭孝豪</A>、'
        '<A HREF="teacher.php?op=s2&td=201250">李四</A>'
    )
    assert parse_teachers(cell) == [Teacher("201249", "郭孝豪"), Teacher("201250", "李四")]
    assert parse_teachers("王五、趙六") == [Teacher(None, "王五"), Teacher(None, "趙六")]

    def row(teacher: Teacher, audience: str) -> NolRow:
        return NolRow("115-1", "10001", audience, None, "MATH1211", "", "微積分一", "3.0",
                      "201 49570", [teacher], "二6,7", "新204")  # fmt: skip

    [merged] = group_offerings(
        [row(Teacher("201249", "郭孝豪"), "數學系"), row(Teacher("201250", "李四"), "物理系")]
    )
    assert merged.teachers == [Teacher("201249", "郭孝豪"), Teacher("201250", "李四")]
