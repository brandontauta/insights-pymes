"""Diagnóstico de qué necesita el archivo para un buen análisis y Excel «acoplado» para volver a cargar.

El usuario sube su Excel tal como lo tiene. La plataforma le dice qué entendió, qué le falta y le devuelve
un Excel con sus mismos datos, ordenados como la plataforma los lee, con columnas nuevas (en amarillo)
para que las llene y vuelva a subir el archivo.
"""
from __future__ import annotations

import io
from datetime import date

import pandas as pd
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from . import perfilado

AZUL, VERDE, AMARILLO, GRIS = "1C5CAB", "C6EFCE", "FFF2CC", "F2F2F2"
LINEA = Side(style="thin", color="D6D5CE")

# Nombres sugeridos para las columnas que faltan, según de qué parece tratarse el archivo
CONTEXTOS = [
    (("serial", "modelo", "equipo", "activo", "inventario", "imei", "mac", "marca"), "inventario",
     {"fecha": ("Fecha de compra", "Cuándo se compró o se entregó cada equipo. Permite ver la antigüedad y planear renovaciones."),
      "medida": ("Costo de compra", "Cuánto costó cada equipo, en pesos. Permite ver en qué se concentra la inversión."),
      "categoria": ("Tipo de activo", "Computador, celular, impresora, switch… Permite agrupar y comparar."),
      "extra": [("Estado", "Activo, en reparación, de baja…"), ("Ubicación", "Sede, piso o área donde está el equipo.")]}),
    (("ticket", "incidente", "solicitud", "caso", "soporte"), "tickets",
     {"fecha": ("Fecha de creación", "Cuándo se abrió cada caso. Permite ver tendencias y picos."),
      "medida": ("Horas de atención", "Cuánto tiempo tomó resolver cada caso."),
      "categoria": ("Categoría", "Tipo de caso: red, impresoras, accesos…"),
      "extra": [("Estado", "Abierto, en proceso, cerrado.")]}),
    (("venta", "producto", "factura", "cliente", "precio", "cantidad"), "ventas",
     {"fecha": ("Fecha de venta", "Cuándo se hizo cada venta. Permite ver tendencias, días fuertes y pronóstico."),
      "medida": ("Valor venta", "Cuánto se vendió, en pesos."),
      "categoria": ("Categoría", "Línea o tipo de producto."),
      "extra": [("Sede", "Tienda o punto de venta.")]}),
]
GENERAL = {"fecha": ("Fecha", "Cuándo ocurrió cada registro (día/mes/año). Permite ver tendencias, alertas y pronóstico."),
           "medida": ("Valor", "Un número que se pueda sumar: pesos, unidades, horas…"),
           "categoria": ("Categoría", "Un grupo con pocos valores repetidos: sede, tipo, área…"),
           "extra": []}
QUE_HABILITA = {"fecha": "tendencia en el tiempo, alertas semanales, pronóstico e informe",
                "medida": "totales y promedios en pesos o unidades (si no, se cuentan registros)",
                "categoria": "comparaciones, Pareto y filtros por grupo"}


def contexto(df: pd.DataFrame, hoja: str | None = None) -> tuple[str, dict]:
    texto = " ".join(map(str, df.columns)) + " " + (hoja or "")
    for pistas, nombre, sug in CONTEXTOS:
        if perfilado._contiene(texto, pistas):
            return nombre, sug
    return "general", GENERAL


