"""F1 도움말 markdown 뷰어 테스트 (HELP_SYSTEM_OVERHAUL_PLAN.md — H1..H6)."""

from pathlib import Path

import pytest

from gui.help_dialog import HelpDialog, resolve_help_dir, _title_from_md

REPO_HELP = Path(__file__).resolve().parents[1] / "docs" / "user" / "help"


class TestHelpDir:
    def test_dev_resolve_finds_repo_help(self):
        d = resolve_help_dir()
        assert d.is_dir()

    def test_help_files_exist(self):
        files = sorted(REPO_HELP.glob("*.md"))
        assert len(files) >= 18          # H1: 섹션 전부 (재구성 후 19개)
        assert files[0].name == "01-getting-started.md"
        assert files[-1].name == "24-faq.md"  # FAQ is last

    def test_all_sections_are_english(self):
        # 한글/영문 정리: 도움말 전체(19개) 영문 단일화
        for f in sorted(REPO_HELP.glob("*.md")):
            md = f.read_text(encoding="utf-8")
            assert not any("\uac00" <= ch <= "\ud7af" for ch in md), f.name

    def test_enrichment_section_dedicated_and_english(self):
        # 섹션 재구성: 신규 Enrichment는 독립 파일(06)로 분리 + 영문 유지
        md = (REPO_HELP / "06-go-enrichment-analysis.md").read_text(encoding="utf-8")
        assert md.startswith("# 6. GO/KEGG Enrichment Analysis")
        assert "Enrichment Analysis" in md
        assert not any("\uac00" <= ch <= "\ud7af" for ch in md)
        # GSEA Lite(A7 명칭 구분)는 통계 섹션에 유지
        st = (REPO_HELP / "08-statistical-analysis.md").read_text(encoding="utf-8")
        assert "Name distinction (A7)" in st


class TestTitleFromMd:
    def test_first_heading(self):
        assert _title_from_md("# 1. Getting Started\n\nbody", "x") == "1. Getting Started"

    def test_fallback(self):
        assert _title_from_md("body without heading", "slug") == "slug"


class TestHelpDialog:
    def test_construct_and_render(self, qtbot):
        dlg = HelpDialog(help_dir=REPO_HELP)
        qtbot.addWidget(dlg)
        assert dlg.toc_list.count() >= 18          # TOC 제목 수
        assert dlg.section_titles()[0].startswith("1.")
        assert dlg.current_section_title() == dlg.section_titles()[0]
        # H2: setMarkdown 렌더 — 비어있지 않은 문서
        doc = dlg.content_browser.document()
        assert doc.toPlainText().strip()

    def test_sections_render_html(self, qtbot):
        dlg = HelpDialog(help_dir=REPO_HELP)
        qtbot.addWidget(dlg)
        import re
        for i in range(dlg.toc_list.count()):
            dlg.toc_list.setCurrentRow(i)
            qtbot.wait(0)
            html = dlg.content_browser.toHtml()
            assert html and len(html) > 100

    def test_search_filter(self, qtbot):
        dlg = HelpDialog(help_dir=REPO_HELP)
        qtbot.addWidget(dlg)
        total = dlg.toc_list.count()
        dlg.search_edit.setText("GO/KEGG")
        qtbot.wait(0)
        visible = sum(1 for i in range(dlg.toc_list.count())
                      if not dlg.toc_list.item(i).isHidden())
        assert visible >= 1 and visible < total        # H3: 필터 동작

    def test_missing_dir_fallback(self, qtbot, tmp_path):
        dlg = HelpDialog(help_dir=tmp_path / "nope")
        qtbot.addWidget(dlg)
        assert dlg.toc_list.count() == 0                # H4: 크래시 없음
        assert dlg.content_browser.toPlainText()

    def test_f1_connections(self, qtbot):
        # main_window F1 → HelpDialog 진입점 (signature 유지)
        import inspect
        from gui.help_dialog import HelpDialog as HD
        sig = inspect.signature(HD.__init__)
        assert "parent" in sig.parameters

