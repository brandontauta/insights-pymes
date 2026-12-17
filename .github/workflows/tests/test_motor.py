"""Pruebas de calidad del motor (WBS 5.1). Cada prueba indica el criterio del Plan de Calidad que verifica.

Ejecutar:  python -m pytest -v
"""
import io
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from motor import analisis, calidad, informe, insights, perfilado, pronostico, semanal  # noqa: E402

DEMOS = RAIZ / "demos"


def preparar(nombre):
    df = perfilado.leer_archivo((DEMOS / nombre).read_bytes(), nombre)
    roles = perfilado.detectar_roles(df)
    s0 = perfilado.sugerir_principales(df, roles)
    limpio, log = calidad.limpiar(df, roles, s0["fecha"])
    sug = perfilado.sugerir_principales(limpio, {c: r for c, r in roles.items() if c in limpio.columns})
    return df, roles, limpio, log, sug


@pytest.fixture(scope="module")
def tienda():
    return preparar("minimercado_la_esquina_ventas.csv")


@pytest.fixture(scope="module")
def tickets():
    return preparar("fontanar_tickets_ti.csv")


@pytest.fixture(scope="module")
def afluencia():
    return preparar("fontanar_afluencia_accesos.csv")


# ---------------------------------------------------------------- lectura y formatos
@pytest.mark.parametrize("texto, esperado", [("$ 1.234.567", 1234567), ("1.234,5", 1234.5), ("12,5", 12.5),
                                             ("1,234,567.25", 1234567.25), ("-92820.0", -92820), ("COP 2.500", 2500)])
def test_numeros_en_formato_colombiano_e_ingles(texto, esperado):
    """Lectura: los valores en pesos con punto de miles se interpretan bien."""
    assert perfilado.a_numero(pd.Series([texto])).iloc[0] == pytest.approx(esperado)


def test_fechas_iso_y_dia_primero():
    """Lectura: 30/11/2026 y 2026-11-30 son la misma fecha (no se confunde día con mes)."""
    f1 = perfilado.a_fecha(pd.Series(["30/11/2026", "01/12/2026"]))
    f2 = perfilado.a_fecha(pd.Series(["2026-11-30", "2026-12-01"]))
    assert list(f1) == list(f2)
    assert f1.iloc[1].month == 12


def test_lee_csv_con_punto_y_coma_y_latin1():
    """Lectura: archivos exportados desde Excel en Windows (separador ; y codificación latin-1)."""
    contenido = "Fecha;Sede;Valor\n01/11/2026;Chía;1.500\n02/11/2026;Bogotá;2.000\n".encode("latin-1")
    df = perfilado.leer_archivo(contenido, "ventas.csv")
    assert list(df.columns) == ["Fecha", "Sede", "Valor"] and df.loc[0, "Sede"] == "Chía"


def test_lee_excel():
    """Lectura: archivos .xlsx."""
    buf = io.BytesIO()
    pd.DataFrame({"fecha": pd.date_range("2026-01-01", periods=5), "ventas": [1, 2, 3, 4, 5]}).to_excel(buf, index=False)
    df = perfilado.leer_archivo(buf.getvalue(), "datos.xlsx")
    assert perfilado.detectar_roles(df) == {"fecha": "fecha", "ventas": "medida"}


# ---------------------------------------------------------------- detección de columnas
def test_roles_tienda(tienda):
    _, roles, *_ = tienda
    assert roles["Fecha"] == "fecha" and roles["Valor venta"] == "medida" and roles["Categoría"] == "categoria"


def test_roles_tickets_detecta_datos_personales(tickets):
    _, roles, *_ = tickets
    assert roles["correo_solicitante"] == "personal" and roles["solicitante"] == "personal"
    assert roles["id_ticket"] == "id" and roles["descripcion"] == "texto"


# ---------------------------------------------------------------- limpieza (criterios del Plan de Calidad)
@pytest.mark.parametrize("demo", ["minimercado_la_esquina_ventas.csv", "fontanar_tickets_ti.csv", "fontanar_afluencia_accesos.csv"])
def test_duplicados_despues_de_limpiar(demo):
    """Plan de Calidad: duplicados ≤ 0,5 % → tras la limpieza deben ser 0."""
    _, _, limpio, *_ = preparar(demo)
    assert limpio.duplicated().sum() == 0


def test_categorias_unificadas(tienda):
    """Calidad: 'LÁCTEOS', 'lácteos ' y 'Lácteos' quedan como una sola categoría (8 en total)."""
    _, _, limpio, *_ = tienda
    assert limpio["Categoría"].nunique() == 8 and limpio["Sede"].nunique() == 3


