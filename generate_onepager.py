"""Generate a single-page implementation solution PDF."""

from fpdf import FPDF


class OnePager(FPDF):
    def __init__(self):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.set_auto_page_break(auto=False)
        self.add_font("A", "", "C:/Windows/Fonts/arial.ttf")
        self.add_font("A", "B", "C:/Windows/Fonts/arialbd.ttf")
        self.add_font("A", "I", "C:/Windows/Fonts/ariali.ttf")
        self.add_font("M", "", "C:/Windows/Fonts/cour.ttf")


def generate():
    pdf = OnePager()
    pdf.add_page()
    W = pdf.w - 20  # usable width

    # === HEADER ===
    pdf.set_fill_color(35, 35, 90)
    pdf.rect(0, 0, 210, 28, "F")
    pdf.set_font("A", "B", 16)
    pdf.set_text_color(255, 255, 255)
    pdf.set_xy(10, 6)
    pdf.cell(0, 8, "Pre-Migration Pipeline Conversion Framework")
    pdf.set_font("A", "", 9)
    pdf.set_xy(10, 15)
    pdf.cell(0, 5, "GitLab CI/CD -> GitHub Actions | Custom Python Engine | Production-Ready POC")
    pdf.set_font("A", "I", 8)
    pdf.set_xy(10, 21)
    pdf.cell(0, 4, "PhonePe Migration | July 2026 | Source: GitLab Self-Managed | Target: GitHub Enterprise Server (GHES)")

    y = 32

    # === POC RESULTS BAR ===
    pdf.set_fill_color(240, 248, 255)
    pdf.rect(10, y, W, 14, "F")
    pdf.set_draw_color(35, 35, 90)
    pdf.rect(10, y, W, 14, "D")

    pdf.set_font("A", "B", 9)
    pdf.set_text_color(35, 35, 90)
    pdf.set_xy(12, y + 1)
    pdf.cell(0, 5, "POC RESULTS (ranjiths-infomagnus-group -> im-sandbox-rushik)")

    pdf.set_font("A", "", 8)
    pdf.set_text_color(40, 40, 40)
    metrics = [
        ("8 Projects Scanned", 12),
        ("7 Pipelines Converted", 50),
        ("6 Fully Automated", 92),
        ("1 Partial (DinD)", 130),
        ("0 Manual Required", 163),
    ]
    for text, x in metrics:
        pdf.set_xy(x, y + 7)
        pdf.cell(35, 5, text)

    y += 18

    # === TWO COLUMN LAYOUT ===
    col_w = W / 2 - 2
    left_x = 10
    right_x = 10 + col_w + 4

    # --- LEFT COLUMN ---
    # Architecture
    pdf.set_font("A", "B", 9)
    pdf.set_text_color(35, 35, 90)
    pdf.set_xy(left_x, y)
    pdf.cell(col_w, 5, "ARCHITECTURE")
    y_left = y + 6

    pdf.set_font("M", "", 6.5)
    pdf.set_text_color(40, 40, 40)
    arch_lines = [
        "GitLab (.gitlab-ci.yml)",
        "    |",
        "    v",
        "[Parser] -> [Mapper] -> [Generator]",
        "  includes    50+ vars     workflows",
        "  templates   runner tags   reusable WFs",
        "  extends     rules->if    composites",
        "    |              |",
        "    v              v",
        "[Validator]   [Analyzer]",
        "  syntax        readiness scoring",
        "  deps/cycles   effort estimation",
        "  actionlint    challenge detection",
        "    |              |",
        "    +------+-------+",
        "           v",
        "    [7 Report Types]",
        "           |",
        "           v",
        "  .github/workflows/ci.yml",
    ]
    for line in arch_lines:
        pdf.set_xy(left_x + 2, y_left)
        pdf.cell(col_w, 3.5, line)
        y_left += 3.5

    y_left += 3

    # Migration Strategy
    pdf.set_font("A", "B", 9)
    pdf.set_text_color(35, 35, 90)
    pdf.set_xy(left_x, y_left)
    pdf.cell(col_w, 5, "10-STEP MIGRATION STRATEGY")
    y_left += 6

    pdf.set_font("A", "", 7)
    pdf.set_text_color(40, 40, 40)
    steps = [
        "1. Discover - Scan all GitLab groups for pipelines",
        "2. Parse - Deep parse (includes, templates, extends)",
        "3. Analyze - Compatibility & readiness scoring",
        "4. Convert - Generate GitHub Actions workflows",
        "5. Validate - Syntax, deps, cycles, actionlint",
        "6. Store - Write to staging (not yet enabled)",
        "7. Sync - Incremental repository mirror",
        "8. Cutover - Commit workflows to .github/workflows/",
        "9. Verify - Post-cutover validation",
        "10. Disable - Turn off GitLab CI pipelines",
    ]
    for step in steps:
        pdf.set_xy(left_x + 2, y_left)
        pdf.cell(col_w, 3.5, step)
        y_left += 3.5

    y_left += 3

    # Tech Stack
    pdf.set_font("A", "B", 9)
    pdf.set_text_color(35, 35, 90)
    pdf.set_xy(left_x, y_left)
    pdf.cell(col_w, 5, "TECHNOLOGY")
    y_left += 6

    pdf.set_font("A", "", 7)
    pdf.set_text_color(40, 40, 40)
    tech = [
        "Python 3.12 | python-gitlab | PyGithub | PyYAML",
        "Click (CLI) | Rich (console) | Jinja2 (reports)",
        "pytest (79 tests) | Docker | actionlint",
    ]
    for t in tech:
        pdf.set_xy(left_x + 2, y_left)
        pdf.cell(col_w, 3.5, t)
        y_left += 3.5

    # --- RIGHT COLUMN ---
    y_right = y

    # Feature Support
    pdf.set_font("A", "B", 9)
    pdf.set_text_color(35, 35, 90)
    pdf.set_xy(right_x, y_right)
    pdf.cell(col_w, 5, "CONVERSION SCOPE")
    y_right += 6

    pdf.set_font("A", "", 7)
    pdf.set_text_color(40, 40, 40)

    features = [
        ("[FULL]  stages -> jobs+needs", True),
        ("[FULL]  variables -> env", True),
        ("[FULL]  image -> container", True),
        ("[FULL]  services -> services", True),
        ("[FULL]  artifacts -> upload-artifact@v4", True),
        ("[FULL]  cache -> actions/cache@v4", True),
        ("[FULL]  needs -> needs", True),
        ("[FULL]  parallel:matrix -> strategy.matrix", True),
        ("[FULL]  environment -> environment", True),
        ("[FULL]  timeout -> timeout-minutes", True),
        ("[FULL]  resource_group -> concurrency", True),
        ("[FULL]  extends/templates -> resolved inline", True),
        ("[FULL]  release -> action-gh-release@v2", True),
        ("[PART]  rules:if -> if conditions", False),
        ("[PART]  when:manual -> workflow_dispatch", False),
        ("[PART]  runner tags -> runs-on labels", False),
        ("[PART]  include:local -> reusable workflows", False),
        ("[PART]  child pipelines -> workflow_call", False),
        ("[PART]  retry -> nick-fields/retry@v3", False),
        ("[PART]  DinD -> docker actions", False),
        ("[MANUAL] multi-project -> repository_dispatch", False),
        ("[MANUAL] dynamic pipelines -> dynamic matrix", False),
    ]

    for feat, full in features:
        pdf.set_xy(right_x + 2, y_right)
        if full:
            pdf.set_text_color(20, 120, 20)
        elif "MANUAL" in feat:
            pdf.set_text_color(180, 60, 20)
        else:
            pdf.set_text_color(180, 140, 0)
        pdf.cell(col_w, 3.3, feat)
        y_right += 3.3

    y_right += 4
    pdf.set_text_color(40, 40, 40)

    # Reports
    pdf.set_font("A", "B", 9)
    pdf.set_text_color(35, 35, 90)
    pdf.set_xy(right_x, y_right)
    pdf.cell(col_w, 5, "REPORTS GENERATED (7 TYPES)")
    y_right += 6

    pdf.set_font("A", "", 7)
    pdf.set_text_color(40, 40, 40)
    reports = [
        "1. Conversion Report - status per repo",
        "2. Compatibility Report - feature matrix",
        "3. Unsupported Features Report",
        "4. Manual Intervention Report",
        "5. Validation Report - syntax/schema",
        "6. Readiness Report - scores + effort",
        "7. Summary Report - executive overview",
    ]
    for r in reports:
        pdf.set_xy(right_x + 2, y_right)
        pdf.cell(col_w, 3.5, r)
        y_right += 3.5

    y_right += 4

    # Readiness Scoring
    pdf.set_font("A", "B", 9)
    pdf.set_text_color(35, 35, 90)
    pdf.set_xy(right_x, y_right)
    pdf.cell(col_w, 5, "READINESS SCORING")
    y_right += 6

    pdf.set_font("A", "", 7)
    pdf.set_text_color(40, 40, 40)
    scores = [
        "Fully Automated: >=90% jobs, no blockers (<1h)",
        "Partially Automated: >=70% jobs (1-8h)",
        "Manual Required: <70% or blockers (8h+)",
    ]
    for s in scores:
        pdf.set_xy(right_x + 2, y_right)
        pdf.cell(col_w, 3.5, s)
        y_right += 3.5

    y_right += 4

    # CLI Commands
    pdf.set_font("A", "B", 9)
    pdf.set_text_color(35, 35, 90)
    pdf.set_xy(right_x, y_right)
    pdf.cell(col_w, 5, "CLI COMMANDS")
    y_right += 6

    pdf.set_font("M", "", 6.5)
    pdf.set_text_color(40, 40, 40)
    cmds = [
        "python -m migration_toolkit convert",
        "python -m migration_toolkit convert --repo X",
        "python -m migration_toolkit cutover --repo X",
        "python -m migration_toolkit run",
    ]
    for c in cmds:
        pdf.set_xy(right_x + 2, y_right)
        pdf.cell(col_w, 3.5, c)
        y_right += 3.5

    # === FOOTER BAR ===
    pdf.set_fill_color(35, 35, 90)
    pdf.rect(0, 282, 210, 15, "F")
    pdf.set_font("A", "B", 8)
    pdf.set_text_color(255, 255, 255)
    pdf.set_xy(10, 284)
    pdf.cell(0, 4, "Key: Custom Python engine (NOT gh actions-importer) | 79 tests passing | Batch group conversion | Zero-downtime cutover")
    pdf.set_font("A", "", 7)
    pdf.set_xy(10, 289)
    pdf.cell(0, 4, "Modules: parser.py | mapper.py | generator.py | analyzer.py | workflow_validator.py | reports.py | models.py | converter.py (orchestrator)")

    pdf.output("IMPLEMENTATION_ONEPAGER.pdf")
    print("Generated: IMPLEMENTATION_ONEPAGER.pdf (1 page)")


if __name__ == "__main__":
    generate()
