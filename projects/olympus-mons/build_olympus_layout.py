# Builds the A3 "The volcano the size of the Philippines" layout and exports PNG + PDF.
# Run inside QGIS with olympus-mons.qgz open:
#   Plugins > Python Console > Show Editor > Open this file > Run.
# Needs these layers in the project: olympus_dem_laea, olympus_hillshade, olympus_contours,
# ph_on_mars, profile_line. The Mars locator globe is made once from the global DEM in data\raw
# (takes a minute the first time, then it is reused).

import os
from datetime import date
from qgis.core import (
    QgsProject, QgsPrintLayout, QgsLayoutItemPage, QgsLayoutItemMap, QgsLayoutItemLabel,
    QgsLayoutItemLegend, QgsLayoutItemPicture, QgsLayoutItemScaleBar, QgsLayoutItemShape,
    QgsLayoutItemPolygon, QgsLayoutItemPolyline, QgsLayoutExporter, QgsLayoutPoint, QgsLayoutSize,
    QgsLayoutMeasurement, QgsUnitTypes, QgsCoordinateReferenceSystem, QgsTextFormat, QgsLayerTree,
    QgsSymbolLayerUtils, QgsRasterLayer, QgsMapThemeCollection, QgsFillSymbol, QgsLineSymbol,
    QgsSingleSymbolRenderer, QgsLegendStyle, QgsMapLayerLegendUtils, QgsPointXY,
)
from qgis.PyQt.QtCore import Qt, QPointF
from qgis.PyQt.QtGui import QColor, QFont, QPolygonF
from qgis.utils import iface

BASE = os.path.dirname(QgsProject.instance().fileName())  # folder of the open .qgz
PROC = os.path.join(BASE, "data", "processed")
RAW_DEM = os.path.join(BASE, "data", "raw", "Mars_MGS_MOLA_DEM_mosaic_global_463m.tif")
OUT = os.path.join(BASE, "exports")
LAYOUT_NAME = "olympus_A3_auto"
MM = QgsUnitTypes.LayoutMillimeters
EVEREST_KM, MAYON_KM = 8.849, 2.463
ACCENT, DARK, PALE, TILE = "#B8592F", "#2B1610", "#F5E6D3", "#F7EFE7"

prj = QgsProject.instance()


def lyr(*names):
    norm = lambda s: s.strip().lower().replace(" ", "_")
    for n in names:
        for l in prj.mapLayers().values():
            if norm(l.name()) == norm(n):
                return l
    return None


def need(*names):
    l = lyr(*names)
    if l is None:
        raise Exception(f"Layer not found: {names}. Layers in this project: {[x.name() for x in prj.mapLayers().values()]}")
    return l


dem = need("olympus_dem_laea")
hs = need("olympus_hillshade")
contours = lyr("olympus_contours")
ph = need("ph_on_mars")
pline = need("profile_line")
CRS = dem.crs()
for l in (hs, contours, ph, pline):  # same Mars LAEA definition; make QGIS treat them as one CRS
    if l and l.crs() != CRS:
        l.setCrs(CRS)

# ---------- styles for the helper layers ----------
ph.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
    {"color": "255,255,255,30", "outline_color": "#FFFFFF", "outline_width": "0.45"})))
pline.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
    {"line_color": "#FFD45C", "line_width": "0.5", "line_style": "dash", "capstyle": "round"})))
for l in (ph, pline):
    l.triggerRepaint()

# ---------- numbers ----------
peak_m = dem.dataProvider().bandStatistics(1).maximumValue
ph_km2 = sum(f.geometry().area() for f in ph.getFeatures()) / 1e6
line = next(pline.getFeatures()).geometry()
L = line.length()
prov = dem.dataProvider()
N = 600
prof = []
for i in range(N + 1):
    d = L * i / N
    p = line.interpolate(d).asPoint()
    v, ok = prov.sample(QgsPointXY(p), 1)
    if ok and v > -30000:
        prof.append((d / 1000, v / 1000))
L_km = L / 1000
top_d, top_z = max(prof, key=lambda t: t[1])

