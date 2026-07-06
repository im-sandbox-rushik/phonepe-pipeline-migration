"""Convert SOLUTION_DOCUMENT.md to PDF using fpdf2 with Unicode support."""

import re
from fpdf import FPDF


class PDFDoc(FPDF):
    def __init__(self):
        super().__init__()
        self.set_auto_page_break(auto=True, margin=20)
        self.add_font("Aria", "", "C:/Windows/Fonts/arial.ttf")
        self.add_font("Aria", "B", "C:/Windows/Fonts/arialbd.ttf")
        self.add_font("Aria", "I", "C:/Windows/Fonts/ariali.ttf")
        self.add_font("Mono", "", "C:/Windows/Fonts/cour.ttf")

    def header(self):
        if self.page_no() > 1:
            self.set_font("Aria", "I", 8)
            self.set_text_color(128, 128, 128)
            self.cell(0, 5, "Pre-Migration Pipeline Conversion Framework | PhonePe Solutions", align="C")
            self.ln(8)

    def footer(self):
        self.set_y(-15)
        self.set_font("Aria", "I", 8)
        self.set_text_color(128, 128, 128)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")


def sanitize(text):
    """Replace problematic chars."""
    text = text.replace("\u2014", "-")
    text = text.replace("\u2013", "-")
    text = text.replace("\u2018", "'")
    text = text.replace("\u2019", "'")
    text = text.replace("\u201c", '"')
    text = text.replace("\u201d", '"')
    text = text.replace("\u2022", "-")
    text = text.replace("\u2026", "...")
    text = text.replace("\u2192", "->")
    text = text.replace("\u2190", "<-")
    text = text.replace("\u2248", "~=")
    text = text.replace("\u2265", ">=")
    text = text.replace("\u2264", "<=")
    text = text.replace("\u25a0", "*")
    text = text.replace("\u25cf", "*")
    text = text.replace("\u2713", "[OK]")
    text = text.replace("\u2717", "[X]")
    return text


def render_table(pdf, headers, rows):
    """Render a table in the PDF."""
    if not headers:
        return

    col_count = len(headers)
    available = pdf.w - 20
    col_width = available / col_count

    if col_width > 65:
        col_width = 65

    if pdf.get_y() > 240:
        pdf.add_page()

    # Header row
    pdf.set_font("Aria", "B", 8.5)
    pdf.set_fill_color(40, 40, 100)
    pdf.set_text_color(255, 255, 255)
    for h in headers:
        pdf.cell(col_width, 6, sanitize(h[:35]), border=1, fill=True, align="C")
    pdf.ln()

    # Data rows
    pdf.set_font("Aria", "", 8)
    pdf.set_text_color(30, 30, 30)
    alt = False
    for row in rows:
        if pdf.get_y() > 265:
            pdf.add_page()
        if alt:
            pdf.set_fill_color(240, 240, 248)
        else:
            pdf.set_fill_color(255, 255, 255)
        for cell in row:
            pdf.cell(col_width, 5.5, sanitize(str(cell)[:35]), border=1, fill=True)
        pdf.ln()
        alt = not alt
    pdf.ln(4)


