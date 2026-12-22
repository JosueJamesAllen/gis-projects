# Builds the A3 "Where the water goes" terrain + watersheds layout and exports PNG + PDF.
# Run inside QGIS with terrain-watershed.qgz open:
#   Plugins > Python Console > Show Editor > Open this file > Run.
# Missing helper layers (profile_points, marinduque, phl_admin1) are loaded from disk if found;
# missing map themes (main, locator) are created.

import glob
import os
from datetime import date
from qgis.core import (
    QgsProject, QgsPrintLayout, QgsLayoutItemPage, QgsLayoutItemMap, QgsLayoutItemLabel,
    QgsLayoutItemLegend, QgsLayoutItemPicture, QgsLayoutItemScaleBar, QgsLayoutItemMapGrid,
    QgsLayoutItemAttributeTable, QgsLayoutFrame, QgsLayoutTableColumn, QgsLayoutItemElevationProfile,
    QgsLayoutExporter, QgsLayoutPoint, QgsLayoutSize, QgsUnitTypes, QgsCoordinateReferenceSystem,
    QgsTextFormat, QgsLayerTree, QgsSymbolLayerUtils, QgsVectorLayer, QgsMapThemeCollection,
    QgsFillSymbol, QgsLineSymbol, QgsSingleSymbolRenderer, QgsCoordinateTransform, QgsLegendStyle,
    QgsMarkerSymbol, QgsPalLayerSettings, QgsVectorLayerSimpleLabeling, QgsMapLayerLegendUtils,
    QgsLayoutItemShape, QgsLayoutMeasurement,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor, QFont
from qgis.utils import iface

BASE = os.path.dirname(QgsProject.instance().fileName())  # folder of the open .qgz
V2 = os.path.dirname(BASE)  # "new projects v2", where the typhoon project's data lives
PROC = os.path.join(BASE, "data", "processed")
OUT = os.path.join(BASE, "data", "exports")
LAYOUT_NAME = "terrain_A3_auto"
CRS = QgsCoordinateReferenceSystem("EPSG:32651")
MM = QgsUnitTypes.LayoutMillimeters
SEA = "#DDEAF3"

prj = QgsProject.instance()


def lyr(*names):
    norm = lambda s: s.strip().lower().replace(" ", "_")
    layers = list(prj.mapLayers().values())
    for n in names:
        for l in layers:
            if norm(l.name()) == norm(n):
                return l
    return None


def need(*names):
    l = lyr(*names)
    if l is None:
        raise Exception(f"Layer not found: {names}. Layers in this project: {[x.name() for x in prj.mapLayers().values()]}")
    return l


def load(path, name):
    layer = QgsVectorLayer(path, name, "ogr")
    if not layer.isValid():
        return None
    prj.addMapLayer(layer)
    return layer


dem = need("dem_utm")
hillshade = need("dem_utm copy", "dem_utm_copy", "hillshade")
contours = lyr("contours_100m")
majors, mids, smalls = need("streams_major"), lyr("streams_mid"), lyr("streams_small")
basins = need("river_basins")
pline = need("profile_line")
ppoints = lyr("profile_points") or load(os.path.join(PROC, "profile_points.gpkg"), "profile_points")
mq = lyr("marinduque") or load(os.path.join(V2, "data", "processed", "marinduque.gpkg"), "marinduque")
ph = lyr("phl_admin1")
if ph is None:  # look for the boundary file anywhere under "new projects v2"
    hits = [p for ext in ("gpkg", "shp", "geojson")
            for p in glob.glob(os.path.join(V2, "**", f"phl_admin1*.{ext}"), recursive=True)]
    ph = load(hits[0], "phl_admin1") if hits else None
if ph:  # used only by the locator here: plain grey so Marinduque stands out in red
    ph.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
        {"color": "#CFCFCF", "outline_style": "no"})))


def to_top(layer):
    # Move a layer to the top of the Layers panel so it draws above everything else.
    root = prj.layerTreeRoot()
    node = root.findLayer(layer.id()) if layer else None
    if node and node.parent() is not None:
        parent = node.parent()
        root.insertChildNode(0, node.clone())
        parent.removeChildNode(node)


