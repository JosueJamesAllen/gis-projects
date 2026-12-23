# GIS portfolio

Plain HTML/CSS, no build step. On Netlify: build command empty, publish directory = repo root.

## CV

`James-Allen-Josue-CV.pdf` is printed from `cv.html`. It is public, so keep phone numbers and references out. After editing `cv.html`, regenerate it (one A4 page):

```
msedge --headless=new --no-pdf-header-footer --print-to-pdf=James-Allen-Josue-CV.pdf cv.html
```

## Add a project

1. Copy `projects/typhoon-tracks/` to `projects/<new-name>/` and delete the old map, PDF and script from the copy.
2. From the QGIS layout, export JPG at **150 dpi** → `map.jpg` and at **60 dpi** → `thumb.jpg`. Add the PDF and any scripts.
3. Edit the text in `projects/<new-name>/index.html`, including the `og:` share tags. Add an `og.jpg` (1200×630 crop of the map area only) for link previews; the home page card uses it too.
4. In `index.html`, copy one `<a class="card">` block to the top of the grid (newest first; the first card is shown large) and point it at the new folder.