def generate_pdf():
    with open("SOLUTION_DOCUMENT.md", "r", encoding="utf-8") as f:
        content = f.read()

    pdf = PDFDoc()

    # Title page
    pdf.add_page()
    pdf.ln(35)
    pdf.set_font("Aria", "B", 26)
    pdf.set_text_color(40, 40, 100)
    pdf.multi_cell(0, 11, "Pre-Migration Pipeline\nConversion Framework", align="C")
    pdf.ln(8)
    pdf.set_font("Aria", "", 15)
    pdf.set_text_color(80, 80, 80)
    pdf.cell(0, 10, "GitLab CI/CD to GitHub Actions", align="C")
    pdf.ln(25)
    pdf.set_draw_color(40, 40, 100)
    pdf.set_line_width(0.4)
    pdf.line(60, pdf.get_y(), 150, pdf.get_y())
    pdf.ln(20)
    pdf.set_font("Aria", "", 11)
    pdf.set_text_color(60, 60, 60)
    for line in [
        "Project: PhonePe GitLab to GitHub Enterprise Server Migration",
        "Version: 1.0.0",
        "Date: July 2026",
        "Status: Production-Ready POC Validated",
        "",
        "Source: GitLab Self-Managed (On-Prem)",
        "Target: GitHub Enterprise Server (GHES)",
        "",
        "POC Validated: GitLab Cloud -> GitHub Cloud",
        "Group: ranjiths-infomagnus-group -> im-sandbox-rushik",
    ]:
        pdf.cell(0, 7, line, align="C")
        pdf.ln(7)

    # Parse content
    pdf.add_page()
    lines = content.split("\n")
    i = 0
    in_code = False
    code_lines = []
    in_table = False
    table_headers = []
    table_rows = []

    while i < len(lines):
        line = lines[i]

        # Code blocks
        if line.startswith("```"):
            if in_code:
                # Render code block
                pdf.set_font("Mono", "", 7.5)
                pdf.set_fill_color(245, 245, 245)
                pdf.set_text_color(30, 30, 30)
                for cl in code_lines:
                    cl = sanitize(cl)
                    if pdf.get_y() > 265:
                        pdf.add_page()
                    pdf.cell(0, 4, f"  {cl}", fill=True)
                    pdf.ln(4)
                pdf.ln(3)
                code_lines = []
                in_code = False
            else:
                if in_table:
                    render_table(pdf, table_headers, table_rows)
                    in_table = False
                    table_headers = []
                    table_rows = []
                in_code = True
            i += 1
            continue

        if in_code:
            code_lines.append(line)
            i += 1
            continue

        # Table detection
        if "|" in line and line.strip().startswith("|") and line.strip().endswith("|"):
            cells = [c.strip() for c in line.split("|")[1:-1]]
            if not in_table:
                table_headers = cells
                in_table = True
            elif all(set(c.strip()).issubset(set("-:|")) for c in cells):
                pass  # separator
            else:
                table_rows.append(cells)
            i += 1
            continue
        elif in_table:
            render_table(pdf, table_headers, table_rows)
            in_table = False
            table_headers = []
            table_rows = []

        # Skip first title (title page covers it)
        if line.startswith("# Pre-Migration") or line.startswith("## GitLab CI/CD"):
            i += 1
            continue

        # Section headers
        if line.startswith("## "):
            title = sanitize(re.sub(r'[*`]', '', line[3:].strip()))
            if pdf.get_y() > 230:
                pdf.add_page()
            pdf.ln(4)
            pdf.set_font("Aria", "B", 16)
            pdf.set_text_color(40, 40, 100)
            pdf.cell(0, 10, title)
            pdf.ln(10)
            pdf.set_draw_color(40, 40, 100)
            pdf.set_line_width(0.2)
            pdf.line(10, pdf.get_y(), 200, pdf.get_y())
            pdf.ln(5)
            i += 1
            continue

        if line.startswith("### "):
            title = sanitize(re.sub(r'[*`]', '', line[4:].strip()))
            if pdf.get_y() > 245:
                pdf.add_page()
            pdf.ln(3)
            pdf.set_font("Aria", "B", 13)
            pdf.set_text_color(60, 60, 120)
            pdf.cell(0, 8, title)
            pdf.ln(8)
            i += 1
            continue

        if line.startswith("#### "):
            title = sanitize(re.sub(r'[*`]', '', line[5:].strip()))
            pdf.set_font("Aria", "B", 11)
            pdf.set_text_color(70, 70, 70)
            pdf.cell(0, 7, title)
            pdf.ln(7)
            i += 1
            continue

        # Horizontal rule
        if line.strip() == "---":
            i += 1
            continue

        # Bullet points
        if line.startswith("- ") or line.startswith("* "):
            text = sanitize(re.sub(r'[`]', '', line[2:].strip()))
            text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)
            text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
            if pdf.get_y() > 265:
                pdf.add_page()
            pdf.set_font("Aria", "", 9.5)
            pdf.set_text_color(40, 40, 40)
            pdf.cell(8)
            pdf.multi_cell(pdf.w - 28, 5, f"* {text}")
            pdf.ln(1)
            i += 1
            continue

        # Numbered items
        if re.match(r'^\d+\.\s', line):
            text = sanitize(re.sub(r'^\d+\.\s', '', line).strip())
            text = re.sub(r'[`]', '', text)
            text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)
            if pdf.get_y() > 265:
                pdf.add_page()
            pdf.set_font("Aria", "", 9.5)
            pdf.set_text_color(40, 40, 40)
            pdf.cell(8)
            pdf.multi_cell(pdf.w - 28, 5, text)
            pdf.ln(1)
            i += 1
            continue

        # Body text
        if line.strip():
            text = sanitize(line.strip())
            text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)
            text = re.sub(r'`([^`]+)`', r'\1', text)
            text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
            if pdf.get_y() > 265:
                pdf.add_page()
            pdf.set_font("Aria", "", 9.5)
            pdf.set_text_color(40, 40, 40)
            pdf.multi_cell(0, 5, text)
            pdf.ln(2)

        i += 1

    # Flush remaining table
    if in_table:
        render_table(pdf, table_headers, table_rows)

    pdf.output("SOLUTION_DOCUMENT.pdf")
    print(f"PDF generated: SOLUTION_DOCUMENT.pdf")
    print(f"Total pages: {pdf.page_no()}")


if __name__ == "__main__":
    generate_pdf()