class TestHelpImages:
    def test_image_refs_resolve(self):
        """모든 markdown 이미지 참조가 실제 파일로 해석됨."""
        import re
        missing = []
        for f in sorted(REPO_HELP.glob("*.md")):
            md = f.read_text(encoding="utf-8")
            for m in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", md):
                ref = m.group(1)
                if ref.startswith("http"):
                    continue
                target = (REPO_HELP / ref).resolve()
                if not target.is_file():
                    missing.append(f"{f.name}: {ref}")
        assert not missing, missing

    def test_browser_renders_local_images(self, qtbot):
        """baseUrl 설정으로 로컬 이미지가 <img>로 렌더됨."""
        dlg = HelpDialog(help_dir=REPO_HELP)
        qtbot.addWidget(dlg)
        for i, t in enumerate(dlg.section_titles()):
            if t.startswith("5. GO/KEGG"):
                dlg.toc_list.setCurrentRow(i)
                break
        qtbot.wait(0)
        assert "<img" in dlg.content_browser.toHtml().lower()
        for i, t in enumerate(dlg.section_titles()):
            if t.startswith("6. GO/KEGG Enrichment"):
                dlg.toc_list.setCurrentRow(i)
                break
        qtbot.wait(0)
        assert "<img" in dlg.content_browser.toHtml().lower()

    def test_image_scale_from_name(self):
        from gui.help_dialog import image_scale
        assert image_scale(Path("a/shot@2x.png")) == 0.5
        assert image_scale(Path("shot@1.5x.png")) == pytest.approx(2 / 3)
        assert image_scale(Path("plain.png")) == 1.0

    def test_hidpi_images_show_at_logical_size_and_fit_the_view(self, qtbot, tmp_path):
        """@2x captures are shown at half their pixel size; wider ones fit the view."""
        from PyQt6.QtGui import QColor, QImage
        (tmp_path / "assets").mkdir()
        for name, w, h in (("shot@2x.png", 800, 120), ("plain.png", 400, 60),
                           ("huge.png", 3000, 300)):
            img = QImage(w, h, QImage.Format.Format_RGB32)
            img.fill(QColor("white"))
            img.save(str(tmp_path / "assets" / name))
        (tmp_path / "01-x.md").write_text(
            "# X\n\n![a](assets/shot@2x.png)\n\n![b](assets/plain.png)\n\n"
            "![c](assets/huge.png)\n", encoding="utf-8")
        dlg = HelpDialog(help_dir=tmp_path)
        qtbot.addWidget(dlg)
        dlg.resize(1000, 600)
        dlg.show()
        qtbot.waitExposed(dlg)
        dlg._fit_images()
        sizes = {n.rsplit("/", 1)[-1]: (w, h) for n, w, h in dlg.image_sizes()}
        assert sizes["shot@2x.png"] == pytest.approx((400, 60), abs=1)
        assert sizes["plain.png"] == pytest.approx((400, 60), abs=1)
        width, height = sizes["huge.png"]
        assert width <= dlg.content_browser.viewport().width()
        assert height == pytest.approx(width / 10, abs=1)

        dlg.resize(700, 600)                      # narrower window: refit
        qtbot.waitUntil(lambda: dlg._fitted_width == round(dlg._available_width()))
        sizes = {n.rsplit("/", 1)[-1]: (w, h) for n, w, h in dlg.image_sizes()}
        assert sizes["huge.png"][0] < width
        assert sizes["shot@2x.png"] == pytest.approx((400, 60), abs=1)


def test_text_below_an_image_is_drawn(qtbot):
    """Resizing the images used to leave the blocks after them with no height."""
    dlg = HelpDialog(help_dir=REPO_HELP)
    qtbot.addWidget(dlg)
    dlg.resize(1150, 1000)
    dlg.show()
    doc = dlg.content_browser.document()
    for i, title in enumerate(dlg.section_titles()):
        dlg.toc_list.setCurrentRow(i)
        qtbot.wait(1)
        block, hidden = doc.begin(), []
        while block.isValid():
            text = block.text().strip()
            if text and text != "\ufffc" and doc.documentLayout().blockBoundingRect(block).height() < 2:
                hidden.append(text[:40])
            block = block.next()
        assert not hidden, (title, hidden[:3])


class TestHelpStructure:
    def test_last_section_is_faq(self):
        files = sorted(REPO_HELP.glob("*.md"))
        assert files[-1].name == "24-faq.md"
        assert len(files) >= 27          # a floor: a new page must not break this
        assert (REPO_HELP / "19-command-line-interface.md").exists()
        assert (REPO_HELP / "01a-use-cases.md").exists()
        assert (REPO_HELP / "19a-ai-agent-mcp.md").exists()

    def test_second_level_numbering(self):
        """④ ## N.M 계층 넘버링: 각 파일의 ## 헤딩이 {N}.{k} 형식."""
        import re
        bad = []
        for f in sorted(REPO_HELP.glob("*.md")):
            t = f.read_text(encoding="utf-8")
            m = re.match(r"^#\s+(\d+)\.", t)
            if not m:
                continue
            n = int(m.group(1))
            for ln in t.splitlines():
                if ln.startswith("## ") and not re.match(rf"^## {n}\.\d+ ", ln):
                    bad.append(f"{f.name}: {ln}")
        assert not bad, bad

    def test_see_also_footer_present(self):
        for f in sorted(REPO_HELP.glob("*.md")):
            t = f.read_text(encoding="utf-8")
            assert "**See also**" in t, f.name                       # ③ 상호 링크
            assert ("(https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/"
                    "docs/user/user-guide.md)") in t, f.name
            assert "](../" not in t, f.name    # nothing outside docs/user/help (not bundled)
        faq = (REPO_HELP / "24-faq.md").read_text(encoding="utf-8")
        assert "See also" in faq and "24-faq.md)" not in faq         # 자기참조 없음

    def test_faq_links_referenced(self):
        # FAQ(20)를 참조하는 See also가 전 섹션에 존재
        for f in sorted(REPO_HELP.glob("*.md")):
            if f.name == "24-faq.md":
                continue
            assert "24-faq.md" in f.read_text(encoding="utf-8"), f.name


