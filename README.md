# GIS portfolio

Plain HTML/CSS, no build step. On Netlify: build command empty, publish directory = repo root.

## Add a project

1. Copy `projects/typhoon-tracks/` to `projects/<new-name>/` and delete the old map, PDF and script from the copy.
2. From the QGIS layout, export JPG at **150 dpi** → `map.jpg` and at **60 dpi** → `thumb.jpg`. Add the PDF and any scripts.
3. Edit the text in `projects/<new-name>/index.html`, including the `og:` share tags. Add an `og.jpg` (1200×630 crop of the map) for link previews.
4. In `index.html`, copy one `<a class="card">` block (newest first) and point it at the new folder.
