import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
import io

# ── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="DSD Tracker",
    page_icon="🚛",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
  [data-testid="stAppViewContainer"] { background: #0f1117; }
  [data-testid="stSidebar"] { background: #161a26; }
  [data-testid="stSidebar"] * { color: #e8eaf0 !important; }
  h1, h2, h3 { color: #e8eaf0 !important; }
  .metric-card {
    background: #1e2130; border-radius: 12px; padding: 16px 20px;
    border-top: 2px solid; margin-bottom: 8px;
  }
  .metric-card.total  { border-color: #4f8ef7; }
  .metric-card.red    { border-color: #e05252; }
  .metric-card.amber  { border-color: #e8a848; }
  .metric-card.green  { border-color: #4caf82; }
  .metric-card.gray   { border-color: #6b7280; }
  .metric-lbl { font-size: 11px; color: #8b92a5; text-transform: uppercase; letter-spacing: 1px; }
  .metric-val { font-size: 28px; font-weight: 700; margin: 4px 0 2px; }
  .metric-val.red   { color: #e05252; }
  .metric-val.amber { color: #e8a848; }
  .metric-val.green { color: #4caf82; }
  .metric-val.blue  { color: #4f8ef7; }
  .metric-sub { font-size: 11px; color: #6b7280; }
  .badge-red   { background:#3d1a1a; color:#e05252; border:1px solid #5c2020;
                 padding:2px 10px; border-radius:20px; font-size:11px; font-weight:600; }
  .badge-amber { background:#3d2e0a; color:#e8a848; border:1px solid #5c420f;
                 padding:2px 10px; border-radius:20px; font-size:11px; font-weight:600; }
  .badge-green { background:#0d2e1a; color:#4caf82; border:1px solid #1a5c35;
                 padding:2px 10px; border-radius:20px; font-size:11px; font-weight:600; }
  div[data-testid="stDataFrame"] { background: #1e2130 !important; }
  .stButton button {
    background: #4f8ef7; color: white; border: none;
    border-radius: 8px; font-weight: 500;
  }
  .stButton button:hover { background: #3a7ae8; }
</style>
""", unsafe_allow_html=True)


# ── Helpers ───────────────────────────────────────────────────────────────────
def get_status(weeks_since: int) -> str:
    if weeks_since <= 1:  return "ok"
    if weeks_since <= 3:  return "riesgo"
    return "critico"

def status_label(s: str) -> str:
    return {"ok": "✅ Ok", "riesgo": "⚠️ En riesgo", "critico": "🔴 Crítico"}[s]

def status_sort(s: str) -> int:
    return {"critico": 0, "riesgo": 1, "ok": 2}[s]

def weeks_since_last(row: pd.Series, week_cols: list) -> int:
    for i in range(len(week_cols) - 1, -1, -1):
        if row[week_cols[i]] > 0:
            return len(week_cols) - 1 - i
    return len(week_cols)

def mini_hist(row: pd.Series, week_cols: list, n: int = 12) -> str:
    last_n = week_cols[-n:]
    bars = []
    for w in last_n:
        bars.append("■" if row[w] > 0 else "□")
    return "".join(bars)

def build_email(prov: str, tienda: str, semanas: int, remitente: str) -> str:
    sem_txt = "Sin visita registrada en el año" if semanas >= 20 else f"{semanas} semana{'s' if semanas > 1 else ''} sin visita"
    hoy = datetime.today().strftime("%d/%m/%Y")
    return f"""Estimado proveedor {prov},

Le informamos que la tienda "{tienda}" presenta {sem_txt} registrada en nuestro sistema al día de hoy ({hoy}).

Conforme a la frecuencia de visita semanal acordada, solicitamos confirmar a la brevedad:

  • Fecha compromiso de próxima visita
  • Motivo del incumplimiento

Este caso queda registrado en su historial de cumplimiento DSD y será considerado en la próxima revisión comercial.

Agradecemos su pronta atención.

{remitente}
Equipo de Compras DSD"""


def send_email(to: str, subject: str, body: str, cfg: dict) -> bool:
    try:
        msg = MIMEMultipart()
        msg["From"]    = cfg["usuario"]
        msg["To"]      = to
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain", "utf-8"))

        with smtplib.SMTP(cfg["servidor"], cfg["puerto"]) as server:
            server.ehlo()
            server.starttls()
            server.login(cfg["usuario"], cfg["password"])
            server.sendmail(cfg["usuario"], to, msg.as_string())
        return True
    except Exception as e:
        st.error(f"Error al enviar email: {e}")
        return False


# ── Process uploaded file ─────────────────────────────────────────────────────
@st.cache_data
def process_file(file_bytes: bytes) -> tuple[pd.DataFrame, list]:
    df_raw = pd.read_excel(io.BytesIO(file_bytes), header=1)

    week_cols = [c for c in df_raw.columns if isinstance(c, int) or
                 (isinstance(c, str) and c.isdigit() and len(c) == 6)]
    week_cols = sorted(week_cols, key=lambda x: int(x))

    for w in week_cols:
        df_raw[w] = pd.to_numeric(df_raw[w], errors="coerce").fillna(0)

    prov_col   = next((c for c in df_raw.columns if "PROVEEDOR" in str(c).upper()
                       and "HOMOLOG" not in str(c).upper()), None)
    tienda_col = next((c for c in df_raw.columns if "Sucursal" in str(c) or
                       "SUCURSAL" in str(c).upper()), None)
    dist_col   = next((c for c in df_raw.columns if "DISTRITO" in str(c).upper()), None)
    tipo_col   = next((c for c in df_raw.columns if "TIPO" in str(c).upper()), None)
    fmt_col    = next((c for c in df_raw.columns if "Formato" in str(c) or
                       "FORMATO" in str(c).upper()), None)

    df = pd.DataFrame({
        "Proveedor": df_raw[prov_col].astype(str),
        "Tienda":    df_raw[tienda_col].astype(str) if tienda_col else "",
        "Distrito":  df_raw[dist_col].astype(str)   if dist_col  else "",
        "Tipo":      df_raw[tipo_col].astype(str)    if tipo_col  else "",
        "Formato":   df_raw[fmt_col].astype(str)     if fmt_col   else "",
    })

    for w in week_cols:
        df[w] = df_raw[w].values

    df["semanas_sin_visita"] = df.apply(
        lambda r: weeks_since_last(r, week_cols), axis=1)
    df["status"]  = df["semanas_sin_visita"].apply(get_status)
    df["historial"] = df.apply(lambda r: mini_hist(r, week_cols), axis=1)

    def last_visit_label(row):
        for w in reversed(week_cols):
            if row[w] > 0:
                return f"S{str(w)[4:6]}/{str(w)[:4]}"
        return "Sin registro"
    df["ultima_visita"] = df.apply(last_visit_label, axis=1)
    df["sort_key"]  = df["status"].apply(status_sort)
    df = df.sort_values(["sort_key", "semanas_sin_visita"], ascending=[True, False])

    return df, week_cols


def weekly_trend(df_raw_bytes: bytes, week_cols: list) -> pd.DataFrame:
    df_raw = pd.read_excel(io.BytesIO(df_raw_bytes), header=1)
    for w in week_cols:
        df_raw[w] = pd.to_numeric(df_raw[w], errors="coerce").fillna(0)

    results = []
    for i, curr_w in enumerate(week_cols):
        past = week_cols[:i+1]
        counts = {"ok": 0, "riesgo": 0, "critico": 0}
        for _, row in df_raw.iterrows():
            last = next((past[j] for j in range(len(past)-1, -1, -1)
                         if row[past[j]] > 0), None)
            ws = (i - past.index(last)) if last else i + 1
            counts[get_status(ws)] += 1
        results.append({"semana": f"S{str(curr_w)[4:6]}", **counts})
    return pd.DataFrame(results)


# ── SIDEBAR ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### 🚛 DSD Tracker")
    st.markdown("---")

    uploaded = st.file_uploader(
        "📂 Cargar archivo semanal",
        type=["xlsx", "xls"],
        help="Sube tu archivo de abasto DSD. La app recalcula todo automáticamente."
    )

    st.markdown("---")
    st.markdown("**⚙️ Configuración de alertas**")

    with st.expander("📧 Configurar email", expanded=False):
        st.caption("Credenciales para envío automático de notificaciones")
        email_servidor  = st.selectbox("Servidor", ["smtp.gmail.com", "smtp.office365.com"])
        email_puerto    = st.number_input("Puerto", value=587, step=1)
        email_usuario   = st.text_input("Tu email", placeholder="compras@empresa.com")
        email_password  = st.text_input("Contraseña / App password", type="password",
                                        help="Gmail: usa App Password, no tu contraseña normal")
        email_remitente = st.text_input("Nombre remitente", placeholder="Equipo Compras DSD")
        email_cfg_ok    = all([email_usuario, email_password, email_remitente])
        if email_cfg_ok:
            st.success("✓ Email configurado")
        else:
            st.info("Completa los campos para activar envío automático")

    st.markdown("---")
    st.caption(f"Semana actual: **{datetime.today().isocalendar()[1]}**")
    st.caption(f"Actualizado: {datetime.today().strftime('%d/%m/%Y')}")


# ── MAIN ──────────────────────────────────────────────────────────────────────
st.title("📦 Dashboard de Abasto DSD")

if uploaded is None:
    st.info("👈 Carga tu archivo Excel semanal desde el panel izquierdo para comenzar.")
    st.markdown("""
    **Formato esperado del archivo:**
    - Columnas: `Proveedor`, `Sucursal`, `Distrito`, `Tipo`, `Formato`
    - Columnas de semanas en formato `YYYYWW` (ej. `202601`, `202602`...)
    - Celdas: `0` = sin surtido, `> 0` = hubo compra
    """)
    st.stop()

# Load & process
file_bytes = uploaded.read()
df, week_cols = process_file(file_bytes)
curr_week = str(week_cols[-1])
n_total   = len(df)
n_critico = (df.status == "critico").sum()
n_riesgo  = (df.status == "riesgo").sum()
n_ok      = (df.status == "ok").sum()

st.caption(f"Semana actual: **{curr_week}**  ·  {n_total:,} combinaciones proveedor-tienda")

# ── METRICS ──────────────────────────────────────────────────────────────────
c1, c2, c3, c4, c5 = st.columns(5)
with c1:
    st.markdown(f"""<div class="metric-card total">
      <div class="metric-lbl">Total</div>
      <div class="metric-val blue">{n_total:,}</div>
      <div class="metric-sub">combinaciones</div></div>""", unsafe_allow_html=True)
with c2:
    st.markdown(f"""<div class="metric-card red">
      <div class="metric-lbl">🔴 Crítico</div>
      <div class="metric-val red">{n_critico:,}</div>
      <div class="metric-sub">≥ 4 sem sin visita</div></div>""", unsafe_allow_html=True)
with c3:
    st.markdown(f"""<div class="metric-card amber">
      <div class="metric-lbl">🟡 En riesgo</div>
      <div class="metric-val amber">{n_riesgo:,}</div>
      <div class="metric-sub">2–3 sem sin visita</div></div>""", unsafe_allow_html=True)
with c4:
    st.markdown(f"""<div class="metric-card green">
      <div class="metric-lbl">🟢 Ok</div>
      <div class="metric-val green">{n_ok:,}</div>
      <div class="metric-sub">≤ 1 sem sin visita</div></div>""", unsafe_allow_html=True)
with c5:
    pct_ok = n_ok / n_total * 100 if n_total else 0
    st.markdown(f"""<div class="metric-card gray">
      <div class="metric-lbl">Cobertura</div>
      <div class="metric-val blue">{pct_ok:.0f}%</div>
      <div class="metric-sub">al corriente</div></div>""", unsafe_allow_html=True)

st.markdown("---")

# ── TREND CHART ───────────────────────────────────────────────────────────────
with st.spinner("Calculando tendencia semanal..."):
    trend = weekly_trend(file_bytes, week_cols)

fig = go.Figure()
fig.add_trace(go.Scatter(
    x=trend.semana, y=trend.critico,
    name="🔴 Crítico (≥4 sem)", mode="lines+markers",
    line=dict(color="#e05252", width=2),
    marker=dict(size=4), fill="tozeroy",
    fillcolor="rgba(224,82,82,0.08)"
))
fig.add_trace(go.Scatter(
    x=trend.semana, y=trend.riesgo,
    name="🟡 En riesgo (2-3 sem)", mode="lines+markers",
    line=dict(color="#e8a848", width=2),
    marker=dict(size=4), fill="tozeroy",
    fillcolor="rgba(232,168,72,0.06)"
))
fig.add_trace(go.Scatter(
    x=trend.semana, y=trend.ok,
    name="🟢 Ok (≤1 sem)", mode="lines+markers",
    line=dict(color="#4caf82", width=2),
    marker=dict(size=4)
))
fig.update_layout(
    title="Evolución de casos por semana",
    paper_bgcolor="#1e2130", plot_bgcolor="#1e2130",
    font=dict(color="#8b92a5", family="monospace", size=11),
    legend=dict(orientation="h", yanchor="bottom", y=-0.3,
                bgcolor="rgba(0,0,0,0)"),
    margin=dict(l=0, r=0, t=40, b=10),
    xaxis=dict(gridcolor="rgba(255,255,255,0.04)"),
    yaxis=dict(gridcolor="rgba(255,255,255,0.04)"),
    hovermode="x unified",
    height=300
)
st.plotly_chart(fig, use_container_width=True)

st.markdown("---")

# ── FILTERS ───────────────────────────────────────────────────────────────────
st.subheader("📋 Tracker de combinaciones")

col_f1, col_f2, col_f3, col_f4 = st.columns([2, 2, 2, 2])
col_f1, col_f2, col_f3, col_f4, col_f5 = st.columns([2, 2, 2, 2, 2])
with col_f1:
    filtro_status = st.selectbox("Estatus", ["Todos", "🔴 Crítico", "🟡 En riesgo", "🟢 Ok"])
with col_f2:
    proveedores = ["Todos"] + sorted(df.Proveedor.unique().tolist())
    filtro_prov = st.selectbox("Proveedor", proveedores)
with col_f3:
    distritos = ["Todos"] + sorted(df.Distrito.unique().tolist())
    filtro_dist = st.selectbox("Distrito", distritos)
with col_f4:
    tiendas = ["Todas"] + sorted(df.Tienda.unique().tolist())
    filtro_tienda = st.selectbox("Tienda", tiendas)
with col_f5:
    filtro_busq = st.text_input("🔍 Buscar", placeholder="Proveedor o tienda...")

# Apply filters
dff = df.copy()
if filtro_status == "🔴 Crítico":   dff = dff[dff.status == "critico"]
if filtro_status == "🟡 En riesgo": dff = dff[dff.status == "riesgo"]
if filtro_status == "🟢 Ok":        dff = dff[dff.status == "ok"]
if filtro_prov != "Todos":          dff = dff[dff.Proveedor == filtro_prov]
if filtro_dist != "Todos":          dff = dff[dff.Distrito == filtro_dist]
if filtro_tienda != "Todas":        dff = dff[dff.Tienda == filtro_tienda]
if filtro_busq:
    dff = dff[dff.Tienda.str.contains(filtro_busq, case=False, na=False)]

st.caption(f"Mostrando **{len(dff):,}** de {n_total:,} combinaciones")

# Display table
display_df = dff[["Proveedor","Tienda","Distrito","Tipo","ultima_visita","semanas_sin_visita","status","historial"]].copy()
display_df.columns = ["Proveedor","Tienda","Distrito","Tipo","Última visita","Sem. sin visita","Estatus","Últ. 12 sem"]
display_df["Estatus"] = display_df["Estatus"].map({
    "critico": "🔴 Crítico (≥4s)",
    "riesgo":  "🟡 En riesgo (2-3s)",
    "ok":      "🟢 Ok (≤1s)"
})
st.dataframe(
    display_df,
    use_container_width=True,
    height=400,
    hide_index=True,
    column_config={
        "Sem. sin visita": st.column_config.NumberColumn(format="%d sem"),
        "Últ. 12 sem":     st.column_config.TextColumn(width="medium"),
    }
)

# ── EXPORT ────────────────────────────────────────────────────────────────────
csv = dff[["Proveedor","Tienda","Distrito","Tipo","ultima_visita","semanas_sin_visita","status","historial"]].to_csv(index=False)
st.download_button(
    "⬇️ Exportar CSV (filtro actual)",
    data=csv, file_name=f"dsd_tracker_{curr_week}.csv", mime="text/csv"
)

st.markdown("---")

# ── NOTIFICACIONES ────────────────────────────────────────────────────────────
st.subheader("📨 Notificar proveedores críticos")

criticos_df = df[df.status == "critico"].copy()

if len(criticos_df) == 0:
    st.success("¡Sin casos críticos esta semana! 🎉")
else:
    st.markdown(f"Hay **{len(criticos_df):,}** combinaciones críticas. "
                f"Selecciona las que quieres notificar:")

    # Selector de casos a notificar
    criticos_df["label"] = criticos_df.apply(
        lambda r: f"{r.Proveedor} → {r.Tienda} ({r.semanas_sin_visita} sem)", axis=1)

    col_n1, col_n2 = st.columns([3, 1])
    with col_n1:
        seleccionados = st.multiselect(
            "Selecciona combinaciones a notificar",
            options=criticos_df.label.tolist(),
            default=criticos_df.label.tolist()[:5],
            help="Puedes seleccionar todas o solo algunas"
        )
    with col_n2:
        email_destino = st.text_input(
            "Email del proveedor",
            placeholder="proveedor@empresa.com",
            help="En producción esto vendría del catálogo de proveedores"
        )

    if seleccionados:
        sel_df = criticos_df[criticos_df.label.isin(seleccionados)]

        # Preview del primer mensaje
        with st.expander("👁️ Vista previa del mensaje", expanded=True):
            row0 = sel_df.iloc[0]
            preview = build_email(
                row0.Proveedor, row0.Tienda,
                row0.semanas_sin_visita,
                email_remitente if 'email_remitente' in dir() else "Equipo Compras DSD"
            )
            st.text_area("Mensaje (editable antes de enviar):", value=preview, height=240)

        # Botón de envío
        if not email_cfg_ok:
            st.warning("⚙️ Configura tu email en el panel izquierdo para activar el envío automático.")
        elif not email_destino:
            st.warning("Ingresa el email del proveedor para continuar.")
        else:
            if st.button(f"📨 Enviar {len(seleccionados)} notificación(es)", type="primary"):
                cfg = {
                    "servidor": email_servidor,
                    "puerto":   int(email_puerto),
                    "usuario":  email_usuario,
                    "password": email_password
                }
                enviados, fallidos = 0, 0
                prog = st.progress(0, text="Enviando notificaciones...")
                for i, (_, row) in enumerate(sel_df.iterrows()):
                    body    = build_email(row.Proveedor, row.Tienda,
                                          row.semanas_sin_visita, email_remitente)
                    subject = f"[URGENTE] Tienda sin visita — {row.Tienda}"
                    ok = send_email(email_destino, subject, body, cfg)
                    if ok: enviados += 1
                    else:  fallidos += 1
                    prog.progress((i+1)/len(sel_df),
                                  text=f"Enviando {i+1} de {len(sel_df)}...")

                prog.empty()
                if enviados:
                    st.success(f"✅ {enviados} notificación(es) enviada(s) correctamente.")
                if fallidos:
                    st.error(f"❌ {fallidos} notificación(es) fallaron. Revisa la configuración de email.")