def test_cero_datos_personales(tickets):
    """Plan de Calidad (Ley 1581): 0 registros con correos, celulares o cédulas en la base analítica."""
    _, _, limpio, *_ = tickets
    texto = limpio.astype("object").fillna("").astype(str).agg(" ".join, axis=1)
    assert not texto.str.contains(perfilado.RE_CORREO.pattern, regex=True).any()
    assert not texto.str.contains(perfilado.RE_TELEFONO.pattern, regex=True).any()
    assert not texto.str.contains(perfilado.RE_DOCUMENTO.pattern, regex=True).any()


@pytest.mark.parametrize("demo", ["minimercado_la_esquina_ventas.csv", "fontanar_afluencia_accesos.csv"])
def test_completitud_campos_clave(demo):
    """Plan de Calidad: completitud de campos clave (fecha y medida) ≥ 98 %."""
    _, _, limpio, _, sug = preparar(demo)
    assert limpio[[sug["fecha"], sug["medida"]]].notna().all(axis=1).mean() >= 0.98


# ---------------------------------------------------------------- análisis
def test_pareto_suma_100(tienda):
    _, _, limpio, _, sug = tienda
    p = analisis.pareto(limpio, "Categoría", sug["medida"])
    assert p["pct"].sum() == pytest.approx(100) and p["pct_acum"].iloc[-1] == pytest.approx(100)
    assert p.loc[p["vital"], "pct"].sum() >= 80


def test_detecta_la_caida_de_carnes(tienda):
    """Insights: el demo tiene una caída real de Carnes desde noviembre; la plataforma debe encontrarla sola."""
    _, _, limpio, _, sug = tienda
    lista = insights.generar(limpio, sug["fecha"], sug["medida"], sug["categorias"])
    assert any("Carnes cae" in i["titulo"] for i in lista)


# ---------------------------------------------------------------- pronóstico
@pytest.mark.parametrize("demo", ["minimercado_la_esquina_ventas.csv", "fontanar_afluencia_accesos.csv"])
def test_mape_dentro_del_umbral(demo):
    """Plan de Calidad: MAPE del pronóstico ≤ 12 % en datos que el modelo no vio (backtesting)."""
    _, _, limpio, _, sug = preparar(demo)
    p = pronostico.pronosticar(analisis.serie_diaria(limpio, sug["fecha"], sug["medida"]))
    assert p is not None and p["mape"][p["modelo"]] <= 12
    assert len(p["pronostico"]) == 28 and (p["pronostico"]["minimo"] <= p["pronostico"]["pronostico"]).all()


def test_historia_corta_no_pronostica():
    """Robustez: con menos de 12 semanas no se inventa un pronóstico."""
    s = pd.Series(np.arange(30, dtype=float) + 10, index=pd.date_range("2026-01-01", periods=30))
    assert pronostico.pronosticar(s) is None


# ---------------------------------------------------------------- alertas e informes
def test_alerta_de_caida(afluencia):
    """Alertas: si la última semana cae 40 %, debe salir una alerta alta."""
    _, _, limpio, _, sug = afluencia
    d = limpio.copy()
    lunes, domingo = semanal.ultima_semana_completa(d, sug["fecha"])
    en_sem = (d[sug["fecha"]] >= lunes) & (d[sug["fecha"]] <= domingo)
    d[sug["medida"]] = d[sug["medida"]].astype(float)
    d.loc[en_sem, sug["medida"]] *= 0.6
    r = semanal.resumir(d, sug["fecha"], sug["medida"], sug["categorias"])
    assert r.desde.dayofweek == 0 and r.hasta.dayofweek == 6
    assert any(a["nivel"] == "alta" and "cayó" in a["titulo"] for a in r.alertas)


def test_semana_normal_sin_falsas_alarmas(afluencia):
    """Alertas: en una semana normal no debe haber alertas altas."""
    _, _, limpio, _, sug = afluencia
    r = semanal.resumir(limpio, sug["fecha"], sug["medida"], sug["categorias"])
    assert not [a for a in r.alertas if a["nivel"] == "alta"]


def test_informes_se_generan(tienda):
    _, _, limpio, log, sug = tienda
    s = analisis.serie_diaria(limpio, sug["fecha"], sug["medida"])
    h = informe.generar("Minimercado La Esquina", analisis.kpis(s), [], [], log, None, sug["medida"], True)
    r = semanal.resumir(limpio, sug["fecha"], sug["medida"], sug["categorias"])
    hs = semanal.informe_html("Minimercado La Esquina", r, sug["medida"])
    assert "Minimercado La Esquina" in h and "Informe semanal" in hs and re.search(r"\$ [\d.]+", hs)


