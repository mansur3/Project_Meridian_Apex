"""Builds Meridian_Not_Every_Problem_Needs_a_Chatbot.pptx. Native shapes, text and charts (editable); diagrams and one screenshot are images.
Run: uv run --no-project --with python-pptx --with pillow python build_deck.py"""
from pathlib import Path
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
from PIL import Image

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
IMG = OUT / "slides_img"
PACK = OUT.parent.parent
FONT = "Calibri"
C = dict(bg="080C1C", panel="10172F", line="222C55", text="E8ECF8", muted="AEB9DF", dim="7E8CC0", blue="7FB0FF", violet="C4A8FF", green="5EEAD4", red="FF8A8A", amber="FFD166",
         redbg="1B0F1A", grnbg="0C1D1C", blubg="0E1A3A", vibg="171335")
rgb = lambda h: RGBColor.from_string(C.get(h, h))

prs = Presentation(); prs.slide_width = Inches(13.333); prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]

def new(notes):
    s = prs.slides.add_slide(BLANK); f = s.background.fill; f.solid(); f.fore_color.rgb = rgb(C["bg"])
    s.notes_slide.notes_text_frame.text = notes
    return s

def box(s, x, y, w, h, fill=None, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.06, lw=1.0, name=None):
    sh = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE: sh.adjustments[0] = radius
    if fill: sh.fill.solid(); sh.fill.fore_color.rgb = rgb(fill)
    else: sh.fill.background()
    if line: sh.line.color.rgb = rgb(line); sh.line.width = Pt(lw)
    else: sh.line.fill.background()
    sh.shadow.inherit = False
    if name: sh.name = name
    return sh

def txt(s, x, y, w, h, runs, size=16, color="text", bold=False, align="l", anchor="t", name=None, spacing=None):
    """runs: str, or list of paragraphs; a paragraph is a str or a list of (text, {opts}) tuples."""
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)); tf = tb.text_frame; tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    paras = runs if isinstance(runs, list) else [runs]
    for i, p in enumerate(paras):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
        if spacing: para.space_after = Pt(spacing)
        for t, o in ([(p, {})] if isinstance(p, str) else p):
            r = para.add_run(); r.text = t; f = r.font; f.name = FONT; f.size = Pt(o.get("size", size)); f.bold = o.get("bold", bold)
            f.color.rgb = rgb(C.get(o.get("color", color), o.get("color", color))); f.italic = o.get("italic", False)
    if name: tb.name = name
    return tb

def title(s, kicker, text):
    txt(s, 0.6, 0.42, 12.1, 0.3, kicker, size=13, color="dim", bold=True, name="Kicker")
    txt(s, 0.6, 0.72, 12.1, 0.9, text, size=34, bold=True, name="Title")

def card(s, x, y, w, h, head, body, accent="blue", fill="panel", line="line", hsize=18, bsize=14):
    box(s, x, y, w, h, fill=fill, line=line)
    txt(s, x + 0.2, y + 0.16, w - 0.4, 0.5, head, size=hsize, color=accent, bold=True)
    txt(s, x + 0.2, y + 0.16 + hsize / 72 * 1.55, w - 0.4, h - 0.4 - hsize / 72 * 1.55, body, size=bsize, color="muted")

def stat(s, x, y, w, h, num, label, color="amber", nsize=36):
    box(s, x, y, w, h, fill="panel", line="line")
    txt(s, x + 0.2, y + 0.12, w - 0.4, 0.7, num, size=nsize, color=color, bold=True)
    txt(s, x + 0.2, y + 0.12 + nsize / 72 * 1.35, w - 0.4, h - 0.9, label, size=13, color="muted")

def circle(s, x, y, d, label, color, size=16):
    o = box(s, x, y, d, d, fill="bg", line=color, shape=MSO_SHAPE.OVAL, lw=2)
    tf = o.text_frame; tf.margin_left = tf.margin_right = 0; p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = label; r.font.size = Pt(size); r.font.bold = True; r.font.name = FONT; r.font.color.rgb = rgb(C[color]); tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    return o

def pic(s, path, x, y, w=None, h=None):
    return s.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w) if w else None, Inches(h) if h else None)

def alt(shape, text):
    shape._element.nvPicPr.cNvPr.set("descr", text)