# helper layers made for this map: fixed styles so they read clearly
pline.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
    {"line_color": "#2C2C2C", "line_width": "0.6", "line_style": "dash", "capstyle": "round"})))
if ppoints:
    ppoints.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple(
        {"name": "circle", "color": "#2C2C2C", "outline_color": "white", "outline_width": "0.3", "size": "2.2"})))
    pal = QgsPalLayerSettings()
    pal.fieldName = "label"
    pal.placement = QgsPalLayerSettings.AroundPoint
    pal.dist = 1.5
    tf = QgsTextFormat()
    pf = QFont("Arial")
    pf.setBold(True)
    tf.setFont(pf)
    tf.setSize(10)
    tf.setColor(QColor("#2C2C2C"))
    buf = tf.buffer()
    buf.setEnabled(True)
    buf.setSize(1)
    buf.setColor(QColor("white"))
    tf.setBuffer(buf)
    pal.setFormat(tf)
    ppoints.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    ppoints.setLabelsEnabled(True)
for l in (ph, mq, pline, ppoints):  # last one ends up on top
    to_top(l)
for l in (pline, ppoints, ph):
    if l:
        l.triggerRepaint()
if ph is None:
    print("Note: phl_admin1 not found, so the layout has no locator map. Load it and run again to add one.")

# ---------- numbers ----------
rows = [(f["rank"], f["name"], f["area_km2"]) for f in basins.getFeatures()]
rivers = sorted([r for r in rows if r[0] and r[0] > 0])
land_km2 = sum(r[2] for r in rows)
coast_km2 = sum(r[2] for r in rows if not r[0])
top_rank, top_name, top_km2 = rivers[0]
peak_m = max((f["elev_m"] for f in ppoints.getFeatures()), default=None) if ppoints else None
curve_geom = next(pline.getFeatures()).geometry()
summit_km = curve_geom.distanceToVertex(1) / 1000 if curve_geom.constGet().nCoordinates() >= 3 else None
line_km = curve_geom.length() / 1000

# ---------- map themes ----------
themes = prj.mapThemeCollection()


def ensure_theme(name, layers):
    if name in themes.mapThemes():
        return
    rec = QgsMapThemeCollection.MapThemeRecord()
    rec.setLayerRecords([QgsMapThemeCollection.MapThemeLayerRecord(l) for l in layers if l])
    themes.insert(name, rec)
    print(f"Created map theme '{name}'")


ensure_theme("main", [dem, hillshade, contours, majors, mids, smalls, basins, pline, ppoints])
if ph:
    if mq:  # Marinduque in red on the locator
        mq.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
            {"color": "#A32D2D", "outline_color": "#A32D2D", "outline_width": "0.3"})))
    ensure_theme("locator", [mq, ph])

# DEM must act as an elevation surface for the profile
try:
    ep = dem.elevationProperties()
    ep.setEnabled(True)
    from qgis.core import Qgis
    ep.setMode(Qgis.RasterElevationMode.RepresentsElevationSurface)
except Exception:
    pass

# ---------- layout ----------
mgr = prj.layoutManager()
old = mgr.layoutByName(LAYOUT_NAME)
if old:
    mgr.removeLayout(old)
layout = QgsPrintLayout(prj)
layout.initializeDefaults()
layout.setName(LAYOUT_NAME)
mgr.addLayout(layout)
layout.pageCollection().page(0).setPageSize("A3", QgsLayoutItemPage.Landscape)


def place(item, x, y, w=None, h=None):
    layout.addLayoutItem(item)
    item.attemptMove(QgsLayoutPoint(x, y, MM))
    if w is not None:
        item.attemptResize(QgsLayoutSize(w, h, MM))
    return item


def fmt(size, bold=False, italic=False, color="#222222"):
    f = QgsTextFormat()
    font = QFont("Arial")
    font.setBold(bold)
    font.setItalic(italic)
    f.setFont(font)
    f.setSize(size)
    f.setColor(QColor(color))
    return f