# ---------- Mars locator globe (made once) ----------
globe = lyr("mars_globe")
globe_path = os.path.join(PROC, "mars_globe_ortho.tif")
ORTHO = "+proj=ortho +lat_0=18.65 +lon_0=-133.8 +R=3396190 +units=m +no_defs"
if globe is None and os.path.exists(RAW_DEM):
    try:
        from osgeo import gdal
        if not os.path.exists(globe_path):
            print("Making the locator globe from the global DEM (about a minute)...")
            small = os.path.join(PROC, "mars_global_small.tif")
            gdal.Translate(small, RAW_DEM, width=1440, height=720, resampleAlg="average")
            gdal.Warp(globe_path, small, dstSRS=ORTHO, width=700, height=700, resampleAlg="bilinear",
                      dstNodata=-32768, errorThreshold=0, warpOptions=["SOURCE_EXTRA=100"])
        globe = QgsRasterLayer(globe_path, "mars_globe")
        if globe.isValid():
            globe.setRenderer(dem.renderer().clone())
            prj.addMapLayer(globe)
            node = prj.layerTreeRoot().findLayer(globe.id())
            if node:
                node.setItemVisibilityChecked(False)  # only the locator frame shows it
        else:
            globe = None
    except Exception as e:
        print("Locator globe skipped:", e)
        globe = None

# ---------- map themes ----------
themes = prj.mapThemeCollection()


def set_theme(name, layers):
    rec = QgsMapThemeCollection.MapThemeRecord()
    rec.setLayerRecords([QgsMapThemeCollection.MapThemeLayerRecord(l) for l in layers if l])
    if name in themes.mapThemes():
        themes.update(name, rec)
    else:
        themes.insert(name, rec)


set_theme("om_main", [dem, hs, contours, ph, pline])
if globe:
    set_theme("om_locator", [globe])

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


def fmt(size, bold=False, italic=False, color="#222222", halo=None):
    f = QgsTextFormat()
    font = QFont("Arial")
    font.setBold(bold)
    font.setItalic(italic)
    f.setFont(font)
    f.setSize(size)
    f.setColor(QColor(color))
    if halo:
        b = f.buffer()
        b.setEnabled(True)
        b.setSize(0.8)
        b.setColor(QColor(halo))
        b.setOpacity(0.85)
        f.setBuffer(b)
    return f


def label(text, x, y, w, h, size, bold=False, italic=False, color="#222222", align=Qt.AlignLeft,
          halo=None, valign=Qt.AlignTop):
    lbl = QgsLayoutItemLabel(layout)
    lbl.setText(text)
    lbl.setTextFormat(fmt(size, bold, italic, color, halo))
    lbl.setHAlign(align)
    lbl.setVAlign(valign)
    lbl.setMarginX(0)
    lbl.setMarginY(0)
    return place(lbl, x, y, w, h)


def box(x, y, w, h, color, radius=0, ellipse=False, outline=None):
    shp = QgsLayoutItemShape(layout)
    shp.setShapeType(QgsLayoutItemShape.Ellipse if ellipse else QgsLayoutItemShape.Rectangle)
    props = {"color": color, "outline_style": "no"}
    if outline:
        props.update({"outline_style": "solid", "outline_color": outline, "outline_width": "0.3"})
    shp.setSymbol(QgsFillSymbol.createSimple(props))
    if radius:
        shp.setCornerRadius(QgsLayoutMeasurement(radius, MM))
    return place(shp, x, y, w, h)


def poly(points, fill, outline=None, width="0.25"):
    item = QgsLayoutItemPolygon(QPolygonF([QPointF(x, y) for x, y in points]), layout)
    props = {"color": fill, "outline_style": "no"}
    if outline:
        props.update({"outline_style": "solid", "outline_color": outline, "outline_width": width})
    item.setSymbol(QgsFillSymbol.createSimple(props))
    layout.addLayoutItem(item)
    return item


def pl(points, color, width="0.15", style="solid"):
    item = QgsLayoutItemPolyline(QPolygonF([QPointF(x, y) for x, y in points]), layout)
    item.setSymbol(QgsLineSymbol.createSimple({"line_color": color, "line_width": width, "line_style": style}))
    layout.addLayoutItem(item)
    return item


# ---------- main map ----------
MX, MY, MW, MH = 5, 5, 280, 287
main = QgsLayoutItemMap(layout)
main.setId("main_map")
place(main, MX, MY, MW, MH)
main.setCrs(CRS)
main.setFollowVisibilityPreset(True)
main.setFollowVisibilityPresetName("om_main")
ext = ph.extent()
ext.scale(1.07)
main.zoomToExtent(ext)
main.setScale((int(main.scale() / 250000) + 1) * 250000)
main.setBackgroundColor(QColor(DARK))
main.setFrameEnabled(True)
e = main.extent()