# ---------------------------------------------------------------- Excel "desordenado" y Excel acoplado
def excel_desordenado() -> bytes:
    """Excel como los de verdad: hoja de resumen primero, títulos encima de la tabla, varias hojas."""
    from openpyxl import Workbook
    wb = Workbook()
    r = wb.active
    r.title = "Resumen"
    r["A1"] = "Resumen del inventario"
    r["A3"], r["B3"] = "Hoja", "Registros"
    r["A4"], r["B4"] = "Equipos", 30
    e = wb.create_sheet("Equipos")
    e["A1"] = "Inventario de equipos 2026"
    e.append([])
    e.append(["Marca", "Modelo", "Serial", "Ubicación"])
    for i in range(30):
        e.append([["HP", "Lenovo", "Dell"][i % 3], f"M-{i % 4}", f"SN{1000 + i}", ["Piso 1", "Piso 2", "Bodega"][i % 3]])
    c = wb.create_sheet("Celulares")
    c.append(["Celular", "Plan", "IMEI", "Equipo"])
    for i in range(12):
        c.append([f"31{i:08d}", ["HK4", "HM3"][i % 2], 354775290000000 + i, "Samsung A25"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_excel_elige_la_hoja_con_datos_y_salta_titulos():
    b = excel_desordenado()
    hojas = perfilado.listar_hojas(b, "inv.xlsx")
    assert hojas[0]["hoja"] == "Equipos"                      # no la hoja de resumen
    df = perfilado.leer_archivo(b, "inv.xlsx")
    assert list(df.columns) == ["Marca", "Modelo", "Serial", "Ubicación"] and len(df) == 30
    roles = perfilado.detectar_roles(df)
    assert roles["Serial"] == "id" and roles["Marca"] == "categoria"


def test_excel_une_todas_las_hojas():
    df = perfilado.leer_archivo(excel_desordenado(), "inv.xlsx", perfilado.TODAS)
    assert "Hoja" in df.columns and set(df["Hoja"]) == {"Equipos", "Celulares"} and len(df) == 42
    roles = perfilado.detectar_roles(df)
    assert roles["IMEI"] == "id" and roles["Celular"] == "personal"   # números largos no se suman; teléfonos se protegen


def test_excel_acoplado_trae_columnas_para_llenar_y_se_vuelve_a_leer():
    from motor import plantilla
    from openpyxl import load_workbook
    df = perfilado.leer_archivo(excel_desordenado(), "inv.xlsx")
    roles = perfilado.detectar_roles(df)
    sug = perfilado.sugerir_principales(df, roles)
    diag = plantilla.diagnostico(df, roles, sug)
    assert {r["clave"] for r in diag["faltan"]} == {"fecha", "medida"}
    contenido = plantilla.excel_acoplado(df, roles, sug, "Prueba")
    wb = load_workbook(io.BytesIO(contenido))
    assert wb.sheetnames[0] == "Cómo mejorar tus datos" and "Datos" in wb.sheetnames
    ws = wb["Datos"]
    titulos = [c.value for c in ws[1]]
    assert titulos[0] == "Fecha de compra ✎" and titulos[1] == "Costo de compra ✎"
    assert ws.max_row == 31                                  # los 30 registros del usuario
    # el usuario llena las columnas nuevas y vuelve a subir el archivo
    from datetime import date
    for i in range(2, 32):
        ws.cell(row=i, column=1, value=date(2025, 1 + i % 12, 1))
        ws.cell(row=i, column=2, value=1_000_000 + i * 1000)
    buf = io.BytesIO()
    wb.save(buf)
    df2 = perfilado.leer_archivo(buf.getvalue(), "inv_acoplado.xlsx")
    roles2 = perfilado.detectar_roles(df2)
    sug2 = perfilado.sugerir_principales(df2, roles2)
    assert sug2["fecha"] == "Fecha de compra" and sug2["medida"] == "Costo de compra"


def test_formato_de_ejemplo():
    from motor import plantilla
    for tipo in ("ventas", "inventario", "tickets"):
        df = perfilado.leer_archivo(plantilla.formato_ideal_excel(tipo), "f.xlsx")
        sug = perfilado.sugerir_principales(df, perfilado.detectar_roles(df))
        assert sug["fecha"] and sug["medida"], tipo