def label(text, x, y, w, h, size, bold=False, italic=False, color="#222222", align=Qt.AlignLeft):
    lbl = QgsLayoutItemLabel(layout)
    lbl.setText(text)
    lbl.setTextFormat(fmt(size, bold, italic, color))
    lbl.setHAlign(align)
    return place(lbl, x, y, w, h)


# main map
main = QgsLayoutItemMap(layout)
main.setId("main_map")
place(main, 5, 5, 280, 287)
main.setCrs(CRS)
main.setFollowVisibilityPreset(True)
main.setFollowVisibilityPresetName("main")
ext = dem.extent()
ext.scale(1.06)
main.zoomToExtent(ext)
main.setScale((int(main.scale() / 5000) + 1) * 5000)  # round up to a tidy scale
main.setBackgroundColor(QColor(SEA))
main.setFrameEnabled(True)

grid = QgsLayoutItemMapGrid("graticule", main)
main.grids().addGrid(grid)
grid.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
grid.setIntervalX(0.1)
grid.setIntervalY(0.1)
grid.setLineSymbol(QgsLineSymbol.createSimple({"color": "90,90,90,70", "width": "0.1"}))
grid.setAnnotationEnabled(True)
grid.setAnnotationFormat(QgsLayoutItemMapGrid.DecimalWithSuffix)
grid.setAnnotationPrecision(1)
for side in (QgsLayoutItemMapGrid.Left, QgsLayoutItemMapGrid.Right,
             QgsLayoutItemMapGrid.Top, QgsLayoutItemMapGrid.Bottom):
    grid.setAnnotationPosition(QgsLayoutItemMapGrid.InsideMapFrame, side)

arrow = QgsLayoutItemPicture(layout)
arrow.setPicturePath(QgsSymbolLayerUtils.svgSymbolNameToPath("arrows/NorthArrow_02.svg", prj.pathResolver()))
arrow.setLinkedMap(main)
arrow.setNorthMode(QgsLayoutItemPicture.TrueNorth)
place(arrow, 266, 12, 12, 18)

sb = QgsLayoutItemScaleBar(layout)
sb.setStyle("Single Box")
sb.setLinkedMap(main)
sb.setUnits(QgsUnitTypes.DistanceKilometers)
sb.setUnitLabel("km")
sb.setNumberOfSegmentsLeft(0)
sb.setNumberOfSegments(2)
sb.setUnitsPerSegment(5)
place(sb, 12, 276)
sb.update()

# ---------- right column ----------
ACCENT, LIGHT, EARTH = "#2F6FB5", "#85B7EB", "#8C6239"


def box(x, y, w, h, color, radius=0):
    shp = QgsLayoutItemShape(layout)
    shp.setShapeType(QgsLayoutItemShape.Rectangle)
    shp.setSymbol(QgsFillSymbol.createSimple({"color": color, "outline_style": "no"}))
    if radius:
        shp.setCornerRadius(QgsLayoutMeasurement(radius, MM))
    return place(shp, x, y, w, h)


def header(text, y):
    box(290, y + 0.5, 1.2, 4.2, ACCENT)
    label(text, 293, y, 122, 5.5, 9.5, bold=True)


# title
label("Where the Water Goes", 290, 4.5, 125, 10, 20, bold=True)
label("How does rain drain off Marinduque, and which rivers carry it to the sea?",
      290, 15, 125, 5.5, 9.5, bold=True, italic=True, color=ACCENT)
label("Terrain, rivers and watersheds of Marinduque", 290, 20.5, 125, 4.5, 8, color="#666666")
box(290, 25.8, 125, 0.5, ACCENT)

