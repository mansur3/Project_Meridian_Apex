"""Builds the HTML for the two diagram images used in the deck. Reuses the infographic's CSS and logo helpers."""
import importlib.util, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("bi", HERE / "build_infographic.py"); bi = importlib.util.module_from_spec(spec); spec.loader.exec_module(bi)

EXTRA = """
#sheet{width:1760px;padding:26px 30px;background:#080c1c;position:relative}
.matrix{display:grid;grid-template-columns:150px repeat(4,1fr);gap:10px}
.mh{font-size:15px;font-weight:900;letter-spacing:1.6px;border-radius:10px;padding:9px 12px;text-align:center}
.mh.b{background:#0e1a3a;color:#7fb0ff;border:1px solid #27498f}.mh.v{background:#171335;color:#c4a8ff;border:1px solid #5a3a9f}.mh.g{background:#0c1f1c;color:#5eead4;border:1px solid #1d5a44}
.dom{display:flex;align-items:center;justify-content:center;font-size:21px;font-weight:900;border-radius:12px;background:#10172f;border:1px solid #222c55;color:#ffd166;text-align:center;padding:6px}
.cell{background:#10172f;border:1px solid #222c55;border-radius:12px;padding:11px 13px;font-size:16px;line-height:1.32;color:#c4cdee}
.cell b{color:#fff}.cell.none{background:#0d1426;border-style:dashed;color:#7e8cc0;display:flex;align-items:center;justify-content:center;text-align:center;font-weight:700}
.cell.hum{border-color:#1d5a44;background:#0c1d1c}
.band{margin-top:12px;border-radius:12px;padding:11px 16px;font-size:16.5px;background:#10172f;border:1px solid #2a3563;color:#c4cdee;text-align:center}.band b{color:#ffd166}
.ttl{font-size:15px;letter-spacing:2.2px;font-weight:800;color:#8fa0d6;margin-bottom:10px}
"""
def cell(t, cls=""): return f'<div class="cell {cls}">{t}</div>'
def matrix():
    h = lambda c, t: f'<div class="mh {c}">{t}</div>'
    row = lambda d, a, b, c, e: f'<div class="dom">{d}</div>' + cell(a) + cell(b) + (cell("<div>" + c + "</div>", "none") if c.startswith("NO MODEL") else cell(c)) + cell(e, "hum")
    out = ['<div class="ttl">ONE PATTERN, FOUR DOMAINS: WHERE EACH PIECE OF THE WORKFLOW DOES ITS JOB</div><div class="matrix"><div></div>',
           h("b", "1 &middot; DATA CONTRACT"), h("b", "2 &middot; DETERMINISTIC CONTROL"), h("v", "3 &middot; MODEL (IN-VPC)"), h("g", "4 &middot; HUMAN / ACTION")]
    out.append(row("Supply-chain finance", "Order-item grain. Payment status fixed. Post-hoc shipping columns removed.", "<b>SHA-256 collateral gate</b> blocks re-used invoices (223). Sandbox registry check.", "<b>LightGBM</b> late-delivery scorer, <b>SHAP</b> reasons. ROC-AUC 0.75.", "Underwriter queue. Adverse-action codes <b>AA-01 / AA-02</b> on every block."))
    out.append(row("Fraud", "Leakage columns excluded. Point-in-time features. Missing browser is channel-dependent.", "<b>Cost-based threshold</b> ($18 per review). Rules-only fallback that can ALLOW or REVIEW, never BLOCK.", "<b>LightGBM</b> + <b>SHAP</b>. 7.4 ms p50, 12.8 ms p99.", "Fraud-analyst case queue. Outcomes become labels."))
    out.append(row("Merchant onboarding", "ERP POS-kit orders. Event contract for carrier, customs, POD, first transaction.", "<b>State machine:</b> contract, dispatch, customs, <b>POD starts the SLA</b>, first transaction activates.", "NO MODEL NEEDED:<br>rules are the right tool", "Alerts: kit in transit 5+ days, SLA breach. Ops cancels or escalates."))
    out.append(row("ATM cash &amp; routes", "Daily withdrawals per ATM. Balance-feed contract. Calendar rules verified against the data.", "<b>Cash policy engine:</b> need = forecast + safety stock &minus; cash held. URGENT only from a <b>measured</b> balance.", "<b>Quantile LightGBM</b> (q85 / q95) with a conformal shift. <b>k-means + 2-opt</b> routing, 18 stops max.", "Planner dispatches. A person can switch to the legacy policy; the plan rebuilds."))
    out.append('</div><div class="band"><b>Across all four:</b> MRM sign-off bound to the model hash &middot; drift monitoring &middot; incident, then a human-activated fallback &middot; append-only audit trail &middot; token auth and roles &middot; alerts to a webhook</div>')
    return f'<!doctype html><meta charset="utf-8"><style>{bi.CSS}{EXTRA}</style><div id="sheet">' + "".join(out) + '</div>'

def stack_sheet():
    return f'<!doctype html><meta charset="utf-8"><style>{bi.CSS}{EXTRA}#sheet{{width:1280px}} .tech i{{display:none}} .stackgrid{{display:grid!important;grid-template-columns:repeat(4,1fr);gap:0 28px!important}} .stackgrid>div{{display:contents!important}} .grp{{display:flex;flex-direction:column;align-items:flex-start}} .tech{{padding:9px 15px;border-radius:13px;margin:0 0 9px 0!important}} .tech b{{font-size:20px}} .tech i{{font-size:15px}} .lg{{width:30px;height:30px}} .mono{{width:30px;height:30px;font-size:13px}} .grp .gt{{font-size:15px;margin-bottom:10px}}</style><div id="sheet">' + bi.stack().replace('class="stackgrid"', 'class="stackgrid" style="gap:40px"') + '</div>'

(HERE / "slide_matrix.html").write_text(matrix(), encoding="utf-8")
(HERE / "slide_stack.html").write_text(stack_sheet(), encoding="utf-8")
print("ok")
