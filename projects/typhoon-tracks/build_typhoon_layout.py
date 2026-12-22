# Builds the A3 "Typhoon tracks across the Philippines" layout and exports PNG + PDF.
# Run inside QGIS: Plugins > Python Console > Show Editor > Open this file > Run.
# Needs the project open with par, tracks_par_v2, highlight storm and phl_admin1.
# Missing mq_hits / mq_storms / mq_buffer are loaded from data/processed; missing map themes are created.

import glob
import os
from collections import Counter
import processing
from datetime import date
from qgis.core import (
    QgsProject, QgsPrintLayout, QgsLayoutItemPage, QgsLayoutItemMap, QgsLayoutItemLabel,
    QgsLayoutItemShape, QgsLayoutItemLegend, QgsLayoutItemPicture, QgsLayoutItemScaleBar,
    QgsLayoutItemMapGrid, QgsLayoutItemMapOverview, QgsLayoutExporter, QgsLayoutPoint,
    QgsLayoutSize, QgsUnitTypes, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
    QgsFillSymbol, QgsLineSymbol, QgsTextFormat, QgsLayerTree, QgsSymbolLayerUtils,
    QgsVectorLayer, QgsMapLayerStyle, QgsMapThemeCollection,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor, QFont
from qgis.utils import iface

BASE = os.path.dirname(QgsProject.instance().fileName())  # folder of the open .qgz
OUT = os.path.join(BASE, "exports")
LAYOUT_NAME = "typhoon_tracks_A3_auto"  # separate name so a hand-made layout is never touched
CRS = QgsCoordinateReferenceSystem("EPSG:32651")
MM = QgsUnitTypes.LayoutMillimeters
LOCAL_NAMES = {"GONI": "Rolly", "HAIYAN": "Yolanda"}  # PAGASA names for storms named on the map

prj = QgsProject.instance()


def lyr(*names):
    # Loose match: ignores case, spaces vs underscores, and extra text after the name.
    norm = lambda s: s.strip().lower().replace(" ", "_")
    layers = list(prj.mapLayers().values())
    for n in names:
        exact = [l for l in layers if norm(l.name()) == norm(n)]
        if exact:
            return exact[0]
    for n in names:
        loose = [l for l in layers if norm(l.name()).startswith(norm(n) + "_")]
        if loose:
            return loose[0]
    raise Exception(f"Layer not found, tried: {names}. Layers in this project: {[l.name() for l in layers]}")


PROC = os.path.join(BASE, "data", "processed")


def have(name):
    try:
        return lyr(name)
    except Exception:
        return None


def load(path, name):
    layer = QgsVectorLayer(path, name, "ogr")
    if not layer.isValid():
        raise Exception(f"Could not load {path}. Files in data/processed: {os.listdir(PROC)}")
    prj.addMapLayer(layer)
    return layer


tracks = lyr("tracks_par_v2", "tracks_par")
par = lyr("par")
highlight = lyr("highlight storm", "highlight_storm")
land = lyr("phl_admin1")
hits = have("mq_hits") or load(os.path.join(PROC, "mq_hits.gpkg"), "mq_hits")

buffer_ = have("mq_buffer")
buffer_new = buffer_ is None
if buffer_new:  # newest *buffer*.gpkg in data/processed
    files = sorted(glob.glob(os.path.join(PROC, "*buffer*.gpkg")), key=os.path.getmtime, reverse=True)
    if not files:
        raise Exception(f"No buffer GeoPackage found. Files in data/processed: {os.listdir(PROC)}")
    buffer_ = load(files[0], "mq_buffer")

# Rebuilt from mq_hits instead of trusting old files (an earlier mq_storms.gpkg held the wrong storms).
storms = have("mq_storms")
storms_new = storms is None
if storms_new:
    path = os.path.join(PROC, "mq_storms_auto.gpkg")
    if not os.path.exists(path):
        sids = sorted({f["SID"] for f in hits.getFeatures()})
        expr = '"SID" IN (' + ",".join(f"'{s}'" for s in sids) + ")"
        processing.run("native:extractbyexpression", {"INPUT": tracks, "EXPRESSION": expr, "OUTPUT": path})
    storms = load(path, "mq_storms")

if storms_new:  # same colours/symbol levels as the main tracks
    style = QgsMapLayerStyle()
    style.readFromLayer(tracks)
    style.writeToLayer(storms)
if buffer_new:  # dashed outline, no fill
    buffer_.renderer().setSymbol(QgsFillSymbol.createSimple(
        {"style": "no", "outline_color": "#555555", "outline_width": "0.4", "outline_style": "dash"}))
hits_node = prj.layerTreeRoot().findLayer(hits.id())
if hits_node:
    hits_node.setItemVisibilityChecked(False)

try:
    towns = [lyr("lvl 3 marinduque")]
except Exception:
    towns = []
    print("Note: no 'lvl 3 marinduque' layer, so the inset shows no town names.")


def ensure_theme(name, layers):
    themes = prj.mapThemeCollection()
    if name in themes.mapThemes():
        return
    rec = QgsMapThemeCollection.MapThemeRecord()
    rec.setLayerRecords([QgsMapThemeCollection.MapThemeLayerRecord(l) for l in layers])
    themes.insert(name, rec)
    print(f"Created map theme '{name}'")


ensure_theme("main", [par, highlight, tracks, land])
ensure_theme("inset", [buffer_, storms, *towns, land])
for l in (hits, storms, buffer_):
    l.triggerRepaint()

# ---------- numbers ----------
seasons = [f["SEASON"] for f in tracks.getFeatures()]
y0, y1 = min(seasons), max(seasons)
n_par = len({f["SID"] for f in tracks.getFeatures()})

first_hit, strongest, ty_sids = {}, None, set()
for f in hits.getFeatures():
    sid, t = f["SID"], str(f["ISO_TIME"])
    if sid not in first_hit or t < first_hit[sid]:
        first_hit[sid] = t
    if (f["cat_rank"] or 0) >= 4:
        ty_sids.add(sid)
    w = f["WMO_WIND"]
    if w and (strongest is None or w > strongest["WMO_WIND"]):
        strongest = f

n_mq = len(first_hit)
per_month = Counter(int(t[5:7]) for t in first_hit.values())  # month the storm entered the zone (UTC)
s_name = strongest["NAME"]
s_label = f"{LOCAL_NAMES[s_name]} ({s_name.title()})" if s_name in LOCAL_NAMES else s_name.title()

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


def label(text, x, y, w, h, size, bold=False, color="#222222", align=Qt.AlignLeft):
    lbl = QgsLayoutItemLabel(layout)
    lbl.setText(text)
    fmt = QgsTextFormat()
    font = QFont("Arial")
    font.setBold(bold)
    fmt.setFont(font)
    fmt.setSize(size)
    fmt.setColor(QColor(color))
    lbl.setTextFormat(fmt)
    lbl.setHAlign(align)
    return place(lbl, x, y, w, h)


# main map
main = QgsLayoutItemMap(layout)
main.setId("main_map")
place(main, 5, 5, 280, 287)
main.setCrs(CRS)
main.setFollowVisibilityPreset(True)
main.setFollowVisibilityPresetName("main")
bms = [b for b in prj.bookmarkManager().bookmarks() if b.name() == "main_extent"]
if bms:
    ext = QgsCoordinateTransform(bms[0].extent().crs(), CRS, prj).transformBoundingBox(bms[0].extent())
else:
    ext = QgsCoordinateTransform(par.crs(), CRS, prj).transformBoundingBox(par.extent())
    ext.scale(1.15)
main.zoomToExtent(ext)
main.setFrameEnabled(True)

grid = QgsLayoutItemMapGrid("graticule", main)
main.grids().addGrid(grid)
grid.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
grid.setIntervalX(5)
grid.setIntervalY(5)
grid.setLineSymbol(QgsLineSymbol.createSimple({"color": "110,110,110,90", "width": "0.1"}))
grid.setAnnotationEnabled(True)
grid.setAnnotationFormat(QgsLayoutItemMapGrid.DecimalWithSuffix)
grid.setAnnotationPrecision(0)
for side in (QgsLayoutItemMapGrid.Left, QgsLayoutItemMapGrid.Right,
             QgsLayoutItemMapGrid.Top, QgsLayoutItemMapGrid.Bottom):
    grid.setAnnotationPosition(QgsLayoutItemMapGrid.InsideMapFrame, side)

# title
label("Typhoon Tracks Across the Philippines", 290, 5, 125, 10, 18, bold=True)
label(f"{n_par} tropical cyclones that entered the PAR, {y0}–{y1}", 290, 16, 125, 8, 10, color="#555555")

# inset + its location box on the main map
label("Marinduque: storms within 100 km", 290, 27, 125, 5, 9, bold=True)
inset = QgsLayoutItemMap(layout)
inset.setId("inset_map")
place(inset, 290, 33, 125, 90)
inset.setCrs(CRS)
inset.setFollowVisibilityPreset(True)
inset.setFollowVisibilityPresetName("inset")
e = buffer_.extent()
e.scale(1.08)
inset.zoomToExtent(e)
inset.setFrameEnabled(True)

ov = QgsLayoutItemMapOverview("inset area", main)
main.overviews().addOverview(ov)
ov.setLinkedMap(inset)
ov.setFrameSymbol(QgsFillSymbol.createSimple(
    {"color": "0,0,0,0", "outline_color": "#111111", "outline_width": "0.5"}))

# stats
years = y1 - y0 + 1
label(
    f"{n_mq} storms passed within 100 km of Marinduque ({n_mq / years:.1f} a year)\n"
    f"{len(ty_sids)} of them at typhoon strength or stronger while in the zone\n"
    f"Strongest to enter the zone: {s_label}, {strongest['SEASON']}",
    290, 126, 125, 30, 9)

# monthly bar chart (plain layout shapes, no plugin)
label(f"Storms near Marinduque by month entered, all years {y0}–{y1} combined", 290, 157, 125, 5, 9, bold=True)
top, base = 168.0, 205.0
peak = max(per_month.values()) if per_month else 1
slot, bar_w = 125 / 12, 7.0
for i, m in enumerate("JFMAMJJASOND", start=1):
    n = per_month.get(i, 0)
    x = 290 + (i - 1) * slot + (slot - bar_w) / 2
    h = (base - top) * n / peak
    if n:
        bar = QgsLayoutItemShape(layout)
        bar.setShapeType(QgsLayoutItemShape.Rectangle)
        bar.setSymbol(QgsFillSymbol.createSimple({"color": "#378ADD", "outline_style": "no"}))
        place(bar, x, base - h, bar_w, h)
    label(str(n), x - 2, base - h - 4.5, bar_w + 4, 4, 7, color="#444444", align=Qt.AlignHCenter)
    label(m, x - 2, base + 1, bar_w + 4, 5, 8, align=Qt.AlignHCenter)

# legend
legend = QgsLayoutItemLegend(layout)
legend.setTitle("Legend")
legend.setLinkedMap(main)
place(legend, 290, 217)
legend.setAutoUpdateModel(False)
legend_root = QgsLayerTree()  # kept as a global so it outlives the script
for layer, title in (
    (tracks, "Storm strength along the track (PAGASA scale)"),
    (highlight, "Typhoon Yolanda (Haiyan), November 2013"),
    (par, "Philippine Area of Responsibility (PAR)"),
    (buffer_, "100 km zone around Marinduque (inset)"),
):
    legend_root.addLayer(layer).setCustomProperty("legend/title-label", title)
legend.model().setRootGroup(legend_root)
legend.adjustBoxSize()

# north arrow + scale bar on the main map
arrow = QgsLayoutItemPicture(layout)
arrow.setPicturePath(QgsSymbolLayerUtils.svgSymbolNameToPath("arrows/NorthArrow_02.svg", prj.pathResolver()))
arrow.setLinkedMap(main)
arrow.setNorthMode(QgsLayoutItemPicture.TrueNorth)
place(arrow, 12, 252, 12, 18)

sb = QgsLayoutItemScaleBar(layout)
sb.setStyle("Single Box")
sb.setLinkedMap(main)
sb.setUnits(QgsUnitTypes.DistanceKilometers)
sb.setUnitLabel("km")
sb.setNumberOfSegmentsLeft(0)
sb.setNumberOfSegments(2)
sb.setUnitsPerSegment(250)
place(sb, 30, 276)
sb.update()

# credits
label(
    "Data: NOAA NCEI IBTrACS v04r01 (WMO/JMA 10-min winds); boundaries: PSA. Strength classes are "
    "PAGASA's km/h thresholds converted to knots. PAR per PAGASA; the southernmost Tawi-Tawi islets lie "
    f"outside it. Projection: WGS 84 / UTM 51N.\nMap by James Allen M. Josue, {date.today():%B %Y}",
    290, 272, 125, 20, 7, color="#555555")

# ---------- export ----------
os.makedirs(OUT, exist_ok=True)
exporter = QgsLayoutExporter(layout)
img = QgsLayoutExporter.ImageExportSettings()
img.dpi = 300
r1 = exporter.exportToImage(os.path.join(OUT, "typhoon_tracks_A3.png"), img)
r2 = exporter.exportToPdf(os.path.join(OUT, "typhoon_tracks_A3.pdf"), QgsLayoutExporter.PdfExportSettings())
print("PNG:", "ok" if r1 == QgsLayoutExporter.Success else f"failed ({r1})")
print("PDF:", "ok" if r2 == QgsLayoutExporter.Success else f"failed ({r2})")
print(f"Stats: {n_par} PAR storms {y0}-{y1}; {n_mq} near Marinduque; {len(ty_sids)} typhoon+; strongest {s_label}")
iface.openLayoutDesigner(layout)