def ml(x, y):
    # map metres -> layout mm
    return (MX + (x - e.xMinimum()) / e.width() * MW, MY + (e.yMaximum() - y) / e.height() * MH)


# callouts on the map (positions in Mars LAEA metres)
cx, cy = ml(0, 0)
label("Summit calderas ▸", cx - 41, cy - 2, 40, 4, 7.5, bold=True, color=PALE, align=Qt.AlignRight, halo=DARK)
ex, ey = ml(262000, -7000)
label("◂ Cliff ring, up to 8 km tall", ex + 1, ey - 2, 45, 4, 7.5, bold=True, color=PALE, halo=DARK)
ax_, ay_ = ml(-470000, 430000)
label("Aureole: grooved lobes\nof ancient landslides", ax_ - 22, ay_ - 4, 44, 8, 7, italic=True,
      color=PALE, align=Qt.AlignHCenter, halo=DARK)
for name, x, y in (("Luzon", -107000, 476000), ("Visayas", 175000, -121000),
                   ("Mindanao", 331000, -485000), ("Palawan", -373000, -263000)):
    lx, ly = ml(x, y)
    label(name, lx - 15, ly - 2, 30, 4, 8, italic=True, color="#FFFFFF", align=Qt.AlignHCenter, halo=DARK)
mx_, my_ = ml(-3250, 154875)
box(mx_ - 0.9, my_ - 0.9, 1.8, 1.8, "#FFD45C", ellipse=True, outline=DARK)
label("Marinduque", mx_ + 1.6, my_ - 2, 22, 4, 6.5, bold=True, color="#FFD45C", halo=DARK)
pa = line.interpolate(0).asPoint()
pb = line.interpolate(L).asPoint()
for t, p, dx in (("A", pa, -5), ("B", pb, 1.5)):
    lx, ly = ml(p.x(), p.y())
    label(t, lx + dx, ly - 2.5, 4, 5, 10, bold=True, color="#FFD45C", halo=DARK)

arrow = QgsLayoutItemPicture(layout)
arrow.setPicturePath(QgsSymbolLayerUtils.svgSymbolNameToPath("arrows/NorthArrow_02.svg", prj.pathResolver()))
arrow.setLinkedMap(main)
arrow.setNorthMode(QgsLayoutItemPicture.GridNorth)  # map is centred on the volcano, so up is north there
arrow.setSvgFillColor(QColor(PALE))
place(arrow, 266, 12, 12, 18)

sb = QgsLayoutItemScaleBar(layout)
sb.setStyle("Single Box")
sb.setLinkedMap(main)
sb.setUnits(QgsUnitTypes.DistanceKilometers)
sb.setUnitLabel("km")
sb.setNumberOfSegmentsLeft(0)
sb.setNumberOfSegments(4)
sb.setUnitsPerSegment(100)
sb.setTextFormat(fmt(7, color=PALE))
sb.setFillColor(QColor(PALE))
sb.setFillColor2(QColor(DARK))
sb.setLineColor(QColor(PALE))
place(sb, 12, 278)
sb.update()

# ---------- right column ----------
X0, W = 290, 125


def header(text, y):
    box(X0, y + 0.5, 1.2, 4.2, ACCENT)
    label(text, X0 + 3, y, W - 3, 5.5, 9.5, bold=True)


label("The volcano the size\nof the Philippines", X0, 4, W, 17, 19, bold=True)
label("How big is Olympus Mons, the tallest volcano in the solar system?", X0, 21.5, W, 5, 8.5,
      bold=True, italic=True, color=ACCENT)
label("Olympus Mons on Mars, with the Philippines drawn on top at true size", X0, 27, W, 4.5, 7.5,
      color="#666666")
box(X0, 32.3, W, 0.5, ACCENT)

tiles = [
    (f"{peak_m / 1000:.1f} km", "summit above Mars'\naverage level (datum)"),
    ("~600 km", "across its base,\nedge to edge"),
    (f"{peak_m / 1000 / EVEREST_KM:.1f}×", "the height of\nMount Everest"),
    ("8 km", "tall cliffs ring\nthe base (at most)"),
]
tw, gap = (W - 3 * 2) / 4, 2
for i, (big, small) in enumerate(tiles):
    x = X0 + i * (tw + gap)
    box(x, 34.5, tw, 21, TILE, radius=1.5)
    label(big, x, 36.5, tw, 8, 14, bold=True, color=ACCENT, align=Qt.AlignHCenter)
    label(small, x + 1, 46, tw - 2, 9, 6.5, color="#444444", align=Qt.AlignHCenter)