def style_chart(ch, legend=True):
    ch.font.size = Pt(13); ch.font.name = FONT; ch.font.color.rgb = rgb(C["muted"])
    ch.has_legend = legend
    if legend: ch.legend.position = XL_LEGEND_POSITION.BOTTOM; ch.legend.include_in_layout = False; ch.legend.font.color.rgb = rgb(C["muted"]); ch.legend.font.size = Pt(13)
    va, ca = ch.value_axis, ch.category_axis
    va.major_gridlines.format.line.color.rgb = rgb(C["line"]); va.format.line.fill.background(); va.tick_labels.font.color.rgb = rgb(C["dim"]); va.tick_labels.font.size = Pt(12)
    ca.format.line.color.rgb = rgb(C["line"]); ca.tick_labels.font.color.rgb = rgb(C["muted"]); ca.tick_labels.font.size = Pt(13)

# ---------------------------------------------------------------- 1 title
s = new("Open with the contradiction: the CTO wanted one LLM to run fraud, credit and ATM cash. Model risk vetoed it. This deck explains what we built instead, why, and what it delivered. All numbers come from the repo's own run on a fictional training dataset.")
txt(s, 0.7, 0.8, 8.2, 0.3, "PROJECT MERIDIAN  |  APEX MERIDIAN FINANCIAL GROUP  |  BFSI", size=13, color="blue", bold=True)
txt(s, 0.7, 1.5, 8.0, 2.6, [[("Not every problem", {})], [("needs an ", {}), ("AI chatbot.", {"color": "amber"})]], size=58, bold=True, name="Title")
txt(s, 0.7, 4.3, 7.6, 1.2, "How a governed workflow of rules, explainable models and people beat a one-LLM copilot proposal.", size=22, color="muted")
txt(s, 0.7, 6.55, 8, 0.4, "Forward-Deployed Engineering case study  |  fictional training data", size=13, color="dim")
for i, (lab, col, sub) in enumerate([("RULES", "blue", "answers must be exact"), ("MODELS", "violet", "patterns matter"), ("PEOPLE", "green", "accountability lives")]):
    y = 1.0 + i * 1.75; circle(s, 9.5, y, 1.35, lab, col, 15); txt(s, 11.0, y + 0.42, 2.0, 0.6, sub, size=14, color="muted")
box(s, 9.5, 6.25, 3.3, 0.5, fill="redbg", line="7A2A3D"); txt(s, 9.5, 6.25, 3.3, 0.5, "LLM making a decision: none", size=14, color="red", bold=True, align="c", anchor="m")

# ---------------------------------------------------------------- 2 four problems
s = new("Four separate businesses, four separate symptoms. None of them is a conversation problem. The duplicate-collateral and BI paid-rate defects are data and control failures; the SLA clock is a process-definition error; fraud accuracy is a metric error; ATM cash is a forecasting-policy error.")
title(s, "THE SITUATION", "The business was losing money in four places")
items = [("Supply-chain finance", "223", "overdue invoices re-used collateral that was already financed. BI said 100% paid; the real rate was 65.45%.", "red"),
         ("Merchant onboarding", "11.7%", "of the 30-day activation SLA was burned before the POS kit even arrived (3.5 days on average).", "red"),
         ("Payment fraud", "97.2%", "accuracy by flagging nothing. The headline metric hid whether fraud was being caught.", "red"),
         ("ATM cash", "31%", "of loaded cash sat idle, yet 93 of 120 ATMs ran dry at least once on a weekend.", "red")]
for i, (h, n, b, col) in enumerate(items):
    x = 0.6 + i * 3.08; box(s, x, 1.95, 2.9, 3.35, fill="redbg", line="5A2230")
    txt(s, x + 0.2, 2.12, 2.5, 0.4, h, size=16, color="red", bold=True); txt(s, x + 0.2, 2.62, 2.5, 0.9, n, size=44, color="text", bold=True); txt(s, x + 0.2, 3.6, 2.5, 1.8, b, size=14, color="muted")
box(s, 0.6, 5.65, 12.13, 0.95, fill="panel", line="line")
txt(s, 0.85, 5.65, 11.7, 0.95, [[("The instinct on the table: ", {"bold": True, "color": "amber"}), ("put one large language model on top of all four (RFC-042). The diagnosis said the problem was somewhere else.", {})]], size=18, anchor="m")

