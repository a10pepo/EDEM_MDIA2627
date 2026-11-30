"GOLAZO"

"""Mapa rapido de prueba (estilo oscuro tipo panel): trenes en cian, trenes con alerta en rojo."""
import html
import os
from zoneinfo import ZoneInfo
import folium                                                       #Libreria que genera mapas interactivos (Leaflet) como un fichero HTML

ZONA_ESPANA = ZoneInfo("Europe/Madrid")                             #Para mostrar las horas en hora peninsular
COLOR_TREN = "#22d3ee"                                              #Cian
COLOR_ALERTA = "#ff3b5c"                                            #Rojo brillante
REFRESCO_SEGUNDOS = 15                                              #El navegador recarga el mapa solo cada 15 s
#Mapa base oscuro de Esri (gratuito y sin API key; CartoDB dark_matter ahora pide clave)
TILES_BASE = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}"
TILES_ETIQUETAS = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}"
ATRIBUCION = "Tiles &copy; Esri &mdash; Esri, DeLorme, NAVTEQ"


def _hora_local(fecha):
    return fecha.astimezone(ZONA_ESPANA).strftime("%d/%m/%Y %H:%M:%S") if fecha else "—"


def _popup_tren(p, en_alerta):
    estado = "⚠ EN ALERTA" if en_alerta else (p["current_status"] or "—")
    filas = [
        ("Tren", p["vehicle_id"]),
        ("Viaje", p["trip_id"] or "—"),
        ("Parada", p["stop_id"] or "—"),
        ("Estado", estado),
        ("Lat, Lon", f'{p["latitude"]:.5f}, {p["longitude"]:.5f}'),
    ]
    cuerpo = "".join(f"<tr><td class='k'>{html.escape(k)}</td><td>{html.escape(str(v))}</td></tr>" for k, v in filas)
    return folium.Popup(f"<table class='pop'>{cuerpo}</table>", max_width=260)


def _panel(posiciones, alertas, umbral, hora_posicion, hora_recepcion):
    filas_alerta = "".join(
        f"<li><span class='par'><b>{html.escape(a['vehicle_id_a'])}</b> ↔ <b>{html.escape(a['vehicle_id_b'])}</b></span>"
        f"<span class='dist'>{a['distancia_m']:.0f} m</span></li>"
        for a in sorted(alertas, key=lambda a: a["distancia_m"])[:8]
    ) or "<li class='vacio'>Sin alertas en esta lectura</li>"
    return f"""
    <div class="panel">
      <div class="titulo"><span class="punto"></span>RENFE · Proximidad entre trenes</div>
      <div class="kpis">
        <div><b>{len(posiciones)}</b><small>trenes</small></div>
        <div class="rojo"><b>{len(alertas)}</b><small>alertas</small></div>
        <div><b>{umbral:.0f}</b><small>m umbral</small></div>
      </div>
      <ul class="alertas">{filas_alerta}</ul>
      <div class="horas">Pantallazo Renfe: {_hora_local(hora_posicion)}<br>Recibido: {_hora_local(hora_recepcion)}</div>
      <div class="leyenda"><span><i style="background:{COLOR_TREN}"></i>Tren</span><span><i style="background:{COLOR_ALERTA}"></i>Tren en alerta</span></div>
      <div class="aviso">Datos orientativos (retraso/imprecisión GPS). No es un sistema de seguridad ferroviaria.</div>
    </div>"""