class TestHelpNavigation:
    def test_toc_page_lists_all_sections(self):
        """④ 01에 번호 기반 목차(섹션 1페이지) — 전부 파일명 링크."""
        md = (REPO_HELP / "01-getting-started.md").read_text(encoding="utf-8")
        assert "## 1.1 Table of Contents" in md
        for f in sorted(REPO_HELP.glob("*.md")):
            assert f"({f.name})" in md, f.name

    def test_see_also_anchor_links(self):
        # 앵커는 HelpDialog._slug_of()와 MkDocs(웹)의 슬러그 규칙이 일치해야 양쪽에서
        # 다 동작한다 — GitHub/MkDocs 식: 구두점 제거(구분자 없이), 공백만 하이픈.
        md5 = (REPO_HELP / "05-go-kegg-analysis.md").read_text(encoding="utf-8")
        assert "06-go-enrichment-analysis.md#63-engine-modes-summary" in md5
        md13 = (REPO_HELP / "13-atac-seq-analysis.md").read_text(encoding="utf-8")
        assert "14-multi-omics-integration.md" in md13

    def test_slug_of(self):
        from gui.help_dialog import HelpDialog
        assert HelpDialog._slug_of("5.1 Overview") == "51-overview"
        assert HelpDialog._slug_of("6.3 Engine modes (summary)") == "63-engine-modes-summary"
        # 하이픈이 있는 단어는 보존 — MkDocs가 실제로 빌드하는 id와 동일해야 함.
        assert (HelpDialog._slug_of("6.1 End-to-end workflow example (Acute 1D data)")
                == "61-end-to-end-workflow-example-acute-1d-data")

    def test_anchor_clicked_opens_md_and_selects_row(self, qtbot):
        from PyQt6.QtCore import QUrl
        dlg = HelpDialog(help_dir=REPO_HELP)
        qtbot.addWidget(dlg)
        url = QUrl.fromLocalFile(str((REPO_HELP / "06-go-enrichment-analysis.md").resolve()))
        url.setFragment("63-engine-modes-summary")
        dlg._on_anchor_clicked(url)
        qtbot.wait(0)
        row = dlg.toc_list.currentRow()
        assert "Engine modes" in dlg.content_browser.document().toPlainText()
        assert dlg.section_titles()[row].startswith("6. GO/KEGG Enrichment")

    def test_clicked_link_to_a_section_of_another_page(self, qtbot):
        # a click hands over the link as written: relative, with its #fragment
        from PyQt6.QtCore import QUrl
        dlg = HelpDialog(help_dir=REPO_HELP)
        qtbot.addWidget(dlg)
        dlg.show()
        dlg._on_anchor_clicked(QUrl("01a-use-cases.md#1a3-which-changes-hold-across-"
                                    "studies-and-species-meta-analysis"))
        qtbot.wait(0)
        assert dlg.section_titles()[dlg.toc_list.currentRow()].startswith("1a. Use Cases")
        assert dlg.content_browser.textCursor().block().text().startswith("1a.3 ")
        dlg._on_anchor_clicked(QUrl("#1a5-which-expression-changes-have-chromatin-support-rna-atac"))
        qtbot.wait(0)
        assert dlg.content_browser.textCursor().block().text().startswith("1a.5 ")

    def test_use_case_links_point_at_existing_headings(self):
        import re
        slugs = {f.name: {HelpDialog._slug_of(h) for h in
                          re.findall(r"^#+ (.+)$", f.read_text(encoding="utf-8"), re.M)}
                 for f in REPO_HELP.glob("*.md")}
        links = []
        for f in REPO_HELP.glob("*.md"):
            links += re.findall(r"\]\(([0-9][\w-]*\.md)#([\w-]+)\)", f.read_text(encoding="utf-8"))
        assert any(name == "01a-use-cases.md" for name, _ in links)
        assert [(n, a) for n, a in links if a not in slugs[n]] == []