# ---------------------------------------------------------------- 3 root cause
s = new("This is straight from the executive diagnosis in the case study. The point to land: every row is a control, data-semantics, event-capture or feedback problem. An LLM would have produced fluent answers on top of the same broken inputs.")
title(s, "THE DIAGNOSIS", "The problem was never a lack of AI")
rows = [("Domain", "What was visible", "Root cause"),
        ("Supply-chain finance", "Write-offs, DSO mismatch, duplicate financing", "No enforced collateral-uniqueness gate; payment-date semantics wrong"),
        ("Merchant acquiring", "Revenue contraction, delayed activation", "SLA clock starts at contract signature, not carrier proof of delivery"),
        ("Fraud", "High reported accuracy, unknown capture", "Severe class imbalance; accuracy is the wrong metric"),
        ("ATM cash", "Idle cash and weekend stockouts together", "Flat moving average plus a uniform 40% buffer ignores salary days and weekends")]
tbl = s.shapes.add_table(len(rows), 3, Inches(0.6), Inches(1.85), Inches(12.13), Inches(3.4)).table
for ci, w in enumerate([2.6, 4.2, 5.33]): tbl.columns[ci].width = Inches(w)
for ri, r in enumerate(rows):
    for ci, v in enumerate(r):
        c = tbl.cell(ri, ci); c.fill.solid(); c.fill.fore_color.rgb = rgb(C["blubg"] if ri == 0 else C["panel"]); c.margin_left = c.margin_right = Inches(0.15)
        c.vertical_anchor = MSO_ANCHOR.MIDDLE; tf = c.text_frame; tf.word_wrap = True; p = tf.paragraphs[0]; run = p.add_run(); run.text = v
        run.font.name = FONT; run.font.size = Pt(15 if ri else 14); run.font.bold = (ri == 0 or ci == 0); run.font.color.rgb = rgb(C["blue"] if ri == 0 else (C["amber"] if ci == 0 else C["text"]))
box(s, 0.6, 5.55, 12.13, 1.2, fill="redbg", line="7A2A3D")
txt(s, 0.85, 5.55, 11.6, 1.2, [[("Executive diagnosis: ", {"bold": True, "color": "red"}), ("a failure of business controls, data semantics, event capture, risk decisioning and operational feedback loops.", {})]], size=19, anchor="m")

# ---------------------------------------------------------------- 4 the proposal and the veto
s = new("RFC-042 is the CTO's one-model copilot proposal. The model-risk determination vetoed it on three grounds. Note the veto is about quantitative scoring and data egress, not about AI in general; that nuance comes back on the next slides.")
title(s, "THE PROPOSAL", "One LLM to score everything, and why it was vetoed")
box(s, 0.6, 1.95, 5.9, 4.3, fill="panel", line="line")
txt(s, 0.85, 2.1, 5.4, 0.4, "CTO RFC-042: 'One-Model Agentic Copilot'", size=19, color="amber", bold=True)
txt(s, 0.85, 2.7, 5.4, 3.7, ["Replace the separate fraud, late-delivery and ATM pipelines with one hosted frontier LLM.", "Serialise warehouse rows into JSON prompts with SOP context (RAG).", "Score zero-shot: fraud probability, late-delivery probability, ATM replenishment amount."], size=19, color="muted", spacing=14)
box(s, 6.83, 1.95, 5.9, 4.3, fill="redbg", line="7A2A3D")
txt(s, 7.08, 2.1, 5.4, 0.4, "Model-risk determination: VETOED", size=19, color="red", bold=True)
txt(s, 7.08, 2.7, 5.4, 3.7, [[("Stochastic. ", {"bold": True, "color": "text"}), ("Zero-shot token sampling fails quantitative model validation (SR 26-2).", {})], [("Not auditable. ", {"bold": True, "color": "text"}), ("No deterministic reason codes for declined advances (ECOA).", {})], [("Data leaves the perimeter. ", {"bold": True, "color": "text"}), ("Raw warehouse rows sent outside the VPC breach GLBA / PCI-DSS residency.", {})]], size=19, color="muted", spacing=14)
txt(s, 0.6, 6.55, 12, 0.3, "Source: ENG-RFC-042 and the MRM policy in the case-study pack (fictional training artefacts).", size=11, color="dim")