# key numbers as tiles
pct_top = top_km2 / land_km2 * 100
pct_coast = coast_km2 / land_km2 * 100
tiles = [
    (f"{peak_m:,} m" if peak_m else "—", "highest point,\nMt. Malindig", EARTH),
    (str(len(rivers)), "river watersheds\nreach the sea", ACCENT),
    (f"{pct_top:.0f}%", f"of the island drains\nto the {top_name}", ACCENT),
    (f"{pct_coast:.0f}%", "drains through short\ncoastal streams", "#5E5E5E"),
]
tw, gap = (125 - 3 * 2) / 4, 2
for i, (big, small, color) in enumerate(tiles):
    x = 290 + i * (tw + gap)
    box(x, 28, tw, 21, "#EEF3F8", radius=1.5)
    label(big, x, 30, tw, 8, 15, bold=True, color=color, align=Qt.AlignHCenter)
    label(small, x + 1, 39.5, tw - 2, 9, 6.5, color="#444444", align=Qt.AlignHCenter)

# elevation profile, filled like a cross-section of the island
header("Cross-section: Boac to Mt. Malindig", 53)
try:
    from qgis.core import Qgis
    ep = dem.elevationProperties()
    ep.setProfileSymbology(Qgis.ProfileSurfaceSymbology.FillBelow)
    ep.setProfileFillSymbol(QgsFillSymbol.createSimple({"color": "#D9BE85", "outline_style": "no"}))
    ep.setProfileLineSymbol(QgsLineSymbol.createSimple({"line_color": "#6B4E2E", "line_width": "0.4"}))
except Exception:
    pass  # older QGIS: plain line profile
PX, PY, PW, PH = 290, 59, 125, 38
prof = QgsLayoutItemElevationProfile(layout)
place(prof, PX, PY, PW, PH)
prof.setCrs(CRS)
prof.setProfileCurve(curve_geom.constGet().clone())
prof.setTolerance(50)
prof.setLayers([dem])
plot = prof.plot()
plot.setXMinimum(0)
plot.setXMaximum(curve_geom.length())
plot.setYMinimum(0)
plot.setYMaximum(1300)
plot.xAxis().setGridIntervalMajor(10000)
plot.xAxis().setGridIntervalMinor(5000)
plot.xAxis().setLabelInterval(10000)
plot.yAxis().setGridIntervalMajor(500)
plot.yAxis().setGridIntervalMinor(100)
plot.yAxis().setLabelInterval(500)
prof.refresh()
if summit_km and peak_m:  # peak callout, placed from the plot's proportions (nudge in the layout if needed)
    px = PX + 11 + (PW - 13) * summit_km / line_km
    py = PY + 2 + (PH - 9) * (1 - peak_m / 1300)
    label(f"Mt. Malindig {peak_m:,} m ▸", px - 41, py - 1.5, 40, 4, 7, bold=True, color=EARTH, align=Qt.AlignRight)
label(f"A  Boac River mouth  ·  B  south-east coast  ·  {line_km:.0f} km line  ·  metres",
      PX, PY + PH + 0.5, PW, 4, 6.5, color="#666666")

# watershed sizes as bars instead of a table
header("Land drained by each river (km²)", 106)
y0, row = 112.5, 5.2
bx, bmax = 345, 56
for i, (rank, name, km2) in enumerate(rivers):
    y = y0 + i * row
    label(f"{rank}  {name}", 290, y, 54, row, 6.8, color="#333333")
    box(bx, y + 1, bmax * km2 / top_km2, row - 2, ACCENT if i == 0 else LIGHT)
    label(f"{km2:g}", bx + bmax * km2 / top_km2 + 1, y, 14, row, 6.8, bold=(i == 0), color="#333333")
yc = y0 + len(rivers) * row + 1
box(290, yc + 1.2, 3, 3, "#CFCFCF")
label(f"Coastal slopes with no single river: {coast_km2:.0f} km²", 295, yc, 120, row, 6.8, color="#555555")

# in short
yS = yc + row + 2
box(290, yS, 125, 17, "#EEF3F8", radius=1.5)
label("In short", 293, yS + 1.5, 119, 4.5, 8, bold=True, color=ACCENT)
label(f"Marinduque's rain runs off a rugged interior and the steep cone of Mt. Malindig. "
      f"Almost a quarter of the island ({pct_top:.0f}%) drains into one river, the {top_name}, "
      f"which reaches the sea at the provincial capital. The rest is shared by {len(rivers) - 1} smaller rivers "
      f"and short coastal streams.",
      293, yS + 6, 119, 11, 7, color="#333333")