def diagnostico(df: pd.DataFrame, roles: dict[str, str], sug: dict, hoja: str | None = None) -> dict:
    """Qué reconoció la plataforma, qué falta y qué se recomienda mejorar."""
    _, nombres = contexto(df, hoja)
    req = []
    for clave, etiqueta in (("fecha", "Fecha"), ("medida", "Medida (número que se suma)"), ("categoria", "Categoría")):
        col = sug["fecha"] if clave == "fecha" else sug["medida"] if clave == "medida" else (sug["categorias"][0] if sug["categorias"] else None)
        req.append({"clave": clave, "requisito": etiqueta, "ok": col is not None, "columna": col,
                    "habilita": QUE_HABILITA[clave], "sugerida": nombres[clave][0], "ayuda": nombres[clave][1]})
    mejoras = []
    por_hoja = "Hoja" in df.columns and df["Hoja"].nunique() > 1
    for c in df.columns:
        base = df
        if por_hoja and c != "Hoja":   # en hojas unidas, cada columna se evalúa solo en las hojas que la usan
            base = df[df["Hoja"].isin(df.loc[df[c].notna(), "Hoja"].unique())]
        vac = base[c].isna().mean() * 100
        if roles.get(c) not in ("ignorar",) and 20 <= vac < 100:
            mejoras.append(f"La columna «{c}» tiene {vac:.0f} % de celdas vacías: llénalas si el dato existe.")
    dup = int(df.duplicated().sum())
    if dup:
        mejoras.append(f"Hay {dup} filas repetidas: revisa si son el mismo registro escrito dos veces.")
    genericas = [c for c in df.columns if str(c).startswith("Columna ")]
    if genericas:
        mejoras.append(f"{len(genericas)} columna(s) no tienen título ({', '.join(genericas[:3])}): ponles un nombre claro.")
    faltan = [r for r in req if not r["ok"]]
    nivel = "completo" if not faltan else "parcial" if len(faltan) < 3 else "básico"
    return {"requisitos": req, "faltan": faltan, "mejoras": mejoras[:8], "nivel": nivel, "extra": nombres["extra"]}


def _encabezado(ws, fila: int, col: int, texto: str, color: str, nota: str | None = None, blanco: bool = False):
    c = ws.cell(row=fila, column=col, value=texto)
    c.font = Font(bold=True, color="FFFFFF" if blanco else "1F1E1C")
    c.fill = PatternFill("solid", fgColor=color)
    c.alignment = Alignment(wrap_text=True, vertical="center")
    c.border = Border(top=LINEA, bottom=LINEA, left=LINEA, right=LINEA)
    if nota:
        c.comment = Comment(nota, "Insights Pymes", width=260, height=110)