# ---------------------------------------------------------------- 5-6 workflow, as readable tables
def matrix_slide(notes, kicker, heading, rows, footer):
    s = new(notes); title(s, kicker, heading)
    hdr = [("", "text", "bg"), ("1  Data contract", "blue", "blubg"), ("2  Deterministic control", "blue", "blubg"), ("3  Model (in-VPC)", "violet", "vibg"), ("4  Human or action", "green", "grnbg")]
    t = s.shapes.add_table(1 + len(rows), 5, Inches(0.6), Inches(1.75), Inches(12.13), Inches(0.5 + 1.85 * len(rows))).table
    for ci, w in enumerate([1.7, 2.55, 2.9, 2.6, 2.38]): t.columns[ci].width = Inches(w)
    t.rows[0].height = Inches(0.5)
    for ri in range(1, len(rows) + 1): t.rows[ri].height = Inches(1.85)
    for ci, (h, col, bg) in enumerate(hdr):
        c = t.cell(0, ci); c.fill.solid(); c.fill.fore_color.rgb = rgb(bg); c.vertical_anchor = MSO_ANCHOR.MIDDLE; c.margin_left = Inches(0.12)
        r = c.text_frame.paragraphs[0].add_run(); r.text = h; r.font.name = FONT; r.font.size = Pt(14); r.font.bold = True; r.font.color.rgb = rgb(C[col])
    for ri, row in enumerate(rows, 1):
        for ci, v in enumerate(row):
            c = t.cell(ri, ci); c.fill.solid(); c.fill.fore_color.rgb = rgb(C["grnbg"] if ci == 4 else C["panel"]); c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.margin_left = c.margin_right = Inches(0.12); c.text_frame.word_wrap = True
            r = c.text_frame.paragraphs[0].add_run(); r.text = v; r.font.name = FONT; r.font.size = Pt(16 if ci == 0 else 14); r.font.bold = (ci == 0)
            r.font.color.rgb = rgb(C["amber"] if ci == 0 else (C["dim"] if v.startswith("No model needed") else C["text"]))
    txt(s, 0.6, 1.75 + 0.5 + 1.85 * len(rows) + 0.25, 12.1, 0.9, footer, size=17, color="amber", bold=True)
    return s

matrix_slide("Read each row left to right: data contract, deterministic control, a model only where there is a pattern to learn, then a person or an action. Supply-chain finance and fraud are the money domains. The duplicate-collateral gate is plain hashing; the scorers are LightGBM with SHAP.",
             "WHAT WE BUILT (1 OF 2): 'VERIFY-THEN-FUND'", "Money domains: finance and fraud",
             [("Supply-chain finance", "Order-item grain. Payment status fixed. Post-hoc shipping columns removed.", "SHA-256 collateral gate blocks re-used invoices (223 found). Sandbox registry check on every invoice.", "LightGBM late-delivery scorer with SHAP reasons. ROC-AUC 0.75.", "Underwriter queue. Adverse-action codes AA-01 and AA-02 on every block."),
              ("Fraud", "Leakage columns excluded. Point-in-time features. Missing browser is channel-dependent.", "Cost-based threshold ($18 per review). Rules-only fallback can ALLOW or REVIEW, never BLOCK.", "LightGBM with SHAP reasons. 7.4 ms p50, 12.8 ms p99.", "Fraud-analyst case queue. Outcomes become labels.")],
             "Rules first, a model only where there is a pattern, a person last.")
matrix_slide("Merchant onboarding is the proof that not everything needs a model: a state machine is the right tool. ATM cash is the one place where a forecast is genuinely needed, and it feeds a deterministic policy engine rather than deciding on its own. The line at the bottom is the governance that sits across all four domains.",
             "WHAT WE BUILT (2 OF 2): 'VERIFY-THEN-FUND'", "Operations domains: merchants and ATM cash",
             [("Merchant onboarding", "ERP POS-kit orders. Event contract for carrier, customs, POD and first transaction.", "State machine: contract, dispatch, customs, POD starts the SLA, first transaction activates.", "No model needed: rules are the right tool.", "Alerts: kit in transit 5+ days, SLA breach. Ops cancels or escalates."),
              ("ATM cash and routes", "Daily withdrawals per ATM. Balance-feed contract. Calendar rules checked against the data.", "Cash policy engine: need = forecast + safety stock minus cash held. URGENT only from a measured balance.", "Quantile LightGBM (q85, q95) with a conformal shift. k-means plus 2-opt routing, 18 stops max.", "Planner dispatches. A person can switch to the legacy policy; the plan rebuilds.")],
             "Across all four: MRM sign-off bound to the model hash, drift monitoring, human-activated fallback, append-only audit, token auth, alerts.")

