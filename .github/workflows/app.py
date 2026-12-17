"""Insights Pymes — MVP web: sube tus datos y recibe limpieza, dashboard, insights y pronóstico.

Ejecutar en local:   streamlit run app.py
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pandas as pd
import streamlit as st

from motor import analisis, calidad, graficos, informe, insights, perfilado, plantilla, pronostico, semanal
from motor.insights import num

st.set_page_config(page_title="Insights Pymes", page_icon="📊", layout="wide")
RAIZ = Path(__file__).parent
DEMOS = {
    "Minimercado La Esquina · ventas (empresa ficticia)": ("minimercado_la_esquina_ventas.csv", "Minimercado La Esquina"),
    "C.C. Fontanar · afluencia por acceso (piloto)": ("fontanar_afluencia_accesos.csv", "C.C. Fontanar"),
    "C.C. Fontanar · tickets de mesa de ayuda TI (piloto)": ("fontanar_tickets_ti.csv", "C.C. Fontanar · Mesa de ayuda TI"),
}
NOMBRE_ROL = {"fecha": "📅 Fecha", "medida": "🔢 Medida (se suma)", "categoria": "🏷️ Categoría", "id": "🆔 Identificador",
              "texto": "📝 Texto libre", "personal": "🔒 Dato personal", "ignorar": "⛔ Ignorar"}
ROL_DE_NOMBRE = {v: k for k, v in NOMBRE_ROL.items()}
CONTAR = "(contar registros)"

st.markdown("""<style>
div[data-testid="stMetricValue"]{font-size:1.6rem}
.insight{border-left:4px solid #2a78d6;background:#f5f8fd;border-radius:8px;padding:.7rem 1rem;margin:.4rem 0 .8rem}
.insight b{color:#1f1e1c}.insight p{margin:.3rem 0 0;color:#3a3936}
.alerta{border-left-color:#eb6834;background:#fdf4ef}.calidad{border-left-color:#898781;background:#f6f5f2}
</style>""", unsafe_allow_html=True)


# ------------------------------------------------------------------ carga y procesamiento (con caché)
@st.cache_data(show_spinner=False)
def hojas_del_excel(contenido: bytes, nombre: str):
    return perfilado.listar_hojas(contenido, nombre)


@st.cache_data(show_spinner=False)
def cargar(contenido: bytes, nombre: str, hoja: str | None):
    df = perfilado.leer_archivo(contenido, nombre, hoja)
    return df, perfilado.detectar_roles(df)


@st.cache_data(show_spinner=False)
def excel_acoplado(df: pd.DataFrame, roles: dict, sug: dict, empresa: str, hoja: str | None):
    return plantilla.excel_acoplado(df, roles, sug, empresa, hoja)


@st.cache_data(show_spinner=False)
def procesar(df: pd.DataFrame, roles: dict, fecha: str | None):
    diag = calidad.diagnosticar(df, roles)
    limpio, log = calidad.limpiar(df, roles, fecha)
    return diag, limpio, log


@st.cache_data(show_spinner=False)
def calcular_pronostico(serie: pd.Series):
    return pronostico.pronosticar(serie)


# ------------------------------------------------------------------ barra lateral: datos
with st.sidebar:
    st.title("📊 Insights Pymes")
    st.caption("Tu departamento de datos externo: sube un Excel o CSV y recibe un análisis en español.")
    origen = st.radio("Datos", ["Usar un demo", "Subir mi archivo"], horizontal=True)
    if origen == "Usar un demo":
        demo = st.selectbox("Demo", list(DEMOS))
        archivo, empresa_def = DEMOS[demo]
        contenido, nombre = (RAIZ / "demos" / archivo).read_bytes(), archivo
    else:
        subido = st.file_uploader("Archivo Excel o CSV", type=["csv", "xlsx", "xls"])
        if not subido:
            st.info("Sube tu Excel tal como lo tienes: la plataforma busca la tabla, entiende las columnas y te dice "
                    "qué le falta. Si empiezas desde cero, descarga un formato de ejemplo.")
            tipo = st.selectbox("Formato de ejemplo", ["ventas", "inventario", "tickets"], format_func=str.capitalize)
            st.download_button("⬇️ Descargar formato de ejemplo (Excel)", plantilla.formato_ideal_excel(tipo),
                               file_name=f"formato_insights_pymes_{tipo}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            st.stop()
        contenido, nombre, empresa_def = subido.getvalue(), subido.name, Path(subido.name).stem.replace("_", " ").title()
    empresa = st.text_input("Nombre de la empresa", empresa_def)
    hoja, hojas = None, []
    if nombre.lower().endswith((".xlsx", ".xls", ".xlsm")):
        try:
            hojas = hojas_del_excel(contenido, nombre)
        except Exception:
            hojas = []
        if len(hojas) > 1:
            opciones = [h["hoja"] for h in hojas] + [perfilado.TODAS]
            etiquetas = {h["hoja"]: f"{h['hoja']} · {h['filas']} filas" for h in hojas}
            hoja = st.selectbox("Hoja del Excel", opciones, format_func=lambda h: etiquetas.get(h, h),
                                help="Se elige sola la hoja con más datos. «Todas las hojas» las une en una tabla con la columna «Hoja».")

try:
    df_raw, roles_auto = cargar(contenido, nombre, hoja)
except Exception as e:  # archivo dañado o formato raro
    st.error(f"No se pudo leer el archivo: {e}")
    st.stop()
if df_raw.empty:
    st.error("El archivo no tiene filas.")
    st.stop()

clave = hashlib.md5(contenido + str(hoja).encode()).hexdigest()[:10]
if st.session_state.get("clave") != clave:
    st.session_state.clave = clave
    st.session_state.roles = dict(roles_auto)
roles = st.session_state.roles
sug0 = perfilado.sugerir_principales(df_raw, roles)
diag, df, log = procesar(df_raw, roles, sug0["fecha"])
roles_limpios = {c: r for c, r in roles.items() if c in df.columns}
sug = perfilado.sugerir_principales(df, roles_limpios)

with st.sidebar:
    st.divider()
    pagina = st.radio("Ir a", ["1 · Datos y calidad", "2 · Dashboard", "3 · Insights y pronóstico", "4 · Alertas de la semana", "5 · Informe"])
    st.divider()
    with st.expander("Ajustes del análisis", expanded=False):
        fechas = [c for c, r in roles_limpios.items() if r == "fecha"]
        medidas = [c for c, r in roles_limpios.items() if r == "medida"]
        cats = [c for c, r in roles_limpios.items() if r == "categoria"]
        fecha = st.selectbox("Columna de fecha", fechas or ["(sin fecha)"], index=fechas.index(sug["fecha"]) if sug["fecha"] in fechas else 0)
        fecha = None if fecha == "(sin fecha)" else fecha
        op_med = [CONTAR] + medidas
        medida = st.selectbox("¿Qué se mide?", op_med, index=op_med.index(sug["medida"]) if sug["medida"] in op_med else 0)
        medida = None if medida == CONTAR else medida
        categorias = st.multiselect("Categorías para analizar", cats, default=sug["categorias"][:3], placeholder="Elige columnas")
    st.caption("🔒 Los datos se procesan en memoria y no se guardan. Los datos personales se anonimizan.")

etiqueta = medida or "Registros"
dinero = perfilado.es_dinero(medida)


def q(x: float) -> str:
    return f"$ {num(x)}" if dinero else num(x)


def ofrecer_excel_acoplado(texto_boton: str = "⬇️ Descargar mi Excel acoplado", tipo: str = "secondary"):
    """Botón para descargar los datos del usuario en el formato de la plataforma, con las columnas que faltan."""
    st.download_button(texto_boton, excel_acoplado(df_raw, roles, sug0, empresa, hoja if hoja != perfilado.TODAS else "Todas las hojas"),
                       file_name=f"{Path(nombre).stem}_acoplado.xlsx", type=tipo,
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       help="Tus mismos datos, ordenados como los lee la plataforma, con columnas nuevas en amarillo para llenar.")


serie = analisis.serie_diaria(df, fecha, medida) if fecha else None
st.title(empresa)

# ================================================================== 1. DATOS Y CALIDAD
if pagina.startswith("1"):
    st.subheader("1 · Datos y calidad")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Filas recibidas", num(diag["filas"]), border=True)
    c2.metric("Columnas", diag["columnas"], border=True)
    c3.metric("Filas duplicadas", num(diag["duplicados"]), border=True)
    c4.metric("Completitud", f"{num(diag['completitud_pct'], 1)} %", border=True)

    if len(hojas) > 1:
        st.caption(f"Tu Excel tiene {len(hojas)} hojas con datos. Estoy analizando "
                   f"«{hoja if hoja != perfilado.TODAS else 'todas las hojas unidas'}»; puedes cambiarla en la barra lateral.")
    dg = plantilla.diagnostico(df_raw, roles, sug0, hoja)
    with st.container(border=True):
        st.markdown("#### 🧭 Qué entendió la plataforma de tu archivo")
        cols = st.columns(3)
        for col_ui, r in zip(cols, dg["requisitos"]):
            if r["ok"]:
                col_ui.success(f"**{r['requisito']}**  \n✓ «{r['columna']}»  \nHabilita: {r['habilita']}.")
            else:
                col_ui.warning(f"**{r['requisito']}**  \n✗ No la encontré. Sugerencia: agrega «{r['sugerida']}».  \n{r['ayuda']}")
        if dg["faltan"]:
            st.markdown(f"Con lo que tiene tu archivo ya puedes ver el tablero y los hallazgos. Para un análisis completo, "
                        f"descarga tu **Excel acoplado**: trae tus mismos datos en el orden que lee la plataforma y "
                        f"{len(dg['faltan'])} columna(s) nueva(s) en amarillo para llenar. Llénalas y vuelve a subirlo.")
            ofrecer_excel_acoplado(tipo="primary")
        else:
            st.markdown("Tu archivo tiene todo lo necesario para el análisis completo.")
            ofrecer_excel_acoplado("⬇️ Descargar mi Excel en formato de la plataforma")
        if dg["mejoras"]:
            with st.expander(f"Otras mejoras recomendadas ({len(dg['mejoras'])})"):
                for m in dg["mejoras"]:
                    st.markdown(f"- {m}")

    t1, t2, t3 = st.tabs(["Columnas detectadas", "Limpieza realizada", "Vista previa"])
    with t1:
        st.caption("La plataforma reconoce sola qué es cada columna. Si algo no cuadra, cambia el rol y todo se recalcula.")
        tabla = pd.DataFrame([{"Columna": c["columna"], "Rol": NOMBRE_ROL[c["rol"]], "Vacíos": f"{num(c['vacios_pct'], 1)} %",
                               "Ejemplo": str(df_raw[c["columna"]].dropna().iloc[0])[:40] if df_raw[c["columna"]].notna().any() else "",
                               "Problema encontrado": c["problema"] or "—"} for c in diag["por_columna"]])
        editada = st.data_editor(tabla, hide_index=True, disabled=["Columna", "Vacíos", "Ejemplo", "Problema encontrado"],
                                 column_config={"Rol": st.column_config.SelectboxColumn("Rol", options=list(NOMBRE_ROL.values()), required=True)},
                                 key=f"roles_{clave}", height=36 * (len(tabla) + 1) + 4)
        nuevos = {r["Columna"]: ROL_DE_NOMBRE[r["Rol"]] for _, r in editada.iterrows()}
        if nuevos != roles:
            st.session_state.roles = nuevos
            st.rerun()
    with t2:
        for linea in log:
            st.markdown(f"- {linea}")
        st.caption(f"Tabla limpia: {num(len(df))} filas × {df.shape[1]} columnas.")
        st.download_button("⬇️ Descargar datos limpios (CSV)", df.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"{Path(nombre).stem}_limpio.csv", mime="text/csv")
    with t3:
        st.dataframe(df_raw.head(200), hide_index=True)

# ================================================================== 2. DASHBOARD
elif pagina.startswith("2"):
    st.subheader("2 · Dashboard")
    if not fecha:
        st.info("Tu archivo no tiene fechas, así que este tablero muestra cómo se reparten tus registros. "
                "Para ver tendencias, alertas y pronóstico, agrega una fecha con tu Excel acoplado.")
        d = df
        if categorias:
            filtro = st.multiselect(f"Filtrar por {categorias[0]}", sorted(d[categorias[0]].dropna().astype(str).unique()), placeholder="Todas")
            if filtro:
                d = d[d[categorias[0]].astype(str).isin(filtro)]
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Registros", num(len(d)), border=True)
        m2.metric(f"Total ({etiqueta})" if medida else "Columnas con datos", q(analisis.valores(d, medida).sum()) if medida else d.shape[1], border=True)
        m3.metric("Completitud", f"{num(d.notna().mean().mean() * 100, 1)} %", border=True)
        if categorias:
            top = d[categorias[0]].value_counts()
            m4.metric(f"{categorias[0]} con más registros", str(top.index[0])[:22] if len(top) else "—",
                      f"{num(top.iloc[0])} registros" if len(top) else None, delta_color="off", border=True)
        def pareto_sin_vacios(cat):
            dd = d[d[cat].astype(str) != "Sin dato"]
            return graficos.pareto(analisis.pareto(dd if len(dd) else d, cat, medida), cat, etiqueta)
        if categorias:
            a, b = st.columns(2)
            a.plotly_chart(pareto_sin_vacios(categorias[0]), config={"displaylogo": False})
            if len(categorias) > 1:
                cat_b = b.selectbox("Comparar por", categorias[1:], label_visibility="collapsed")
                b.plotly_chart(pareto_sin_vacios(cat_b), config={"displaylogo": False})
            st.caption("Las gráficas no cuentan las celdas vacías («Sin dato»).")
        st.plotly_chart(graficos.completitud(d), config={"displaylogo": False})
        ofrecer_excel_acoplado("⬇️ Agregar fechas y valores: descargar mi Excel acoplado")
        st.stop()
    f1, f2 = st.columns([1, 2])
    dmin, dmax = df[fecha].min().date(), df[fecha].max().date()
    rango = f1.date_input("Periodo", (dmin, dmax), min_value=dmin, max_value=dmax, format="DD/MM/YYYY")
    d = df
    if isinstance(rango, tuple) and len(rango) == 2:
        d = d[(d[fecha].dt.date >= rango[0]) & (d[fecha].dt.date <= rango[1])]
    if categorias:
        filtro = f2.multiselect(f"Filtrar por {categorias[0]}", sorted(d[categorias[0]].dropna().unique()), placeholder="Todas")
        if filtro:
            d = d[d[categorias[0]].isin(filtro)]
    if d.empty:
        st.warning("No hay datos con esos filtros.")
        st.stop()
    s = analisis.serie_diaria(d, fecha, medida)
    k = analisis.kpis(s)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric(f"Total ({etiqueta})", q(k["total"]), border=True)
    m2.metric("Promedio por día", q(k["promedio_dia"]), border=True)
    if "ultimas_4" in k:
        m3.metric("Últimas 4 semanas", q(k["ultimas_4"]), f"{num(k['variacion_pct'], 1)} % vs. 4 anteriores", border=True)
    m4.metric("Día más fuerte", k.get("mejor_dia", "—"),
              f"{num(k['ratio_mejor_peor'], 1)} veces el {k['peor_dia']}" if "ratio_mejor_peor" in k else None,
              delta_color="off", border=True)
    freq, nombre_freq = analisis.granularidad(s)
    st.plotly_chart(graficos.tendencia(s, etiqueta, freq, nombre_freq), config={"displaylogo": False})
    a, b = st.columns(2)
    a.plotly_chart(graficos.por_dia_semana(s, etiqueta), config={"displaylogo": False})
    if categorias:
        cat_p = b.selectbox("Pareto por", categorias, label_visibility="collapsed")
        b.plotly_chart(graficos.pareto(analisis.pareto(d, cat_p, medida), cat_p, etiqueta), config={"displaylogo": False})
        cat_t = st.selectbox("Evolución por", categorias, index=0)
        st.plotly_chart(graficos.por_categoria_en_el_tiempo(d, fecha, cat_t, medida, freq, etiqueta), config={"displaylogo": False})

# ================================================================== 3. INSIGHTS Y PRONÓSTICO
elif pagina.startswith("3"):
    st.subheader("3 · Insights y pronóstico")
    pron = calcular_pronostico(serie) if serie is not None else None
    lista = insights.generar(df, fecha, medida, categorias, diag, pron)
    clave_ia = os.environ.get("ANTHROPIC_API_KEY")
    try:
        clave_ia = clave_ia or st.secrets.get("ANTHROPIC_API_KEY")
    except Exception:
        pass
    if clave_ia:
        if st.button("✨ Generar resumen ejecutivo con IA", type="primary"):
            with st.spinner("Redactando…"):
                st.session_state[f"ia_{clave}"] = insights.resumen_ia(lista[:8], f"empresa {empresa}, análisis de {etiqueta}", clave_ia)
        if st.session_state.get(f"ia_{clave}"):
            st.info(st.session_state[f"ia_{clave}"])
    else:
        st.caption("Resumen con IA desactivado: se activa al configurar una clave ANTHROPIC_API_KEY (ver README). "
                   "Los hallazgos de abajo se calculan sin IA.")
    col_a, col_b = st.columns(2)
    for i, ins in enumerate(lista[:10]):
        clase = "alerta" if ins["tipo"] == "alerta" else "calidad" if ins["tipo"] == "calidad" else ""
        (col_a if i % 2 == 0 else col_b).markdown(
            f"<div class='insight {clase}'><b>{informe.ICONO.get(ins['tipo'], '•')} {ins['titulo']}</b><p>{ins['texto']}</p></div>",
            unsafe_allow_html=True)
    st.divider()
    st.markdown("#### 🔮 Pronóstico de las próximas 4 semanas")
    if pron is None:
        st.info("Para pronosticar se necesitan al menos 12 semanas de datos diarios con fecha.")
    else:
        p1, p2, p3 = st.columns(3)
        p1.metric("Total esperado", q(pron["pronostico"]["pronostico"].sum()), border=True)
        p2.metric("Error en datos pasados (MAPE)", f"{num(pron['mape'][pron['modelo']], 1)} %",
                  "confiable" if pron["confiable"] else "orientativo", delta_color="normal" if pron["confiable"] else "inverse", border=True)
        p3.metric("Modelo elegido", "Regresión estacional" if pron["modelo"] == "regresion" else "Ingenuo (semana anterior)", border=True)
        st.plotly_chart(graficos.pronostico(serie, pron, etiqueta), config={"displaylogo": False})
        with st.expander("¿Cómo se validó? (backtesting)"):
            st.caption("El modelo se entrenó varias veces ocultándole 4 semanas y se midió cuánto se equivocó en cada una.")
            st.dataframe(pron["backtesting"].rename(columns={"ventana": "Semanas ocultas", "ingenuo": "MAPE ingenuo %",
                                                             "regresion": "MAPE regresión %"}).round(1), hide_index=True)
        tabla = pron["pronostico"].assign(fecha=lambda x: x["fecha"].dt.strftime("%Y-%m-%d")).round(0)
        st.download_button("⬇️ Descargar pronóstico (CSV)", tabla.to_csv(index=False).encode("utf-8-sig"),
                           file_name="pronostico_4_semanas.csv", mime="text/csv")

# ================================================================== 4. ALERTAS DE LA SEMANA
elif pagina.startswith("4"):
    st.subheader("4 · Alertas de la semana")
    if not fecha:
        st.warning("Las alertas comparan semanas, así que necesitan una columna de fecha. "
                   "Descarga tu Excel acoplado: ya trae la columna de fecha lista para llenar.")
        ofrecer_excel_acoplado(tipo="primary")
        st.stop()
    st.caption("Compara la última semana completa (lunes a domingo) con el promedio de las 4 anteriores. "
               "Ajusta los umbrales a lo que para tu negocio es una señal de alarma.")
    with st.expander("⚙️ Umbrales de alerta", expanded=False):
        u1, u2, u3 = st.columns(3)
        umbr = semanal.Umbrales(
            caida_total_pct=u1.slider("Caída total (%)", 5, 50, 15),
            subida_total_pct=u2.slider("Subida total (%)", 10, 100, 25),
            caida_categoria_pct=u3.slider("Caída por categoría (%)", 10, 60, 20))
    pron = calcular_pronostico(serie)
    r = semanal.resumir(df, fecha, medida, categorias, umbr, pron)
    if r is None:
        st.info("Se necesitan al menos 5 semanas de datos para comparar.")
        st.stop()
    k1, k2, k3, k4 = st.columns(4)
    k1.metric(f"Semana {r.desde:%d/%m}–{r.hasta:%d/%m}", q(r.total), border=True)
    k2.metric("vs. promedio 4 semanas", f"{num(r.variacion_pct, 1)} %", f"{num(r.variacion_pct, 1)} %", border=True)
    k3.metric("Mejor día", r.mejor_dia[0].capitalize(), border=True)
    k4.metric("Próxima semana (pronóstico)", q(r.proxima_semana) if r.proxima_semana else "—", border=True)
    st.markdown(f"#### Alertas ({len(r.alertas)})")
    if not r.alertas:
        st.success("✅ Sin alertas esta semana con los umbrales actuales.")
    for a in r.alertas:
        (st.error if a["nivel"] == "alta" else st.warning)(f"**{a['titulo']}** — {a['detalle']}")
    if r.top is not None:
        st.markdown(f"#### Por {r.top.index.name}")
        t = pd.DataFrame({"Esta semana": r.top["semana"].map(q), "Promedio 4 semanas": r.top["promedio_4"].map(q),
                          "Variación": r.top["variacion_pct"].map(lambda v: "—" if pd.isna(v) else f"{'+' if v >= 0 else ''}{num(v, 1)} %")},
                         index=r.top.index)
        st.dataframe(t)
    st.download_button("⬇️ Descargar informe semanal (HTML)", semanal.informe_html(empresa, r, medida).encode("utf-8"),
                       file_name=f"informe_semanal_{r.desde:%Y-%m-%d}.html", mime="text/html", type="primary")
    st.caption("Este mismo informe se genera solo cada lunes a las 7:00 a. m. (GitHub Actions) y se puede enviar por correo a los responsables.")

# ================================================================== 5. INFORME
else:
    st.subheader("5 · Informe para el gerente")
    if not fecha:
        st.warning("El informe del periodo necesita una columna de fecha. Mientras tanto puedes ver el tablero y los hallazgos; "
                   "para el informe completo, llena la fecha en tu Excel acoplado y vuelve a subirlo.")
        ofrecer_excel_acoplado(tipo="primary")
        st.stop()
    pron = calcular_pronostico(serie)
    lista = insights.generar(df, fecha, medida, categorias, diag, pron)
    k = analisis.kpis(serie)
    freq, nombre_freq = analisis.granularidad(serie)
    figs = [graficos.tendencia(serie, etiqueta, freq, nombre_freq), graficos.por_dia_semana(serie, etiqueta)]
    if categorias:
        figs.append(graficos.pareto(analisis.pareto(df, categorias[0], medida), categorias[0], etiqueta))
    if pron:
        figs.append(graficos.pronostico(serie, pron, etiqueta))
    html_inf = informe.generar(empresa, k, lista[:10], figs, log, st.session_state.get(f"ia_{clave}"), etiqueta, dinero)
    st.markdown("Un informe de una página con los indicadores, los hallazgos y las gráficas interactivas. "
                "Se abre en cualquier navegador y se puede imprimir como PDF o enviar por correo.")
    st.download_button("⬇️ Descargar informe (HTML)", html_inf.encode("utf-8"), type="primary",
                       file_name=f"informe_{empresa.lower().replace(' ', '_').replace('·', '')}.html", mime="text/html")
    with st.expander("Vista previa"):
        st.components.v1.html(html_inf, height=900, scrolling=True)