def excel_acoplado(df_original: pd.DataFrame, roles: dict[str, str], sug: dict, empresa: str, hoja: str | None = None) -> bytes:
    """Excel con los datos del usuario en el orden que lee la plataforma, columnas nuevas en amarillo para llenar,
    una hoja con las instrucciones y un ejemplo del formato ideal."""
    diag = diagnostico(df_original, roles, sug, hoja)
    wb = Workbook()

    # ---- Hoja 1: Datos (los del usuario + columnas que faltan)
    ws = wb.active
    ws.title = "Datos"
    principales = []
    for r in diag["requisitos"]:
        principales.append((r["columna"] or r["sugerida"], r["columna"] is None, r))
    extra_nuevas = [(n, a) for n, a in diag["extra"] if not any(perfilado._contiene(c, (n.lower(),)) for c in df_original.columns)]
    usadas = {p[0] for p in principales if not p[1]}
    resto = [c for c in df_original.columns if c not in usadas and roles.get(c) != "ignorar"]
    columnas = principales + [(c, False, None) for c in resto] + [(n, True, {"ayuda": a, "clave": "extra"}) for n, a in extra_nuevas[:2]]

    n = len(df_original)
    for j, (nombre, nueva, req) in enumerate(columnas, start=1):
        if nueva:
            _encabezado(ws, 1, j, f"{nombre} ✎", AMARILLO, f"COLUMNA NUEVA PARA LLENAR.\n{req['ayuda']}")
        elif req is not None:
            _encabezado(ws, 1, j, nombre, VERDE, f"La plataforma usa esta columna como {req['requisito'].lower()}.")
        else:
            _encabezado(ws, 1, j, nombre, GRIS)
        letra = get_column_letter(j)
        if not nueva:
            serie = df_original[nombre]
            for i, v in enumerate(serie.tolist(), start=2):
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    continue
                if isinstance(v, pd.Timestamp):
                    v = v.to_pydatetime()
                ws.cell(row=i, column=j, value=v)
        else:
            for i in range(2, n + 2):
                ws.cell(row=i, column=j).fill = PatternFill("solid", fgColor="FFFBEA")
        clave = req.get("clave") if isinstance(req, dict) else None
        if nueva and clave == "fecha":
            dv = DataValidation(type="date", operator="greaterThan", formula1="DATE(1990,1,1)", allow_blank=True,
                                errorTitle="Fecha", error="Escribe una fecha, por ejemplo 15/03/2026.")
            ws.add_data_validation(dv)
            dv.add(f"{letra}2:{letra}{n + 500}")
            for i in range(2, n + 2):
                ws.cell(row=i, column=j).number_format = "DD/MM/YYYY"
        if nueva and clave == "medida":
            dv = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True,
                                errorTitle="Número", error="Escribe solo el número, sin $ ni puntos de texto.")
            ws.add_data_validation(dv)
            dv.add(f"{letra}2:{letra}{n + 500}")
            for i in range(2, n + 2):
                ws.cell(row=i, column=j).number_format = "#,##0"
        ancho = max([len(str(nombre))] + [len(str(v)) for v in (df_original[nombre].dropna().astype(str).head(200) if not nueva else [])])
        ws.column_dimensions[letra].width = min(max(12, ancho + 2), 45)
    ws.row_dimensions[1].height = 34
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columnas))}{n + 1}"

    # ---- Hoja 2: Cómo mejorar tus datos
    g = wb.create_sheet("Cómo mejorar tus datos")
    g.column_dimensions["A"].width = 30
    g.column_dimensions["B"].width = 34
    g.column_dimensions["C"].width = 70
    g["A1"] = f"Tu archivo, listo para un mejor análisis · {empresa}"
    g["A1"].font = Font(bold=True, size=14, color=AZUL)
    g["A2"] = f"Generado por Insights Pymes el {date.today():%d/%m/%Y}" + (f" a partir de la hoja «{hoja}»" if hoja else "")
    g["A2"].font = Font(italic=True, color="6B6A66")
    g["A4"] = "Qué entendió la plataforma"
    g["A4"].font = Font(bold=True, size=12, color=AZUL)
    for j, t in enumerate(["Necesita", "En tu archivo", "Para qué sirve"], start=1):
        _encabezado(g, 5, j, t, AZUL, blanco=True)
    fila = 6
    for r in diag["requisitos"]:
        g.cell(row=fila, column=1, value=r["requisito"]).alignment = Alignment(vertical="top")
        c = g.cell(row=fila, column=2, value=f"✓ {r['columna']}" if r["ok"] else f"✗ Falta · llena «{r['sugerida']}»")
        c.fill = PatternFill("solid", fgColor=VERDE if r["ok"] else AMARILLO)
        c.alignment = Alignment(vertical="top", wrap_text=True)
        g.cell(row=fila, column=3, value=r["habilita"] if r["ok"] else f"{r['ayuda']} Habilita: {r['habilita']}.")
        g.cell(row=fila, column=3).alignment = Alignment(wrap_text=True, vertical="top")
        fila += 1
    fila += 1
    g.cell(row=fila, column=1, value="Cómo usar este archivo").font = Font(bold=True, size=12, color=AZUL)
    pasos = ["En la hoja «Datos» están tus registros tal como los cargaste, con las columnas que la plataforma usa en verde.",
             "Llena las columnas amarillas (✎). Pasa el mouse sobre cada título para ver qué va en ella.",
             "No cambies los títulos de las columnas ni dejes filas vacías en medio de los datos.",
             "Guarda el archivo y vuelve a subirlo en Insights Pymes: se activan las gráficas y hallazgos que faltaban."]
    for k, p in enumerate(pasos, start=1):
        fila += 1
        g.cell(row=fila, column=1, value=f"Paso {k}")
        g.cell(row=fila, column=2, value=p)
        g.merge_cells(start_row=fila, start_column=2, end_row=fila, end_column=3)
        g.cell(row=fila, column=2).alignment = Alignment(wrap_text=True)
        g.row_dimensions[fila].height = 30
    if diag["mejoras"]:
        fila += 2
        g.cell(row=fila, column=1, value="Otras mejoras recomendadas").font = Font(bold=True, size=12, color=AZUL)
        for m in diag["mejoras"]:
            fila += 1
            g.cell(row=fila, column=1, value="•")
            g.cell(row=fila, column=2, value=m)
            g.merge_cells(start_row=fila, start_column=2, end_row=fila, end_column=3)
            g.cell(row=fila, column=2).alignment = Alignment(wrap_text=True)

    # ---- Hoja 3: Formato ideal (ejemplo)
    e = wb.create_sheet("Formato ideal (ejemplo)")
    ejemplo = formato_ideal_df(contexto(df_original, hoja)[0])
    for j, c in enumerate(ejemplo.columns, start=1):
        _encabezado(e, 1, j, c, AZUL, blanco=True)
        e.column_dimensions[get_column_letter(j)].width = 22
        for i, v in enumerate(ejemplo[c].tolist(), start=2):
            cell = e.cell(row=i, column=j, value=v)
            if isinstance(v, date):
                cell.number_format = "DD/MM/YYYY"
    e.cell(row=len(ejemplo) + 3, column=1, value="Una fila por registro, una columna por dato, títulos en la primera fila y sin celdas combinadas.").font = Font(italic=True, color="6B6A66")

    wb.move_sheet("Cómo mejorar tus datos", offset=-1)
    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def formato_ideal_df(tipo: str = "ventas") -> pd.DataFrame:
    d = [date(2026, 3, 2), date(2026, 3, 2), date(2026, 3, 3), date(2026, 3, 4), date(2026, 3, 5)]
    if tipo == "inventario":
        return pd.DataFrame({"Fecha de compra": d, "Tipo de activo": ["Computador", "Celular", "Impresora", "Switch", "Computador"],
                             "Marca": ["HP", "Samsung", "Epson", "Cisco", "Lenovo"], "Serial": ["5CD2164B4X", "R5CX42ZW4XE", "XB5P040602", "FOC1234X0AB", "PF3ABC12"],
                             "Ubicación": ["Administración", "Mantenimiento", "Amenidades", "Datacenter", "Mercadeo"],
                             "Estado": ["Activo", "Activo", "Activo", "Activo", "En reparación"],
                             "Costo de compra": [3200000, 1100000, 1400000, 4800000, 2900000]})
    if tipo == "tickets":
        return pd.DataFrame({"Fecha de creación": d, "Categoría": ["Impresoras", "Red", "Accesos", "Correo", "Equipos"],
                             "Área": ["Mercadeo", "Operaciones", "Gerencia", "Contabilidad", "Seguridad"],
                             "Estado": ["Cerrado", "Cerrado", "Abierto", "Cerrado", "En proceso"], "Horas de atención": [1.5, 3, 0.5, 1, 4]})
    return pd.DataFrame({"Fecha de venta": d, "Categoría": ["Bebidas", "Lácteos", "Snacks", "Bebidas", "Aseo"],
                         "Producto": ["Gaseosa 1,5 L", "Leche 1 L", "Papas 150 g", "Agua 600 ml", "Jabón"],
                         "Sede": ["Centro", "Centro", "Norte", "Norte", "Centro"], "Cantidad": [3, 2, 5, 6, 1],
                         "Valor venta": [12600, 8400, 17500, 9000, 4500]})


def formato_ideal_excel(tipo: str = "ventas") -> bytes:
    """Plantilla vacía de ejemplo para quien empieza desde cero."""
    df = formato_ideal_df(tipo)
    roles = {c: "fecha" if i == 0 else ("medida" if i == len(df.columns) - 1 else "categoria") for i, c in enumerate(df.columns)}
    sug = {"fecha": df.columns[0], "medida": df.columns[-1], "categorias": [df.columns[1]]}
    return excel_acoplado(df, roles, sug, "Plantilla de ejemplo")