# ---------------------------------------------------------------- 6 which tool for which job
s = new("Walk the rows quickly. The third column is the point: most of the system is ordinary software. Models appear where there is a genuine pattern to learn, and a person closes every consequential decision.")
title(s, "THE DECISION MAP", "Which tool for which job")
rows = [("Business requirement", "What we used", "Type"),
        ("Stop the same invoice being financed twice", "SHA-256 collateral fingerprint gate", "RULES"),
        ("Paid rate and DSO", "Corrected settlement logic and a cash-receipt contract", "RULES"),
        ("Merchant activation SLA", "State machine; carrier proof of delivery starts the clock", "RULES"),
        ("Late-delivery risk on an invoice", "LightGBM with SHAP reason codes", "MODEL"),
        ("Fraud triage", "Cost-tuned LightGBM; rules-only fallback that never blocks", "MODEL"),
        ("ATM cash need", "Quantile LightGBM forecast feeding a cash policy engine", "MODEL"),
        ("Truck routes under 18 stops", "Balanced k-means with 2-opt, capacity and shift checks", "RULES"),
        ("Read an invoice", "Rule-based extractor behind a confidence gate (OCR slot ready)", "BOUNDED"),
        ("Approve credit, confirm fraud, dispatch", "An authorised person, with the evidence in front of them", "HUMAN")]
tbl = s.shapes.add_table(len(rows), 3, Inches(0.6), Inches(1.75), Inches(12.13), Inches(4.9)).table
for ci, w in enumerate([4.6, 6.2, 1.33]): tbl.columns[ci].width = Inches(w)
tcol = {"RULES": "blue", "MODEL": "violet", "HUMAN": "green", "BOUNDED": "amber"}
for ri, r in enumerate(rows):
    for ci, v in enumerate(r):
        c = tbl.cell(ri, ci); c.fill.solid(); c.fill.fore_color.rgb = rgb(C["blubg"] if ri == 0 else C["panel"]); c.margin_left = c.margin_right = Inches(0.14); c.vertical_anchor = MSO_ANCHOR.MIDDLE
        run = c.text_frame.paragraphs[0].add_run(); run.text = v; run.font.name = FONT; run.font.size = Pt(14); run.font.bold = (ri == 0 or ci == 2)
        run.font.color.rgb = rgb(C["blue"] if ri == 0 else (C[tcol[v]] if ci == 2 else C["text"]))

# ---------------------------------------------------------------- 7 six reasons
s = new("These six reasons are why a chatbot was the wrong shape for the decision path. Each has a piece of evidence in the repo or the RFC, so none of this is opinion. The RFC cost figures are source-pack estimates and the operations inbox gives a different range; FinOps would need to reproduce them.")
title(s, "WHY NOT A CHATBOT", "Six reasons we kept an LLM out of the decision path")
reasons = [("1  Deterministic", "Same input, same answer. Fraud scores re-run identically.", "blue"),
           ("2  Explainable", "SHAP reason codes on every score. Adverse-action codes AA-01 and AA-02 on blocked advances.", "violet"),
           ("3  Data stays home", "Policy: raw PII, PAN metadata and invoice ledgers must not reach an external LLM endpoint.", "green"),
           ("4  Cost", "RFC estimate: $3k to $15k a month for a hosted LLM against $30 to $50 for in-VPC LightGBM on one CPU node.", "amber"),
           ("5  Fast and reliable", "200 to 2,000 ms per LLM call against 1 to 50 ms. Measured here: 12.8 ms p99 including SHAP.", "blue"),
           ("6  Accountable", "Credit, fraud and dispatch actions end with a person. Policy excludes LLMs from quantitative scoring.", "green")]
