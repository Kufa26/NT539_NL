"""Export the project slide Markdown to PowerPoint (optional python-pptx dependency)."""
import argparse
from pathlib import Path
import re


def plain(text):
    return text.replace("**", "").replace("`", "")


def export(source, output):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    source, output = Path(source), Path(output)
    text = source.read_text(encoding="utf-8")
    if text.startswith("---\n"):
        text = text.split("---\n", 2)[2]
    sections = [s.strip() for s in re.split(r"^---\s*$", text, flags=re.M) if s.strip()]
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    navy, blue, muted = RGBColor.from_string("12334B"), RGBColor.from_string("205FBB"), RGBColor.from_string("53687A")

    def textbox(slide, x, y, width, height, content, size=19, color=navy, bold=False):
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(width), Inches(height))
        frame = box.text_frame
        frame.word_wrap = True
        for i, line in enumerate(content.splitlines()):
            p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            p.text = plain(line)
            p.font.name, p.font.size, p.font.bold, p.font.color.rgb = "Aptos", Pt(size), bold, color
            p.space_after = Pt(12)
        return box

    for page, section in enumerate(sections, 1):
        lines = section.splitlines()
        title = lines.pop(0).removeprefix("# ")
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        textbox(slide, .65, .45, 12, 1.1, title, 30, bold=True)
        # A thin accent and an explicit provisional footer survive every export.
        accent = slide.shapes.add_shape(1, Inches(.65), Inches(1.45), Inches(1.1), Inches(.045))
        accent.fill.solid()
        accent.fill.fore_color.rgb = blue
        accent.line.fill.background()
        image = next((re.search(r"!\[[^]]*\]\(([^)]+)\)", l) for l in lines if "![" in l), None)
        table_lines = [l for l in lines if l.strip().startswith("|")]
        other = [l for l in lines if l.strip() and not l.strip().startswith("|") and "![" not in l]
        if image:
            image_path = source.parent / image.group(1)
            if not image_path.exists():
                raise ValueError("Build benchmark chart before exporting slides: " + str(image_path))
            slide.shapes.add_picture(str(image_path), Inches(.55), Inches(1.65), width=Inches(12.1))
            textbox(slide, .75, 6.3, 11.9, .55, " ".join(other), 13, muted)
        elif table_lines:
            cells = [[plain(c.strip()) for c in line.strip().strip("|").split("|")]
                     for line in table_lines if not re.fullmatch(r"[| :\-]+", line)]
            height = min(3.6, .47 * len(cells))
            table = slide.shapes.add_table(len(cells), len(cells[0]), Inches(.7), Inches(1.8),
                                           Inches(11.9), Inches(height)).table
            for r, row in enumerate(cells):
                for c, value in enumerate(row):
                    cell = table.cell(r, c)
                    cell.text = value
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = navy if r == 0 else RGBColor.from_string("EDF3F8")
                    for p in cell.text_frame.paragraphs:
                        p.font.name, p.font.size = "Aptos", Pt(16)
                        p.font.bold = r == 0
                        p.font.color.rgb = RGBColor(255, 255, 255) if r == 0 else navy
            textbox(slide, .75, 2.0 + height, 11.9, 1.2, " ".join(other), 16, muted)
        else:
            formatted = ["• " + l[2:] if l.startswith("- ") else l for l in other]
            textbox(slide, .8, 1.85, 11.75, 4.8, "\n".join(formatted), 21)
        textbox(slide, .7, 7.03, 11.4, .3,
                "Nhóm 7 · datasetfnl · kết quả tạm thời, chờ đối chiếu gold độc lập", 10, muted)
        textbox(slide, 12.1, 7.03, .65, .3, str(page), 10, muted)
        slide.notes_slide.notes_text_frame.text = (
            "Nguồn: docs/SLIDES.md và reports/datasetfnl/. "
            "Gold chưa được hai thành viên đối chiếu độc lập. Đây không phải kết quả chính thức.")
    output.parent.mkdir(parents=True, exist_ok=True)
    deck.save(output)
    return {"slides": len(sections), "output": str(output), "status": "provisional_content"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default="docs/SLIDES.md")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(export(args.source, args.output))
