"""Builds the LinkedIn infographic HTML (two sizes) from the facts in this repo. Run: python build_infographic.py"""
import re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
LOGOS = HERE.parent / "assets" / "logos"

def logo(slug, color):
    s = (LOGOS / f"{slug}.svg").read_text(encoding="utf-8")
    s = re.sub(r"<title>.*?</title>", "", s)
    return s.replace("<svg ", f'<svg fill="{color}" class="lg" ', 1)

def chip(slug, color, label, sub=""):
    return f'<div class="tech">{logo(slug, color)}<b>{label}</b><i>{sub}</i></div>'

def textchip(label, sub, color):
    return f'<div class="tech"><span class="mono" style="color:{color};border-color:{color}">{label[:2]}</span><b>{label}</b><i>{sub}</i></div>'

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{background:#05070f;font-family:'Segoe UI',Arial,sans-serif;color:#e8ecf8}
#poster{width:1080px;height:1350px;position:relative;overflow:hidden;background:radial-gradient(1200px 600px at 85% -5%,#1b2a6b55,transparent),radial-gradient(900px 500px at 0% 40%,#0e3a4a55,transparent),#080c1c;padding:34px 48px 28px}
.pill{display:inline-block;font-size:15px;letter-spacing:2.2px;font-weight:700;color:#7dd3fc;border:1px solid #1f4a66;background:#0c2233;border-radius:99px;padding:7px 16px}
h1{font-size:62px;line-height:1.0;font-weight:900;letter-spacing:-1px;margin:14px 0 10px;background:linear-gradient(90deg,#fff 0%,#ffe08a 55%,#ff9a76);-webkit-background-clip:text;color:transparent}
.sub{font-size:21px;line-height:1.33;color:#b9c3e6;max-width:960px}
.sub b{color:#fff}
h2{font-size:14px;letter-spacing:2.4px;font-weight:800;color:#8fa0d6;margin:20px 0 10px;display:flex;align-items:center;gap:10px}
h2:after{content:"";flex:1;height:1px;background:linear-gradient(90deg,#2a3563,transparent)}
.row{display:flex;gap:12px}
.card{flex:1;background:#10172f;border:1px solid #222c55;border-radius:16px;padding:12px 15px}
.card h3{font-size:19px;line-height:1.15;margin-bottom:6px}
.card p{font-size:14.5px;line-height:1.32;color:#aeb9df}
.card .n{font-size:34px;font-weight:900;line-height:1}
.red{border-color:#5a2230;background:#1b0f1a}.red h3{color:#ff8a8a}
.grn{border-color:#1d5a44;background:#0c1d1c}.grn h3{color:#5eead4}
.blue{border-color:#27498f;background:#0e1a3a}.blue h3{color:#7fb0ff}
.vio{border-color:#5a3a9f;background:#171335}.vio h3{color:#c4a8ff}
.ppl{border-color:#1d5a44;background:#0c1f1c}.ppl h3{color:#5eead4}
.step{position:relative}
.step .no{position:absolute;top:-11px;left:14px;background:#080c1c;border:1px solid currentColor;border-radius:99px;font-size:12px;font-weight:800;padding:1px 9px}
.blue .no{color:#7fb0ff}.vio .no{color:#c4a8ff}.ppl .no{color:#5eead4}
.arrow{display:flex;align-items:center;color:#52608f;font-size:24px;font-weight:900}
.legend{display:flex;gap:16px;flex-wrap:wrap;margin-top:12px;font-size:14px;color:#aeb9df}
.dot{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.banner{margin-top:12px;background:linear-gradient(90deg,#3a0f1a,#161024);border:1px solid #7a2a3d;border-radius:14px;padding:12px 16px;font-size:17px;color:#ffd1d1}
.banner b{color:#fff}
ul{list-style:none}li{font-size:15.5px;line-height:1.3;margin:4px 0;color:#c4cdee;padding-left:22px;position:relative}
li:before{content:"";position:absolute;left:2px;top:8px;width:9px;height:9px;border-radius:2px;background:currentColor;opacity:.9}
.red li:before{background:#ff6b6b}.grn li:before{background:#34d399}
.verdict{display:inline-block;font-size:13px;font-weight:900;letter-spacing:1.5px;border-radius:6px;padding:3px 9px;margin-left:8px;vertical-align:2px}
.v-no{background:#ff5d5d;color:#2b0710}.v-ok{background:#34d399;color:#05261c}
.stack{display:flex;flex-wrap:wrap;gap:9px}
.grp{flex:1;min-width:0}.grp .gt{font-size:12px;letter-spacing:1.8px;font-weight:800;color:#7e8cc0;margin-bottom:7px}
.tech{display:inline-flex;align-items:center;gap:8px;background:#10172f;border:1px solid #222c55;border-radius:10px;padding:5px 10px;margin:0 6px 6px 0}.stackgrid{display:flex;gap:26px}.stackgrid>div{flex:1}
.tech b{font-size:14px;color:#fff}.tech i{font-size:12px;color:#8e9bd0;font-style:normal}
.lg{width:20px;height:20px;flex:none}
.mono{display:inline-flex;width:22px;height:22px;border:1.5px solid;border-radius:6px;align-items:center;justify-content:center;font-size:10px;font-weight:900}
.stat{flex:1;background:#10172f;border:1px solid #222c55;border-radius:16px;padding:12px 14px}
.stat .n{font-size:35px;font-weight:900;line-height:1}.stat .l{font-size:14px;color:#aeb9df;margin-top:6px;line-height:1.3}
.foot{margin-top:18px;display:flex;justify-content:space-between;align-items:flex-end;gap:20px}
.foot .tag{font-size:21px;font-weight:800;line-height:1.25;color:#fff;max-width:700px}.foot .tag span{color:#ffd166}
.foot .meta{font-size:13px;color:#7e8cc0;text-align:right;line-height:1.5}
.note{font-size:12.5px;color:#7e8cc0;margin-top:8px;line-height:1.4}
"""

def flow():
    def step(cls, no, title, body, tags=""):
        return f'<div class="card step {cls}"><span class="no">{no}</span><h3>{title}</h3><p>{body}</p>{tags}</div>'
    arrow = '<div class="arrow">&#10140;</div>'
    r1 = '<div class="row">' + step("blue", "1  RULES", "Data contracts &amp; quality gates", "Schema, grain and point-in-time checks. PII classified. Leaky columns stripped before any model sees data.") + arrow + step("blue", "2  RULES", "Deterministic controls", "SHA-256 collateral gate. Correct paid / DSO logic. POD-anchored 30-day SLA state machine. Cash policy engine.") + arrow + step("vio", "3  ML MODELS", "In-VPC scoring", "LightGBM late-delivery and fraud scorers. Quantile ATM forecast. SHAP reason codes on every score.") + '</div>'
    r2 = '<div class="row" style="margin-top:14px">' + step("ppl", "4  HUMANS", "Exception queues", "Underwriter and fraud-analyst queues. Low-confidence extraction goes to a person, never straight through.") + arrow + step("blue", "5  RULES", "Governance", "MRM sign-off bound to the model hash. Drift monitoring. Incident, then a human-activated fallback.") + arrow + step("blue", "6  SOFTWARE", "Dashboard &amp; API", "Token auth and roles. Append-only audit trail. Alerts to a webhook. 18-stop truck routes.") + '</div>'
    legend = ('<div class="legend"><span><i class="dot" style="background:#4f86f7"></i>Deterministic rules</span><span><i class="dot" style="background:#9b7bff"></i>ML model (explainable)</span>'
              '<span><i class="dot" style="background:#34d399"></i>Human decision</span><span><i class="dot" style="background:#ff5d5d"></i>LLM making a decision: none</span></div>')
    return r1 + r2 + legend

def whynot():
    red = ('<div class="card red"><h3>One frontier-LLM copilot (RFC-042)<span class="verdict v-no">VETOED</span></h3><ul>'
           '<li>200 to 2,000 ms per call</li><li>$3k to $15k per month (RFC estimate)</li>'
           '<li>Raw customer rows leave the VPC</li><li>Stochastic answers, no reproducible reason code</li></ul></div>')
    grn = ('<div class="card grn"><h3>Rules + in-VPC LightGBM + people<span class="verdict v-ok">SHIPPED</span></h3><ul>'
           '<li>1 to 50 ms per call (12.8 ms p99 measured, with SHAP)</li><li>$30 to $50 per month (RFC estimate)</li>'
           '<li>Data stays in the perimeter</li><li>Same input, same answer, exact reasons</li></ul></div>')
    banner = ('<div class="banner"><b>Proof in the code:</b> a control scans every scoring, funding and dispatch module and raises a CRITICAL finding if one imports an LLM or network client. '
              '<b>Where AI does belong:</b> explainable forecasting and scoring models, and bounded extraction that only turns text into fields and sends doubt to a person.</div>')
    return '<div class="row">' + red + grn + '</div>' + banner

def problems():
    c = lambda cls, t, n, b: f'<div class="card {cls}"><h3>{t}</h3><div class="n">{n}</div><p>{b}</p></div>'
    return ('<div class="row">' + c("red", "Same invoice, financed twice", "223", "overdue invoices re-used collateral already financed. BI reported 100% paid; the real rate was 65.45%.")
            + c("red", "A clock that started too early", "11.7%", "of the 30-day activation SLA burned before the POS kit even arrived (3.5 days on average).")
            + c("red", "97% accuracy, zero insight", "97.2%", "is what a model that flags nothing scores on fraud. Accuracy was the wrong target.")
            + c("red", "Idle cash and empty ATMs", "31%", "of loaded cash sat idle, yet 93 of 120 ATMs ran dry at least once on a weekend.") + '</div>'
            + '<div class="banner"><b>Root cause: not a lack of AI.</b> Missing business controls, wrong data semantics, no event capture and no feedback loop.</div>')

def results():
    s = lambda col, n, l: f'<div class="stat"><div class="n" style="color:{col}">{n}</div><div class="l">{l}</div></div>'
    return ('<div class="row">' + s("#7fb0ff", "223", "duplicate-collateral invoices blocked before funding, by a deterministic hash gate")
            + s("#5eead4", "13.4% to 4.3%", "weekend ATM stockouts (q95 forecast vs flat 30-day average)")
            + s("#ffd166", "30.7% to 14.7%", "excess idle ATM cash, same comparison")
            + s("#c4a8ff", "12.8 ms", "p99 live fraud score, including SHAP reasons") + '</div>'
            + '<div class="note">All figures come from the repo\'s own test run on a fictional training dataset. Fraud recall (99.3%) is not evidence of production accuracy: that data is perfectly separable. '
              '273 automated tests pass.</div>')

def stack():
    g = lambda title, items: f'<div class="grp"><div class="gt">{title}</div>{items}</div>'
    fe = chip("nextdotjs", "#ffffff", "Next.js 16") + chip("react", "#61DAFB", "React 19") + chip("typescript", "#5aa0ff", "TypeScript")
    be = chip("python", "#ffd43b", "Python 3.12") + chip("fastapi", "#2fd1c0", "FastAPI") + chip("pydantic", "#ff5b8d", "Pydantic") + textchip("Uvicorn", "ASGI", "#9fb0e8") + textchip("psycopg 3", "driver", "#9fb0e8")
    ml = (chip("postgresql", "#6e95ff", "PostgreSQL", "16 / Neon 18") + chip("pandas", "#b7a8ff", "pandas") + chip("numpy", "#4DABCF", "NumPy") + chip("scikitlearn", "#F7931E", "scikit-learn", "quantile, k-means")
          + textchip("LightGBM", "gradient boosting", "#7ee787") + textchip("SHAP", "reason codes", "#ff9ecb"))
    ops = chip("pytest", "#4cc2ff", "pytest", "273 tests") + chip("uv", "#de7ff0", "uv") + chip("github", "#ffffff", "GitHub") + chip("vercel", "#ffffff", "Vercel", "Services") + chip("neon", "#00E599", "Neon", "hosted Postgres")
    return '<div class="stackgrid"><div>' + g("FRONTEND", fe) + g("BACKEND", be) + '</div><div>' + g("DATA &amp; ML", ml) + g("QUALITY &amp; DELIVERY", ops) + '</div></div>'

def page(full):
    out = [f'<!doctype html><meta charset="utf-8"><style>{CSS}</style><div id="poster">',
           '<span class="pill">PROJECT MERIDIAN &middot; BFSI &middot; FORWARD-DEPLOYED ENGINEERING</span>',
           '<h1>NOT EVERY PROBLEM<br>NEEDS AN AI CHATBOT.</h1>',
           '<div class="sub">The CTO proposed <b>one LLM copilot</b> to score fraud, credit and cash. Model risk vetoed it. We shipped a <b>governed workflow</b> instead: rules where answers must be exact, models where patterns matter, people where accountability lives.</div>']
    if full:
        out += ['<h2>WHAT WAS ACTUALLY BROKEN</h2>', problems()]
    out += ['<h2>THE WORKFLOW WE BUILT: &ldquo;VERIFY-THEN-FUND&rdquo;</h2>', flow(), '<h2>WHY NOT A CHATBOT?</h2>', whynot()]
    if full:
        out += ['<h2>WHAT IT DELIVERED (VERIFIED IN THE REPO)</h2>', results()]
    out += ['<h2>THE TECH STACK, ONLY WHAT IS ACTUALLY IN THE CODE</h2>', stack(),
            '<div class="foot"><div class="tag">The smartest AI decision is knowing<br><span>where not to put an LLM.</span></div>'
            '<div class="meta">Built from the real repo<br>github.com/mansur3/Project_Meridian_Apex<br>#FDE #BFSI #ResponsibleAI #ExplainableAI</div></div></div>']
    return "".join(out)

(HERE / "infographic_feed.html").write_text(page(False), encoding="utf-8")
(HERE / "infographic_full.html").write_text(page(True), encoding="utf-8")
print("wrote infographic_feed.html and infographic_full.html")
