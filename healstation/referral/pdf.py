"""Draw a referral slip (CASE-03) as an A4 PDF.

Fonts are bundled (Noto Sans and Noto Sans Devanagari, SIL Open Font License, ``healstation/assets/fonts``) and
embedded in the file, so the slip prints the same on any machine without internet. Devanagari is shaped with
HarfBuzz so conjuncts such as श्व, क्ष and ज्ञ are drawn correctly.

This module only writes PDFs; the server never opens one that a user supplied here (PDF-01 covers reading).
"""

from __future__ import annotations

import io
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import Align, TableCellFillMode, XPos, YPos

from healstation.referral.content import Slip
from healstation.referral.strings import both, words

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
MARGIN = 15
IMAGE_SIZE = 50.0  # mm, square
BANNER = {
    # fill, text — chosen for contrast; the words carry the meaning, never the colour alone
    "high": ((176, 0, 32), (255, 255, 255)),
    "medium": ((255, 193, 7), (0, 0, 0)),
    "low": ((46, 125, 50), (255, 255, 255)),
}
GREY = (80, 80, 80)


class _Slip(FPDF):
    def __init__(self, slip: Slip, total_pages: str = "?"):
        super().__init__(format="A4")
        self.slip = slip
        self.total_pages = total_pages
        self.text = words(slip.language)
        self.set_margins(MARGIN, MARGIN, MARGIN)
        self.set_auto_page_break(True, margin=20)
        for family, regular, bold in (
            ("Lat", "NotoSans-Regular.ttf", "NotoSans-Bold.ttf"),
            ("Dev", "NotoSansDevanagari-Regular.ttf", "NotoSansDevanagari-Bold.ttf"),
        ):
            self.add_font(family, "", str(FONTS / regular))
            self.add_font(family, "B", str(FONTS / bold))
        self.set_text_shaping(True)
        # The worker's own script first; the other covers Latin letters in Hindi text and the reverse.
        self.base, other = ("Lat", "Dev") if slip.language == "en" else ("Dev", "Lat")
        self.set_fallback_fonts([other])
        self.set_title(f"{self.text['title']} {slip.pseudonym}")
        self.set_author("HealStation AI")
        self.set_creator("HealStation AI")
        self.set_subject("Referral slip")
        self.set_font(self.base, "", 10)

    # ── building blocks ────────────────────────────────────────────────────────────────────────────────────────

    def font(self, style: str = "", size: float = 10, colour: tuple[int, int, int] = (0, 0, 0)) -> None:
        self.set_font(self.base, style, size)
        self.set_text_color(*colour)

    def line_of(self, text: str, *, style: str = "", size: float = 10, height: float = 5.5, colour=(0, 0, 0)) -> None:
        self.font(style, size, colour)
        self.multi_cell(0, height, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def heading(self, key: str) -> None:
        self.ln(3)
        self.font("B", 11)
        self.cell(0, 6, both(key, self.slip.language), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(150, 150, 150)
        self.line(self.get_x(), self.get_y(), self.w - MARGIN, self.get_y())
        self.ln(1.5)

    def blank_line(self, label: str, value: str | None) -> None:
        """``label: value`` or, with no value, a line to write on."""
        self.font("B", 9.5)
        if label:
            self.cell(self.get_string_width(label) + 4, 7, label)
        self.font("", 10)
        if value:
            self.cell(0, 7, value, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            return
        y = self.get_y() + 6
        self.set_draw_color(120, 120, 120)
        self.line(self.get_x(), y, self.w - MARGIN, y)
        self.ln(7)

    def footer(self) -> None:
        self.set_y(-14)
        self.font("", 7, GREY)
        page = self.text["page"].format(n=self.page_no(), total=self.total_pages)
        self.cell(self.w - 2 * MARGIN - 30, 4, self.slip.footer)
        self.cell(30, 4, page, align=Align.R)

    # ── sections ───────────────────────────────────────────────────────────────────────────────────────────────

    def header(self) -> None:
        if self.page_no() > 1:
            return
        self.font("B", 18)
        self.cell(0, 9, both("title", self.slip.language), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.font("", 8, GREY)
        self.cell(0, 5, self.text["product"], new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(2)

    def banner(self) -> None:
        fill, ink = BANNER[self.slip.urgency]
        label = f"{both('urgency', self.slip.language)}: {self.text['urgency_' + self.slip.urgency]}"
        self.set_fill_color(*fill)
        self.font("B", 14, ink)
        self.multi_cell(0, 9, label, fill=True, align=Align.C, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if self.slip.urgency == "high":
            self.font("B", 11, ink)
            self.multi_cell(0, 7, self.text["call_108"], fill=True, align=Align.C, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_fill_color(255, 255, 255)
        self.ln(2)
        if not self.slip.complete:
            self.set_draw_color(176, 0, 32)
            self.font("B", 9.5, (176, 0, 32))
            self.multi_cell(0, 5.5, self.text["unfinished"], border=1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.ln(1)

    def pair(self, label: str, value: str, width: float) -> None:
        self.font("B", 9.5)
        self.cell(self.get_string_width(label) + 3, 7, label)
        self.font("", 10)
        self.cell(width - self.get_string_width(label) - 3, 7, value)

    def patient(self) -> None:
        slip, half = self.slip, (self.w - 2 * MARGIN) / 2
        self.heading("patient")
        for left, right in (
            (("case_id", slip.pseudonym), ("age", slip.age or "—")),
            (("sex", slip.sex), ("when", slip.when)),
        ):
            for key, value in (left, right):
                self.pair(both(key, slip.language) + ":", value, half)
            self.ln(7)
        self.blank_line(both("name_blank", slip.language) + ":", None)

    def reasons(self) -> None:
        if not self.slip.reasons:
            return
        self.heading("reasons")
        for reason in self.slip.reasons:
            self.line_of(f"•  {reason['text']}")
            if reason["sources"]:
                self.set_x(MARGIN + 6)
                self.line_of("  ".join(f"[{label}]" for label in reason["sources"]), size=8, colour=GREY, height=4.5)
        if self.slip.image_label:
            self.ln(1)
            self.line_of(self.slip.image_label, style="B", size=8.5, colour=(176, 0, 32), height=4.8)

    def vitals(self) -> None:
        if not self.slip.vitals:
            return
        self.heading("vitals")
        self.font("", 10)
        with self.table(
            col_widths=(60, 60),
            borders_layout="HORIZONTAL_LINES",
            first_row_as_headings=False,
            cell_fill_mode=TableCellFillMode.NONE,
            line_height=6.5,
        ) as table:
            for name, value in self.slip.vitals:
                row = table.row()
                row.cell(name)
                row.cell(value)

    def labs(self) -> None:
        if not self.slip.labs:
            return
        language = self.slip.language
        self.heading("labs")
        self.font("", 9)
        with self.table(
            col_widths=(30, 26, 26, 20, 40),
            headings_style=_heading_style(self.base),
            cell_fill_mode=TableCellFillMode.NONE,
            line_height=5.5,
            text_align=("LEFT",) * 5,
        ) as table:
            header = table.row()
            for key in ("lab_test", "lab_result", "lab_range", "lab_flag", "lab_from"):
                header.cell(both(key, language))
            for row in self.slip.labs:
                line = table.row()
                for cell in (
                    row["test"],
                    row["result"],
                    row["range"] or "—",
                    row["flag"],
                    row["from"] + (f" — {row['note']}" if row["note"] else ""),
                ):
                    line.cell(cell)

    def images(self) -> None:
        if not self.slip.images:
            return
        if self.get_y() + 36 + IMAGE_SIZE > self.h - 20:  # heading, two notes, one row, caption
            self.add_page()
        self.heading("images")
        self.line_of(self.text["deidentified"], size=8.5, colour=GREY, height=4.8)
        if self.slip.language != "en":
            self.line_of(words("en")["deidentified"], size=8.5, colour=GREY, height=4.8)
        self.ln(2)
        size, gap = IMAGE_SIZE, 6.0
        per_row = max(1, int((self.w - 2 * MARGIN + gap) // (size + gap)))
        for start in range(0, len(self.slip.images), per_row):
            row = self.slip.images[start : start + per_row]
            if self.get_y() + size + 12 > self.h - 20:
                self.add_page()
            top = self.get_y()
            for column, picture in enumerate(row):
                x = MARGIN + column * (size + gap)
                self.image(io.BytesIO(picture.png), x=x, y=top, w=size, h=size, keep_aspect_ratio=True)
                self.set_xy(x, top + size + 1)
                self.font("", 7.5, GREY)
                self.multi_cell(size, 3.8, picture.caption, new_x=XPos.RIGHT, new_y=YPos.TOP)
            self.set_xy(MARGIN, top + size + 10)

    def actions(self) -> None:
        self.heading("actions")
        for number, action in enumerate(self.slip.actions, start=1):
            self.line_of(f"{number}.  {action}")
        self.ln(1)
        self.blank_line(both("given_blank", self.slip.language) + ":", None)
        self.blank_line("", None)

    def parties(self) -> None:
        self.blank_line(both("referred_by", self.slip.language) + ":", self.slip.referred_by)
        self.blank_line(both("refer_to", self.slip.language) + ":", self.slip.destination)

    def disclaimer(self) -> None:
        self.ln(3)
        self.line_of(both("disclaimer", self.slip.language), size=8.5, colour=GREY, height=4.8)


def _heading_style(family: str):
    from fpdf.fonts import FontFace

    return FontFace(family=family, emphasis="B", color=(0, 0, 0), fill_color=(235, 235, 235))


def _draw(slip: Slip, total: str, created_at) -> _Slip:
    pdf = _Slip(slip, total)
    if created_at is not None:
        pdf.set_creation_date(created_at)
    pdf.add_page()
    pdf.banner()
    pdf.patient()
    pdf.parties()
    pdf.reasons()
    pdf.actions()
    pdf.vitals()
    pdf.labs()
    pdf.images()
    pdf.disclaimer()
    return pdf


def render(slip: Slip, *, created_at=None) -> bytes:
    """The slip as PDF bytes. Nothing is written to disk. Drawn twice so every footer can say "page 1 of 2"."""
    pages = _draw(slip, "?", created_at).page_no()
    return bytes(_draw(slip, str(pages), created_at).output())