# legend
yK = yS + 20
header("Map key", yK)
legend = QgsLayoutItemLegend(layout)
legend.setTitle("")
legend.setLinkedMap(main)
place(legend, 289, yK + 5)
legend.setAutoUpdateModel(False)
legend_root = QgsLayerTree()  # global so it outlives the script
for layer, title in ((majors, "Main river"), (mids, "Tributary"), (smalls, "Small stream"),
                     (basins, "Watersheds"), (pline, "Profile line, A to B"), (dem, "Elevation (m)")):
    if layer:  # contours left out: their labels on the map explain them
        legend_root.addLayer(layer).setCustomProperty("legend/title-label", title)
legend.model().setRootGroup(legend_root)
dem_node = legend_root.findLayer(dem.id())
if dem_node:  # hide the "Band 1 (Gray)" line under Elevation
    nodes = legend.model().layerLegendNodes(dem_node)
    keep = [i for i, n in enumerate(nodes) if "band" not in str(n.data(Qt.DisplayRole)).lower()]
    QgsMapLayerLegendUtils.setLegendNodeOrder(dem_node, keep)
    legend.model().refreshLayerLegend(dem_node)
legend.setColumnCount(2)
for style, size, bold in ((QgsLegendStyle.Group, 7.5, True), (QgsLegendStyle.Subgroup, 7.5, True),
                          (QgsLegendStyle.SymbolLabel, 7, False)):
    try:
        legend.rstyle(style).setTextFormat(fmt(size, bold))
    except AttributeError:  # older QGIS
        f = QFont("Arial", int(size))
        f.setBold(bold)
        legend.rstyle(style).setFont(f)
legend.setSymbolHeight(3)
legend.setSymbolWidth(6)
legend.setFrameEnabled(False)
legend.adjustBoxSize()

# locator + credits
if ph:
    loc = QgsLayoutItemMap(layout)
    loc.setId("locator")
    place(loc, 290, 236, 42, 56)
    loc.setCrs(CRS)
    loc.setFollowVisibilityPreset(True)
    loc.setFollowVisibilityPresetName("locator")
    # phl_admin1 is in degrees; the frame is in UTM metres, so convert the extent first
    loc.zoomToExtent(QgsCoordinateTransform(ph.crs(), CRS, prj).transformBoundingBox(ph.extent()))
    loc.setBackgroundColor(QColor(SEA))
    loc.setFrameEnabled(True)
    cx, cw = 336, 79
else:
    cx, cw = 290, 125
label("Sources and method", cx, 236, cw, 5, 7.5, bold=True, color="#444444")
label(
    "Elevation: Copernicus GLO-30 DEM (ESA), via OpenTopography\n"
    "Rivers and watersheds: GRASS GIS r.watershed and r.stream.extract (D8 flow, 18 km² threshold), "
    "sub-basins grouped by outlet\nBoundaries: PSA  ·  WGS 84 / UTM 51N",
    cx, 241.5, cw, 34, 6.5, color="#555555")
label(f"Map by James Allen M. Josue  ·  {date.today():%B %Y}", cx, 285, cw, 6, 7, bold=True, color="#333333")

# ---------- export ----------
os.makedirs(OUT, exist_ok=True)
exporter = QgsLayoutExporter(layout)
img = QgsLayoutExporter.ImageExportSettings()
img.dpi = 300
r1 = exporter.exportToImage(os.path.join(OUT, "marinduque_terrain_A3.png"), img)
r2 = exporter.exportToPdf(os.path.join(OUT, "marinduque_terrain_A3.pdf"), QgsLayoutExporter.PdfExportSettings())
print("PNG:", "ok" if r1 == QgsLayoutExporter.Success else f"failed ({r1})")
print("PDF:", "ok" if r2 == QgsLayoutExporter.Success else f"failed ({r2})")
print(f"{len(rivers)} rivers; largest {top_name} {top_km2} km2 of {land_km2:.0f} km2; peak {peak_m}")
iface.openLayoutDesigner(layout)