for i, (h, b, col) in enumerate(reasons):
    x = 0.6 + (i % 3) * 4.1; y = 1.9 + (i // 3) * 2.45; card(s, x, y, 3.93, 2.25, h, b, accent=col, hsize=20, bsize=17)

# ---------------------------------------------------------------- 8 where AI belongs + proof
s = new("Be careful to land the nuance: this is not anti-AI. Classical machine learning does the forecasting and scoring, and bounded extraction is allowed to read documents. What is excluded is an LLM making or influencing a decision. The control on the right is real code: it parses the decision modules and records a critical finding if one imports an LLM or network client.")
title(s, "THE BOUNDARY", "Where AI does belong, and where it does not")
card(s, 0.6, 1.9, 4.0, 2.95, "Used: explainable ML", "LightGBM scorers, quantile forecasting, k-means routing, with SHAP reasons. Trained in-house, run in the perimeter.", accent="violet", fill="vibg", line="5A3A9F", hsize=19, bsize=17)
card(s, 4.67, 1.9, 4.0, 2.95, "Bounded: extraction", "Turns invoice text into fields only. Low confidence (below 0.90) goes to a person. A 25-case golden test: 16 auto, 9 to humans, 0 wrong auto-accepts.", accent="amber", hsize=19, bsize=16)
card(s, 8.74, 1.9, 3.99, 2.95, "Not used: LLM decisions", "No LLM in scoring, funding or dispatch. No hosted-model or network client in those modules.", accent="red", fill="redbg", line="5A2230", hsize=19, bsize=17)
box(s, 0.6, 5.0, 12.13, 1.75, fill="panel", line="line")
txt(s, 0.85, 5.1, 11.6, 0.4, "PROOF IN THE CODE: the GenAI-boundary control (3 of 3 checks pass)", size=15, color="green", bold=True)
txt(s, 0.85, 5.55, 11.6, 1.1, ["Decision modules import no LLM or network client.", "Extraction never feeds a scoring, dispatch or monitoring module.", "The one intake that uses extraction is gated on confidence and routes doubt to a person."], size=15, color="muted", spacing=3)

# ---------------------------------------------------------------- 9 cost chart
s = new("Left: the RFC's monthly cost estimates for 10 million daily events. The small LightGBM bars are the point. Right: per-call latency from the RFC and what we measured in this repo. Caveat to say aloud: the operations inbox quotes a different range for the LLM, so cost should be reproduced by FinOps rather than quoted as fact.")
title(s, "THE NUMBERS BEHIND THE DECISION", "Cost and speed: a chatbot was the wrong tool for scoring")
cd = CategoryChartData(); cd.categories = ["Hosted frontier LLM", "In-VPC LightGBM (one CPU node)"]; cd.add_series("Low estimate", (3000, 30)); cd.add_series("High estimate", (15000, 50))
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.6), Inches(1.85), Inches(6.9), Inches(4.7), cd); ch = gf.chart
style_chart(ch); ch.has_title = True; ch.chart_title.text_frame.text = "Monthly cost, USD (RFC estimate, 10M events a day)"
ch.chart_title.text_frame.paragraphs[0].runs[0].font.size = Pt(15); ch.chart_title.text_frame.paragraphs[0].runs[0].font.color.rgb = rgb(C["text"]); ch.chart_title.text_frame.paragraphs[0].runs[0].font.bold = True
pl = ch.plots[0]; pl.gap_width = 60; pl.has_data_labels = True; dl = pl.data_labels; dl.number_format = '$#,##0'; dl.number_format_is_linked = False; dl.position = XL_LABEL_POSITION.OUTSIDE_END; dl.font.size = Pt(13); dl.font.color.rgb = rgb(C["text"])
for ser, col in zip(pl.series, ("FF8A8A", "FFD166")): ser.format.fill.solid(); ser.format.fill.fore_color.rgb = rgb(col)
ch.value_axis.tick_labels.number_format = '$#,##0'; ch.value_axis.tick_labels.number_format_is_linked = False
stat(s, 7.8, 1.85, 2.4, 1.55, "200-2,000 ms", "LLM per call (RFC)", color="red", nsize=24); stat(s, 10.33, 1.85, 2.4, 1.55, "1-50 ms", "LightGBM per call (RFC)", color="green", nsize=24)
stat(s, 7.8, 3.55, 2.4, 1.55, "7.4 ms", "measured p50, live fraud score with SHAP", color="violet", nsize=28); stat(s, 10.33, 3.55, 2.4, 1.55, "12.8 ms", "measured p99, same path, single process", color="violet", nsize=28)
txt(s, 7.8, 5.35, 4.95, 1.3, "The operations inbox quotes a different LLM range ($12,400 to $38,500 a month vs $42 for LightGBM). The sources disagree, so FinOps should reproduce the costs before they are quoted as fact.", size=13, color="dim")