ESTILOS = f"""
<style>
  .panel {{ position:absolute; top:16px; left:16px; z-index:1000; width:300px; max-width:calc(100% - 32px);
           box-sizing:border-box; padding:14px 16px; background:rgba(13,17,23,.92); color:#e6edf3;
           border:1px solid #30363d; border-radius:10px; font:13px/1.4 system-ui,-apple-system,Segoe UI,sans-serif;
           box-shadow:0 8px 24px rgba(0,0,0,.5); }}
  .titulo {{ font-weight:600; font-size:14px; letter-spacing:.3px; display:flex; align-items:center; gap:8px; }}
  .punto {{ width:8px; height:8px; border-radius:50%; background:{COLOR_TREN}; box-shadow:0 0 8px {COLOR_TREN}; }}
  .kpis {{ display:grid; grid-template-columns:repeat(3,1fr); gap:8px; margin:12px 0; }}
  .kpis div {{ background:#161b22; border:1px solid #30363d; border-radius:8px; padding:6px 8px; text-align:center; }}
  .kpis b {{ display:block; font-size:20px; font-variant-numeric:tabular-nums; color:{COLOR_TREN}; }}
  .kpis .rojo b {{ color:{COLOR_ALERTA}; }}
  .kpis small {{ color:#8b949e; }}
  .alertas {{ list-style:none; margin:0 0 10px; padding:0; max-height:170px; overflow:auto; }}
  .alertas li {{ display:flex; justify-content:space-between; padding:4px 0; border-bottom:1px solid #21262d; }}
  .alertas .par {{ font-variant-numeric:tabular-nums; }}
  .alertas .dist {{ color:{COLOR_ALERTA}; font-variant-numeric:tabular-nums; }}
  .alertas .vacio {{ color:#8b949e; }}
  .horas, .aviso {{ color:#8b949e; font-size:11px; }}
  .aviso {{ margin-top:8px; }}
  .leyenda {{ display:flex; gap:14px; margin-top:8px; font-size:12px; }}
  .leyenda i {{ display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:5px; vertical-align:-1px; }}
  .pop td {{ padding:1px 6px 1px 0; font:12px system-ui,sans-serif; }} .pop .k {{ color:#666; }}
  @media (max-width:600px) {{
    .panel {{ top:auto; bottom:44px; width:auto; right:16px; padding:10px 12px; }}
    .alertas {{ max-height:90px; }}
  }}
</style>"""


def generar_mapa(posiciones, alertas, umbral, ruta_salida):
    mapa = folium.Map(location=[40.2, -3.7], zoom_start=6, tiles=None, control_scale=True, zoom_control="topright")
    folium.TileLayer(TILES_BASE, attr=ATRIBUCION, name="Base", max_zoom=16).add_to(mapa)
    folium.TileLayer(TILES_ETIQUETAS, attr=ATRIBUCION, name="Etiquetas", overlay=True, max_zoom=16).add_to(mapa)
    mapa.get_root().header.add_child(folium.Element(f'<meta http-equiv="refresh" content="{REFRESCO_SEGUNDOS}">'))
    mapa.get_root().header.add_child(folium.Element(ESTILOS))

    en_alerta = {a["vehicle_id_a"] for a in alertas} | {a["vehicle_id_b"] for a in alertas}

    # Lineas discontinuas entre las parejas en alerta
    for a in alertas:
        folium.PolyLine(
            [(a["lat_a"], a["lon_a"]), (a["lat_b"], a["lon_b"])],
            color=COLOR_ALERTA, weight=3, dash_array="6 6",
            tooltip=f'{a["vehicle_id_a"]} ↔ {a["vehicle_id_b"]}: {a["distancia_m"]:.0f} m',
        ).add_to(mapa)

    # Un punto por tren (los que estan en alerta, en rojo y mas grandes, dibujados encima)
    for p in sorted(posiciones, key=lambda p: p["vehicle_id"] in en_alerta):
        alerta = p["vehicle_id"] in en_alerta
        folium.CircleMarker(
            location=(p["latitude"], p["longitude"]),
            radius=7 if alerta else 4,
            color=COLOR_ALERTA if alerta else COLOR_TREN,
            fill=True, fill_opacity=0.9, weight=2 if alerta else 1,
            tooltip=f'Tren {p["vehicle_id"]}',
            popup=_popup_tren(p, alerta),
        ).add_to(mapa)

    hora_posicion = posiciones[0]["position_timestamp"] if posiciones else None
    hora_recepcion = posiciones[0]["received_at"] if posiciones else None
    mapa.get_root().html.add_child(folium.Element(_panel(posiciones, alertas, umbral, hora_posicion, hora_recepcion)))

    # Escribir primero en un fichero temporal y luego reemplazar: el navegador nunca lee un mapa a medio escribir
    os.makedirs(os.path.dirname(ruta_salida) or ".", exist_ok=True)
    temporal = ruta_salida + ".tmp"
    mapa.save(temporal)
    os.replace(temporal, ruta_salida)