# same area, different shape
header("Same ground, different shape (area, km²)", 59)
bars = [("Olympus Mons", 300000, "~300,000", ACCENT), ("Philippines (land)", ph_km2, f"{ph_km2:,.0f}", "#7A321B")]
bx, bmax = X0 + 33, 72
for i, (name, v, txt, col) in enumerate(bars):
    y = 65.5 + i * 6
    label(name, X0, y + 0.6, 32, 5, 7, color="#333333")
    box(bx, y + 1, bmax * v / 300000, 3.6, col)
    label(txt, bx + bmax * v / 300000 + 1.5, y + 0.6, 20, 5, 7, bold=True, color="#333333")
label("The islands are spread over 1,800 km of sea, so they look bigger. Packed together, "
      "their land would roughly fill the volcano's base.", X0, 78.5, W, 8, 6.8, italic=True, color="#555555")

# cross-section, drawn as shapes so Everest and Mayon sit on the same scale
header("Cross-section A to B, with Earth's mountains to scale", 88)
CX, CY, CW, CH = X0 + 8, 95, W - 8, 37
ZMIN, ZMAX = -4.0, 24.0


def cp(d, z):
    return CX + d / L_km * CW, CY + CH - (z - ZMIN) / (ZMAX - ZMIN) * CH


for z in (0, 5, 10, 15, 20):
    y = cp(0, z)[1]
    pl([(CX, y), (CX + CW, y)], "#CFCFCF" if z else "#9A9A9A", "0.12" if z else "0.2")
    label(f"{z}", X0, y - 1.8, 6.5, 3.6, 6.5, color="#666666", align=Qt.AlignRight)
for d in range(0, int(L_km) + 1, 200):
    x = cp(d, 0)[0]
    label(f"{d}", x - 6, CY + CH + 0.8, 12, 3.6, 6.5, color="#666666", align=Qt.AlignHCenter)
poly([cp(*p) for p in prof] + [cp(prof[-1][0], ZMIN), cp(prof[0][0], ZMIN)], "#DFA06A", "#7A321B", "0.3")
for name, km, d, half in (("Mayon", MAYON_KM, L_km * 0.80, 12), ("Everest", EVEREST_KM, L_km * 0.91, 22)):
    poly([cp(d - half, 0), cp(d, km), cp(d + half, 0)], "#8E99A4", "#3F4A55", "0.25")
    tx, ty = cp(d, km)
    label(f"{name}\n{km:.1f} km", tx - 10, ty - 7.5, 20, 7, 6.3, bold=True, color="#3F4A55", align=Qt.AlignHCenter)
tx, ty = cp(top_d, top_z)
label(f"{top_z:.1f} km on this line", tx - 15, ty - 4.5, 30, 4, 6.5, bold=True, color="#7A321B", align=Qt.AlignHCenter)
label("A", CX - 1, CY + CH - 10, 4, 4, 8, bold=True, color="#7A321B")
label("B", CX + CW - 3, CY + CH - 10, 4, 4, 8, bold=True, color="#7A321B")
ve = (CH / (ZMAX - ZMIN)) / (CW / L_km)
label(f"Km above datum (left) and along the line (bottom)  ·  {L_km:.0f} km line  ·  "
      f"heights stretched {ve:.0f}× so they show  ·  Earth peaks: height above sea level",
      X0, CY + CH + 5, W, 7, 6.2, color="#666666")

# in short
yS = 145
box(X0, yS, W, 24, TILE, radius=1.5)
label("In short", X0 + 3, yS + 1.5, W - 6, 4.5, 8, bold=True, color=ACCENT)
label(f"Olympus Mons rises {peak_m / 1000:.1f} km above Mars' average level, about "
      f"{peak_m / 1000 / EVEREST_KM:.1f} times the height of Everest. It is so broad that its slopes are "
      "only a few degrees: standing on it, you would hardly notice you were on a mountain. "
      "Its base covers about as much ground as every island of the Philippines put together.",
      X0 + 3, yS + 6.5, W - 6, 17, 7, color="#333333")