# ---------------------------------------------------------------- 10 results
s = new("Results are from the repo's own run on a fictional training dataset. The ATM chart compares the legacy flat 30-day average with the q95 forecast; the policy's q85 level does not improve weekend stockouts, which we say plainly on the limits slide. The fraud caveat matters: the synthetic data is perfectly separable, so recall is not evidence of production accuracy.")
title(s, "WHAT IT DELIVERED", "Results, verified in the repo (fictional training data)")
cd = CategoryChartData(); cd.categories = ["Stockout rate", "Weekend stockouts", "Excess idle cash"]; cd.add_series("Legacy: flat 30-day average x 1.40", (4.0, 13.4, 30.7)); cd.add_series("q95 forecast", (3.2, 4.3, 14.7))
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.6), Inches(1.85), Inches(7.0), Inches(4.8), cd); ch = gf.chart
style_chart(ch); ch.has_title = True; ch.chart_title.text_frame.text = "ATM cash planning, last 28 days, 120 ATMs (%)"
r0 = ch.chart_title.text_frame.paragraphs[0].runs[0]; r0.font.size = Pt(15); r0.font.color.rgb = rgb(C["text"]); r0.font.bold = True
pl = ch.plots[0]; pl.gap_width = 70; pl.has_data_labels = True; dl = pl.data_labels; dl.number_format = '0.0"%"'; dl.number_format_is_linked = False; dl.position = XL_LABEL_POSITION.OUTSIDE_END; dl.font.size = Pt(13); dl.font.color.rgb = rgb(C["text"])
for ser, col in zip(pl.series, ("7E8CC0", "5EEAD4")): ser.format.fill.solid(); ser.format.fill.fore_color.rgb = rgb(col)
ch.value_axis.tick_labels.number_format = '0"%"'; ch.value_axis.tick_labels.number_format_is_linked = False
stat(s, 7.9, 1.85, 2.4, 1.6, "223", "duplicate-collateral invoices blocked before funding", color="blue", nsize=36); stat(s, 10.33, 1.85, 2.4, 1.6, "65.45%", "true paid rate, where BI reported 100%", color="blue", nsize=32)
stat(s, 7.9, 3.6, 2.4, 1.6, "$1.41", "capital cost per ATM-day, down from $3.62", color="green", nsize=32); stat(s, 10.33, 3.6, 2.4, 1.6, "273", "automated tests pass", color="amber", nsize=36)
txt(s, 7.9, 5.4, 4.85, 1.3, "Fraud: 99.3% recall at 97.9% precision, but the synthetic data is perfectly separable, so this is not evidence of production accuracy.", size=13, color="dim")

# ---------------------------------------------------------------- 11 humans
s = new("This is the real product, not a mock-up: an incident raised against the ATM forecast model, a named person activating the fallback, and closing it with a written review. The system proposes; a person decides. The planner then rebuilds the ATM dispatch on the legacy policy straight away.")
title(s, "PEOPLE STAY IN CHARGE", "Every consequential action ends with a named person")
src = IMG / "incidents_full.png"
crop = IMG / "incidents_crop.png"; im = Image.open(src); w, h = im.size; im.crop((int(w * 0.25), int(h * 0.572), int(w * 0.972), int(h * 0.962))).save(crop)
cw, chh = Image.open(crop).size; pw = 7.2; ph = pw * chh / cw
p = pic(s, crop, 5.55, 1.85, w=pw); alt(p, "Dashboard screenshot: the ATM forecast model card showing FALLBACK, and an incident with status FALLBACK ACTIVE, the person who activated it, and a Close incident button.")
bul = [("Underwriter queue", "Low-confidence extraction, blocked advances and registry hits wait for a person."), ("Fraud-analyst queue", "Cases are decided by an analyst; outcomes become labels."),
       ("Model sign-off", "MRM approves a model; the approval is bound to its hash and voids on retrain."), ("Fallback is a decision", "A monitor proposes. An Ops lead or MRM activates, with a note."),
       ("Closing needs a review", "Cause, impact and a corrective action, or the incident stays open.")]
for i, (a, b) in enumerate(bul):
    y = 1.85 + i * 0.98; circle(s, 0.6, y + 0.05, 0.5, str(i + 1), "green", 14); txt(s, 1.3, y, 4.0, 0.3, a, size=16, color="green", bold=True); txt(s, 1.3, y + 0.32, 4.0, 0.65, b, size=13, color="muted")

