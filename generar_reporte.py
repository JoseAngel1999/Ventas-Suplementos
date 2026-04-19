#!/usr/bin/env python3
"""
Generador de Reportes Diarios — Ventas Suplementos
Analiza el día anterior, genera dashboard HTML y crea borrador en Gmail.
"""

import os
import sys
import json
import base64
import logging
from datetime import datetime, timedelta
from pathlib import Path
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import pandas as pd

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("/home/user/Ventas-Suplementos/reporte.log"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger(__name__)

BASE_DIR       = Path("/home/user/Ventas-Suplementos")
SALES_FILE     = BASE_DIR / "ventas_suplementos.csv"
REPORTS_DIR    = BASE_DIR / "Reportes diarios"
GMAIL_TO       = "joseangel@joseangelai.com"
CREDENTIALS    = BASE_DIR / "credentials.json"
TOKEN_FILE     = BASE_DIR / "token.json"


# ─── Data ────────────────────────────────────────────────────────────────────

def load_data() -> pd.DataFrame:
    df = pd.read_csv(SALES_FILE)
    df["Fecha"] = pd.to_datetime(df["Fecha"], format="%d/%m/%Y")
    return df


def resolve_target_date(df: pd.DataFrame) -> pd.Timestamp:
    yesterday = pd.Timestamp(datetime.now().date() - timedelta(days=1))
    if yesterday in df["Fecha"].values:
        return yesterday
    most_recent = df["Fecha"].max()
    log.warning("Sin datos para ayer (%s). Usando fecha más reciente: %s", yesterday.date(), most_recent.date())
    return most_recent


# ─── Metrics ─────────────────────────────────────────────────────────────────

def metrics_for(df: pd.DataFrame, date: pd.Timestamp) -> dict | None:
    day = df[df["Fecha"] == date]
    if day.empty:
        return None

    by_product  = day.groupby("Producto")
    by_category = day.groupby("Categoría")

    best_product     = by_product["Cantidad"].sum().idxmax()
    best_product_qty = int(by_product["Cantidad"].sum().max())

    return {
        "date":             date,
        "total_sales":      round(float(day["Total (€)"].sum()), 2),
        "num_transactions": len(day),
        "avg_ticket":       round(float(day["Total (€)"].mean()), 2),
        "unique_clients":   int(day["Cliente"].nunique()),
        "best_product":     best_product,
        "best_product_qty": best_product_qty,
        "best_category":    by_category["Total (€)"].sum().idxmax(),
        "products_sold":    {k: round(float(v), 2) for k, v in by_product["Total (€)"].sum().items()},
        "categories_sold":  {k: round(float(v), 2) for k, v in by_category["Total (€)"].sum().items()},
        "payment_methods":  day["Método de Pago"].value_counts().to_dict(),
    }


def prev_metrics(df: pd.DataFrame, target: pd.Timestamp) -> dict | None:
    earlier = df[df["Fecha"] < target]["Fecha"].unique()
    if len(earlier) == 0:
        return None
    return metrics_for(df, max(earlier))


# ─── Executive Summary ────────────────────────────────────────────────────────

def executive_summary(cur: dict, prev: dict | None) -> tuple[list[str], list[str]]:
    if prev is None:
        return ["Primer día con datos registrados — sin comparativa disponible"], []

    improvements, regressions = [], []

    def _compare(label: str, cur_val: float, prev_val: float, unit: str = "€", fmt: str = ".2f"):
        diff = cur_val - prev_val
        pct  = (diff / prev_val * 100) if prev_val else 0
        sign = "+" if diff > 0 else ""
        change = f"{sign}{diff:{fmt}}{unit}  ({sign}{pct:.1f}%)"
        if diff > 0:
            improvements.append(f"{label}: {change}")
        elif diff < 0:
            regressions.append(f"{label}: {change}")

    _compare("Ventas totales",   cur["total_sales"],      prev["total_sales"])
    _compare("Ticket medio",     cur["avg_ticket"],       prev["avg_ticket"])
    _compare("Transacciones",    cur["num_transactions"], prev["num_transactions"], unit="", fmt="d")
    _compare("Clientes únicos",  cur["unique_clients"],   prev["unique_clients"],  unit="", fmt="d")

    return improvements, regressions


# ─── HTML Dashboard ───────────────────────────────────────────────────────────

_PALETTE = ["#e94560", "#0f3460", "#533483", "#4ade80", "#f59e0b",
            "#06b6d4", "#ec4899", "#8b5cf6", "#f97316"]

def _li(items: list[str], cls: str) -> str:
    if not items:
        return "<li>—</li>"
    return "\n".join(f'<li class="{cls}">{i}</li>' for i in items)


def build_dashboard(cur: dict, prev: dict | None, improvements: list, regressions: list, now: datetime) -> str:
    date_es   = cur["date"].strftime("%d/%m/%Y")
    gen_ts    = now.strftime("%d/%m/%Y a las %H:%M")

    p_sales  = prev["total_sales"]      if prev else 0
    p_ticket = prev["avg_ticket"]       if prev else 0
    p_tx     = prev["num_transactions"] if prev else 0

    def _delta_html(cur_val: float, prev_val: float, unit: str = "€", fmt: str = ".2f") -> str:
        if not prev_val:
            return ""
        diff = cur_val - prev_val
        sign = "+" if diff >= 0 else ""
        cls  = "positive" if diff >= 0 else "negative"
        arrow = "▲" if diff >= 0 else "▼"
        return f'<div class="kpi-change {cls}">{arrow} {sign}{diff:{fmt}}{unit}</div>'

    prod_labels = json.dumps(list(cur["products_sold"].keys()))
    prod_vals   = json.dumps(list(cur["products_sold"].values()))
    cat_labels  = json.dumps(list(cur["categories_sold"].keys()))
    cat_vals    = json.dumps(list(cur["categories_sold"].values()))
    pay_labels  = json.dumps(list(cur["payment_methods"].keys()))
    pay_vals    = json.dumps(list(cur["payment_methods"].values()))
    palette     = json.dumps(_PALETTE)

    improvements_html = _li(improvements, "improvement")
    regressions_html  = _li(regressions,  "regression")

    delta_sales  = _delta_html(cur["total_sales"],      p_sales)
    delta_ticket = _delta_html(cur["avg_ticket"],       p_ticket)
    delta_tx     = _delta_html(cur["num_transactions"], p_tx, unit="", fmt="d")

    # NOTE: All CSS/JS curly braces are literal — not Python f-string placeholders
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1.0">
  <title>Reporte de Ventas — {date_es}</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ font-family: "Segoe UI", Tahoma, sans-serif; background: #0f0f1a; color: #dde; }}

    /* Header */
    header {{ background: linear-gradient(135deg,#1a1a2e,#16213e,#0f3460); padding: 28px 40px; border-bottom: 3px solid #e94560; }}
    header h1 {{ font-size: 1.8rem; color: #fff; }}
    header p  {{ color: #99a; margin-top: 4px; font-size: .9rem; }}

    /* Layout */
    main {{ max-width: 1400px; margin: 0 auto; padding: 28px 20px; }}

    /* KPI cards */
    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit,minmax(200px,1fr)); gap: 18px; margin-bottom: 28px; }}
    .kpi {{ background: linear-gradient(135deg,#1a1a2e,#16213e); border: 1px solid #2a2a4a; border-radius: 12px; padding: 22px; position: relative; overflow: hidden; }}
    .kpi::before {{ content:""; position:absolute; top:0; left:0; right:0; height:3px; background: linear-gradient(90deg,#e94560,#0f3460); }}
    .kpi-label {{ font-size: .75rem; color: #778; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 6px; }}
    .kpi-value {{ font-size: 1.9rem; font-weight: 700; color: #fff; }}
    .kpi-sub   {{ font-size: .8rem; color: #99a; margin-top: 4px; }}
    .kpi-change {{ font-size: .82rem; font-weight: 600; margin-top: 5px; }}
    .kpi-change.positive {{ color: #4ade80; }}
    .kpi-change.negative {{ color: #f87171; }}

    /* Charts */
    .charts-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-bottom: 28px; }}
    .chart-card {{ background: #1a1a2e; border: 1px solid #2a2a4a; border-radius: 12px; padding: 22px; }}
    .chart-card h3 {{ font-size: .82rem; color: #99a; text-transform: uppercase; letter-spacing: .5px; margin-bottom: 16px; }}
    .chart-wrap {{ position: relative; height: 270px; }}

    /* Summary */
    .summary-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-bottom: 28px; }}
    .summary {{ background: #1a1a2e; border: 1px solid #2a2a4a; border-radius: 12px; padding: 22px; }}
    .summary h3 {{ font-size: .95rem; font-weight: 600; margin-bottom: 14px; }}
    .summary.ok h3 {{ color: #4ade80; }}
    .summary.bad h3 {{ color: #f87171; }}
    .summary ul {{ list-style: none; }}
    .summary li {{ padding: 7px 0; border-bottom: 1px solid #2a2a4a; font-size: .88rem; }}
    .summary li:last-child {{ border-bottom: none; }}
    li.improvement {{ color: #86efac; }}
    li.regression  {{ color: #fca5a5; }}

    footer {{ text-align: center; padding: 18px; color: #445; font-size: .78rem; border-top: 1px solid #2a2a4a; }}

    @media(max-width:768px) {{ .charts-grid,.summary-grid {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>

<header>
  <h1>&#128202; Dashboard de Ventas &mdash; {date_es}</h1>
  <p>Generado el {gen_ts} &nbsp;·&nbsp; Ventas Suplementos</p>
</header>

<main>

  <!-- KPIs -->
  <div class="kpi-grid">
    <div class="kpi">
      <div class="kpi-label">Total Ventas</div>
      <div class="kpi-value">{cur["total_sales"]:.2f}&euro;</div>
      <div class="kpi-sub">Anterior: {p_sales:.2f}&euro;</div>
      {delta_sales}
    </div>
    <div class="kpi">
      <div class="kpi-label">Ticket Medio</div>
      <div class="kpi-value">{cur["avg_ticket"]:.2f}&euro;</div>
      <div class="kpi-sub">Anterior: {p_ticket:.2f}&euro;</div>
      {delta_ticket}
    </div>
    <div class="kpi">
      <div class="kpi-label">Transacciones</div>
      <div class="kpi-value">{cur["num_transactions"]}</div>
      <div class="kpi-sub">Anterior: {p_tx}</div>
      {delta_tx}
    </div>
    <div class="kpi">
      <div class="kpi-label">Producto Estrella</div>
      <div class="kpi-value" style="font-size:1.15rem">{cur["best_product"]}</div>
      <div class="kpi-sub">{cur["best_product_qty"]} unidades</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Clientes &Uacute;nicos</div>
      <div class="kpi-value">{cur["unique_clients"]}</div>
      <div class="kpi-sub">Categor&iacute;a top: {cur["best_category"]}</div>
    </div>
  </div>

  <!-- Charts -->
  <div class="charts-grid">
    <div class="chart-card">
      <h3>Ventas por Producto (&euro;)</h3>
      <div class="chart-wrap"><canvas id="cProducts"></canvas></div>
    </div>
    <div class="chart-card">
      <h3>Ventas por Categor&iacute;a (&euro;)</h3>
      <div class="chart-wrap"><canvas id="cCategories"></canvas></div>
    </div>
    <div class="chart-card">
      <h3>M&eacute;todos de Pago</h3>
      <div class="chart-wrap"><canvas id="cPayment"></canvas></div>
    </div>
    <div class="chart-card">
      <h3>Comparativa con D&iacute;a Anterior</h3>
      <div class="chart-wrap"><canvas id="cComparison"></canvas></div>
    </div>
  </div>

  <!-- Executive Summary -->
  <div class="summary-grid">
    <div class="summary ok">
      <h3>&#10003; Lo que ha mejorado</h3>
      <ul>{improvements_html}</ul>
    </div>
    <div class="summary bad">
      <h3>&#9888; Lo que ha empeorado</h3>
      <ul>{regressions_html}</ul>
    </div>
  </div>

</main>

<footer>Ventas Suplementos &nbsp;·&nbsp; Reporte Diario Automatizado &nbsp;·&nbsp; {now.year}</footer>

<script>
(function () {{
  const DARK = {{ color: "#99a" }};
  const GRID = {{ color: "#2a2a4a" }};
  const axisOpts = {{
    ticks: DARK,
    grid:  GRID
  }};
  const legendOpts = {{ labels: DARK }};

  // Bar: products
  new Chart(document.getElementById("cProducts"), {{
    type: "bar",
    data: {{
      labels: {prod_labels},
      datasets: [{{ label: "€", data: {prod_vals}, backgroundColor: "#e94560", borderRadius: 5 }}]
    }},
    options: {{
      responsive: true, maintainAspectRatio: false,
      plugins: {{ legend: legendOpts }},
      scales: {{ x: axisOpts, y: axisOpts }}
    }}
  }});

  // Doughnut: categories
  new Chart(document.getElementById("cCategories"), {{
    type: "doughnut",
    data: {{
      labels: {cat_labels},
      datasets: [{{ data: {cat_vals}, backgroundColor: {palette} }}]
    }},
    options: {{
      responsive: true, maintainAspectRatio: false,
      plugins: {{ legend: legendOpts }}
    }}
  }});

  // Pie: payment methods
  new Chart(document.getElementById("cPayment"), {{
    type: "pie",
    data: {{
      labels: {pay_labels},
      datasets: [{{ data: {pay_vals}, backgroundColor: ["#e94560","#0f3460","#533483"] }}]
    }},
    options: {{
      responsive: true, maintainAspectRatio: false,
      plugins: {{ legend: legendOpts }}
    }}
  }});

  // Grouped bar: comparison
  new Chart(document.getElementById("cComparison"), {{
    type: "bar",
    data: {{
      labels: ["Ventas (€)", "Ticket Medio (€)", "Transacciones"],
      datasets: [
        {{ label: "Día anterior", data: [{p_sales}, {p_ticket}, {p_tx}], backgroundColor: "#0f3460", borderRadius: 5 }},
        {{ label: "Hoy",          data: [{cur["total_sales"]}, {cur["avg_ticket"]}, {cur["num_transactions"]}], backgroundColor: "#e94560", borderRadius: 5 }}
      ]
    }},
    options: {{
      responsive: true, maintainAspectRatio: false,
      plugins: {{ legend: legendOpts }},
      scales: {{ x: axisOpts, y: axisOpts }}
    }}
  }});
}})();
</script>
</body>
</html>"""


# ─── Save ─────────────────────────────────────────────────────────────────────

def save_dashboard(html: str, now: datetime) -> Path:
    folder = REPORTS_DIR / now.strftime("%Y-%m-%d")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "dashboard.html"
    path.write_text(html, encoding="utf-8")
    log.info("Dashboard guardado en: %s", path)
    return path


# ─── Gmail Draft ──────────────────────────────────────────────────────────────

def create_gmail_draft(cur: dict, prev: dict | None, improvements: list, regressions: list, now: datetime) -> bool:
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError:
        log.error("Librerías de Google no instaladas. Ejecuta: pip install -r requirements.txt")
        return False

    SCOPES = ["https://www.googleapis.com/auth/gmail.compose"]

    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDENTIALS_FILE.exists():
                log.error("No se encontró credentials.json. Ejecuta primero setup_gmail_auth.py")
                return False
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json())

    service = build("gmail", "v1", credentials=creds)

    date_es  = cur["date"].strftime("%d/%m/%Y")
    p_sales  = prev["total_sales"]  if prev else 0
    p_ticket = prev["avg_ticket"]   if prev else 0

    imp_text  = "\n".join(f"  • {i}" for i in improvements)  or "  • Sin cambios positivos"
    reg_text  = "\n".join(f"  • {r}" for r in regressions)   or "  • Sin caídas detectadas"
    dash_path = REPORTS_DIR / now.strftime("%Y-%m-%d") / "dashboard.html"

    body = f"""Resumen de Ventas — {date_es}
{'=' * 50}

MÉTRICAS CLAVE
──────────────
  Total Ventas     : {cur['total_sales']:.2f}€  (anterior: {p_sales:.2f}€)
  Ticket Medio     : {cur['avg_ticket']:.2f}€  (anterior: {p_ticket:.2f}€)
  Transacciones    : {cur['num_transactions']}
  Clientes únicos  : {cur['unique_clients']}
  Producto estrella: {cur['best_product']} ({cur['best_product_qty']} uds)
  Categoría top    : {cur['best_category']}

LO QUE HA MEJORADO ✅
─────────────────────
{imp_text}

LO QUE HA EMPEORADO ⚠️
──────────────────────
{reg_text}

{'=' * 50}
Dashboard: {dash_path}
Generado automáticamente · Ventas Suplementos
"""

    msg = MIMEMultipart()
    msg["To"]      = GMAIL_TO
    msg["From"]    = GMAIL_TO
    msg["Subject"] = f"Reporte de Ventas — {date_es}"
    msg.attach(MIMEText(body, "plain", "utf-8"))

    raw   = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    draft = service.users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
    log.info("Borrador de Gmail creado: %s", draft["id"])
    return True


# ─── Main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    now = datetime.now()
    log.info("=== Inicio generación de reporte — %s ===", now.strftime("%Y-%m-%d %H:%M"))

    df      = load_data()
    target  = resolve_target_date(df)
    cur     = metrics_for(df, target)

    if cur is None:
        log.error("Sin datos para la fecha %s", target)
        sys.exit(1)

    prev              = prev_metrics(df, target)
    improvements, regressions = executive_summary(cur, prev)

    html          = build_dashboard(cur, prev, improvements, regressions, now)
    dashboard_path = save_dashboard(html, now)
    gmail_ok      = create_gmail_draft(cur, prev, improvements, regressions, now)

    print("\n✅ Reporte generado")
    print(f"   Dashboard : {dashboard_path}")
    print(f"   Gmail     : {'✓ Borrador creado' if gmail_ok else '✗ Revisar credenciales (ver setup_gmail_auth.py)'}")


if __name__ == "__main__":
    main()