# legend
yK = 173
header("Map key", yK)
legend = QgsLayoutItemLegend(layout)
legend.setTitle("")
legend.setLinkedMap(main)
place(legend, X0, yK + 6)
legend.setAutoUpdateModel(False)
legend_root = QgsLayerTree()
for layer, title in ((ph, "Philippines, true size"), (pline, "Cross-section line, A to B"),
                     (contours, "Contours every 2 km"), (dem, "Elevation (m above datum)")):
    if layer:
        legend_root.addLayer(layer).setCustomProperty("legend/title-label", title)
legend.model().setRootGroup(legend_root)
dn = legend_root.findLayer(dem.id())
if dn:  # drop the "Band 1 (Gray)" line
    nodes = legend.model().layerLegendNodes(dn)
    QgsMapLayerLegendUtils.setLegendNodeOrder(
        dn, [i for i, n in enumerate(nodes) if "band" not in str(n.data(Qt.DisplayRole)).lower()])
    legend.model().refreshLayerLegend(dn)
legend.setColumnCount(2)
for style, size, bold in ((QgsLegendStyle.Group, 7.5, True), (QgsLegendStyle.Subgroup, 7.5, True),
                          (QgsLegendStyle.SymbolLabel, 7, False)):
    try:
        legend.rstyle(style).setTextFormat(fmt(size, bold, color=PALE))
    except AttributeError:
        f = QFont("Arial", int(size))
        f.setBold(bold)
        legend.rstyle(style).setFont(f)
        legend.setFontColor(QColor(PALE))
legend.setSymbolHeight(3)
legend.setSymbolWidth(6)
legend.setFrameEnabled(False)
legend.setBackgroundEnabled(True)  # dark panel so the white outline and cream contours show
legend.setBackgroundColor(QColor(DARK))
legend.setBoxSpace(3)
legend.adjustBoxSize()

# locator globe + credits
if globe:
    loc = QgsLayoutItemMap(layout)
    loc.setId("locator")
    place(loc, X0, 236, 42, 42)
    loc.setCrs(globe.crs())
    loc.setFollowVisibilityPreset(True)
    loc.setFollowVisibilityPresetName("om_locator")
    loc.zoomToExtent(globe.extent())
    loc.setBackgroundColor(QColor("#FFFFFF"))
    loc.setFrameEnabled(False)
    box(X0 + 21 - 2.2, 236 + 21 - 2.2, 4.4, 4.4, "255,255,255,0", ellipse=True, outline="#FFFFFF")
    label("Olympus Mons on Mars", X0, 279, 42, 4, 6.5, bold=True, color="#444444", align=Qt.AlignHCenter)
    sx, sw = X0 + 46, W - 46
else:
    sx, sw = X0, W
label("Sources and method", sx, 236, sw, 5, 7.5, bold=True, color="#444444")
label("Elevation: NASA Mars Global Surveyor MOLA DEM, 463 m (USGS Astrogeology)\n"
      "Philippines: national boundary (OCHA/HDX COD, PSA), simplified to 500 m and moved to Mars "
      "at true size with matching equal-area projections\n"
      "Area, width and cliff height: published estimates (Wikipedia, Olympus Mons). "
      "Peak and cross-section: measured from the DEM\n"
      "Projection: Lambert azimuthal equal-area on a Mars sphere (R = 3,396.19 km), centred on the volcano",
      sx, 241.5, sw, 40, 6.3, color="#555555")
label(f"Map by James Allen M. Josue  ·  {date.today():%B %Y}", sx, 285, sw, 6, 7, bold=True, color="#333333")

# ---------- export ----------
os.makedirs(OUT, exist_ok=True)
exporter = QgsLayoutExporter(layout)
img = QgsLayoutExporter.ImageExportSettings()
img.dpi = 300
r1 = exporter.exportToImage(os.path.join(OUT, "olympus_mons_A3.png"), img)
r2 = exporter.exportToPdf(os.path.join(OUT, "olympus_mons_A3.pdf"), QgsLayoutExporter.PdfExportSettings())
print("PNG:", "ok" if r1 == QgsLayoutExporter.Success else f"failed ({r1})")
print("PDF:", "ok" if r2 == QgsLayoutExporter.Success else f"failed ({r2})")
print(f"peak {peak_m:.0f} m; Philippines {ph_km2:,.0f} km2; line {L_km:.0f} km; stretch {ve:.1f}x; globe {'yes' if globe else 'no'}")
iface.openLayoutDesigner(layout)