# ---------------------------------------------------------------- 12 stack
s = new("Everything here is in the repository, and nothing is listed that is not. There is no LLM SDK, no OCR library and no vector database anywhere in the code. The frontend is Next.js 16 with React 19; custom SVG charts, no chart library. Postgres runs locally for development and on Neon when hosted.")
title(s, "ARCHITECTURE AND STACK", "Only what is actually in the code")
nodes = [("Browser", "dashboard", "violet"), ("Next.js 16 + React 19", "TypeScript UI", "blue"), ("FastAPI", "REST, roles, audit", "blue"), ("PostgreSQL", "local 16 / Neon 18", "green"), ("LightGBM models", "loaded from disk", "violet")]
for i, (a, b, col) in enumerate(nodes):
    x = 0.6 + i * 2.5; box(s, x, 1.9, 2.15, 1.15, fill="panel", line="line"); txt(s, x + 0.12, 2.0, 1.9, 0.45, a, size=15, color=col, bold=True, align="c"); txt(s, x + 0.12, 2.5, 1.9, 0.45, b, size=12, color="muted", align="c")
    if i < len(nodes) - 1: txt(s, x + 2.15, 2.25, 0.35, 0.4, "\u279C", size=20, color="dim", align="c")
_iw, _ih = Image.open(IMG / "stack.png").size; _h = min(3.15, 12.13 * _ih / _iw); _w = _h * _iw / _ih
p = pic(s, IMG / "stack.png", 0.6 + (12.13 - _w) / 2, 3.4, h=_h); alt(p, "Technology logos grouped as frontend (Next.js, React, TypeScript), backend (Python, FastAPI, Pydantic, Uvicorn, psycopg), data and ML (PostgreSQL, pandas, NumPy, scikit-learn, LightGBM, SHAP), quality and delivery (pytest, uv, GitHub, Vercel, Neon).")
txt(s, 0.6, 6.75, 12.1, 0.4, "Deployed on Vercel (frontend and API as one project) with a Neon database. Source: github.com/mansur3/Project_Meridian_Apex", size=12, color="dim")

# ---------------------------------------------------------------- 13 limits
s = new("Say these out loud. A case study that hides its limits is a marketing slide. Everything on the left is stated in the repo's own run report or documentation.")
title(s, "HONEST LIMITS", "What we would not claim, and what comes next")
card(s, 0.6, 1.9, 6.0, 4.85, "Not claimed", "", accent="red", fill="redbg", line="5A2230", hsize=20)
txt(s, 0.85, 2.55, 5.5, 4.1, ["Data is a fictional training set; nothing is proven on production data.", "Fraud data is perfectly separable, so 99.3% recall is not production accuracy.", "At the policy's q85 level, weekend ATM stockouts do not improve.", "The overdue-risk model is weak (ROC-AUC 0.63).", "Invoice extraction is a rule-based stand-in; the OCR slot is not built.", "Four feeds are still awaited (cash receipts, recoveries, activations, ATM balances)."], size=17, color="muted", spacing=12)
card(s, 6.73, 1.9, 6.0, 4.85, "Next", "", accent="green", fill="grnbg", line="1D5A44", hsize=20)
txt(s, 6.98, 2.55, 5.5, 4.1, ["Connect the real feeds; drop the mock data pack.", "Add a perimeter-hosted OCR or Vision-LLM behind the same extractor interface and golden test.", "Enterprise sign-in (SSO, MFA) in place of static tokens.", "Scheduled monitoring on the hosted deployment.", "Reproduce the cost estimates with FinOps before quoting them."], size=17, color="muted", spacing=12)

# ---------------------------------------------------------------- 14 close
s = new("Close on the reframe. The skill is not using AI, and it is not avoiding it either; it is knowing which part of the problem each tool is for.")
txt(s, 0.7, 0.8, 8, 0.3, "THE TAKEAWAY", size=13, color="blue", bold=True)
txt(s, 0.7, 1.4, 12, 2.2, [[("The smartest AI decision is knowing", {})], [("where not to put an LLM.", {"color": "amber"})]], size=48, bold=True, name="Title")
for i, (lab, col, t) in enumerate([("RULES", "blue", "where an answer must be exact and reproducible"), ("MODELS", "violet", "where there is a pattern, with reasons attached"), ("PEOPLE", "green", "where a decision carries accountability")]):
    x = 0.7 + i * 4.1; circle(s, x, 4.0, 1.0, lab, col, 12); txt(s, x + 1.2, 4.2, 2.7, 1.0, t, size=15, color="muted")
txt(s, 0.7, 6.3, 12, 0.4, "github.com/mansur3/Project_Meridian_Apex   |   #FDE  #BFSI  #ResponsibleAI  #ExplainableAI", size=14, color="dim")

name = OUT / "Meridian_Not_Every_Problem_Needs_a_Chatbot.pptx"; prs.save(name); print("saved", name, len(prs.slides._sldIdLst), "slides")
