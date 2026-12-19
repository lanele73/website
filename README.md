# Photography Portfolio Website

A simple, elegant photography portfolio designed for GitHub Pages. Images are delivered from [Cloudinary](https://cloudinary.com/) so the repository stays small; the gallery is driven by `photos.js` and `script.js`.

## Quick start

### 1. Cloudinary

1. Create a [Cloudinary](https://cloudinary.com/) account if you have not already.
2. In the dashboard, copy your **cloud name** (not the API secret).
3. Open [photos.js](photos.js) and set `CLOUDINARY_CLOUD_NAME` to that value.

You do **not** need an API key or secret for the public site: delivery URLs only use the cloud name and each image’s **public ID**. Use the API key and secret only for uploads or server-side tools, and never commit the secret to this repo.

### 2. Publish photos from Lightroom

[publish_photos.py](publish_photos.py) takes JPEG exports, removes private metadata,
uploads them to Cloudinary and adds them to `photos.js`, including the map location
and aspect ratio. It needs `exiftool` (`brew install exiftool`) and the
dashboard-provided `CLOUDINARY_URL` in the ignored `.env` file.

1. In Lightroom, give each photo a **Title** (it becomes the caption) and export it
   with metadata **All, including location** into
   `~/Pictures/Lightroom Saved Photos/cloudinary` (or pass `--folder`).
   Name the file after the photo, e.g. `tam_coc_field.jpg`.
2. `python3 publish_photos.py` shows what it would do and changes nothing.
3. `python3 publish_photos.py --upload` publishes.
4. Review `git diff photos.js`, then commit and push.

The script reads the title, GPS and country from each file. It strips everything
except copyright and the color profile before upload, so the GPS is never public in
the image; the map pin uses the coordinates written to `photos.js`. Lightroom's
English country names are translated with `COUNTRY_NAMES` in the script; add a line
when you publish from a new country. Your export files are only read.

To **replace** a photo already on the site (for example after a new edit), export it
with the file name of its `publicId` without the 6-character suffix (`banff.jpg` for
`banff_xcehev`). The script keeps the public ID, title and location, updates the
aspect ratio, and refuses if the file's Lightroom title belongs to a different photo.
Files it has already published are skipped, so leftover files in the folder are harmless.

### 3. Configure the gallery

Edit [photos.js](photos.js): adjust the `photos` array (`publicId`, `title`,
`location`, `coordinates` and `aspectRatio`). `aspectRatio` (width / height) lets
the gallery lay out tiles before the images load; `publish_photos.py` fills it in.
Set `RANDOMIZE_PHOTO_ORDER = true` to shuffle the gallery on each page load, or
`false` to follow the array order. There are no
capture dates in the data, so chronological display depends on keeping the array
in chronological order. Lightbox navigation follows the gallery order.

Thumbnail and lightbox sizes use Cloudinary transformations in [script.js](script.js):
`CLOUDINARY_THUMB_WIDTHS` (the browser picks the smallest that is sharp on the
visitor's screen) and `CLOUDINARY_FULL_TRANSFORMS`. The lightbox preloads only the
previous and next photo.

### Link previews

[index.html](index.html) has the description, preview image and icons used when the
site is shared in messages or on social media. To feature another photo, change the
public ID at the end of the `og:image` URL (and `og:image:alt`). If you move to a
custom domain, update `og:url` and the `canonical` link.

### Photo map

The **photo-grid / folded-map** icon switch opens the gallery or a monochrome
MapLibre map. Icons retain accessible labels and hover tooltips (`fotos` / `mapa`).
The site remains static:
no backend, build step, account, or API key is required. MapLibre GL JS 5.6.1 and
its CSS load from UNPKG only when the map is first opened.
[OpenFreeMap](https://openfreemap.org/) provides OpenStreetMap-based vector tiles,
loading finer coastlines, lakes, and rivers as you zoom. A small custom style in
[map.js](map.js) draws dark land and water with thin, muted country boundaries
(excluding maritime boundaries): no labels, roads, or colorful features.
Subtle 2D hillshading appears from zoom 4 using key-free
[Terrain Tiles on AWS](https://registry.opendata.aws/terrain-tiles/).
It adds a little mountain texture without changing the map into a 3D terrain view;
water is drawn above it so oceans and lakes remain flat.
Unlike the former simplified world outline, the map loads new detail at each
available data zoom level. Zoom is capped at 16; the source's native detail is finite.

Keep the visible OpenFreeMap/OpenStreetMap and linked terrain-source attribution.
The [terrain credits and licensing](https://github.com/tilezen/joerd/blob/master/docs/attribution.md)
identify the regional elevation-data providers.
No library logo, flag,
or zoom buttons are displayed. OpenFreeMap's public service has no guaranteed SLA.
The browser must support WebGL.

In [photos.js](photos.js), replace a photo's
`coordinates: null` with `coordinates: [latitude, longitude]` using decimal degrees
(latitude first, **not** GeoJSON order). For example, `[45.5, -73.6]` describes a
point near Montreal; use the actual shooting location for your own photo.
Latitude must be between -90 and 90; longitude between -180 and 180.

Photos with missing coordinates remain in the gallery but do not get a marker.
Invalid coordinates are reported in the map status and browser console.
Coordinates are public, so leave sensitive locations unset or use an intentionally
approximate location. Until coordinates are added, the map shows a world view
with an empty-state message, not guessed locations.

Markers at identical coordinates share a popup listing their photos. Nearby but
different locations have separate markers; zoom in to distinguish them. Select a
white-bordered preview to open the existing lightbox. Previews have no close button;
click elsewhere on the map or press Escape while focused on the preview to dismiss.
Preview images use higher-resolution Cloudinary delivery and keep their original
aspect ratio, fitting the available screen space without cropping or a single-photo
scrollbar. Shared-location lists can scroll when multiple photos exceed the height limit.
The map fills the space below a compact
header, with narrow margins; the gallery layout is unchanged. With no photo
coordinates, the opening world view fills the frame, cropping its edges as needed
rather than leaving a small world in the center.
Zoom using the mouse wheel, touch gestures, or the keyboard's `+` / `-` keys
when the map is focused. On-map zoom buttons are hidden.

Open [index.html](index.html) directly in a browser, or serve the site over HTTP(S)
(for example, `python3 -m http.server 8000`). Map data loads on demand
from OpenFreeMap and AWS, so direct `file://` previews work without a local server.
An internet connection is needed for MapLibre, map tiles, and Cloudinary photos.
Loading failures show a message and retry button.

### 4. Deploy to GitHub Pages

1. Push your code to GitHub.
2. Repository **Settings** → **Pages**.
3. Choose the `main` branch as the source.
4. The site will be available at `https://yourusername.github.io/repository-name`.

## Lightroom export settings

Export JPEG, sRGB, quality 90%, long edge 3840px with "don't enlarge" (enough for the
4K TV slideshow; Cloudinary makes the smaller website sizes). Include all metadata with
location: `publish_photos.py` reads it and strips it before upload.

## Customization

### Colors

Edit the CSS variables in `style.css`:

```css
:root {
    --background: #0a0a0a;
    --text: #f5f5f5;
    --accent: #ffffff;
    --overlay: rgba(0, 0, 0, 0.95);
}
```

### Grid layout

In `style.css`:

```css
.gallery {
    grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
    gap: 1.5rem;
}
```

### Site title

Edit `index.html` (for example the `<h1>` in the header).

## Features

- Responsive grid, lightbox, keyboard and touch navigation, lazy loading
- Works with a keyboard and screen readers; respects the "reduce motion" setting
- No runtime npm deps for the gallery: plain HTML, CSS, and JavaScript
- Thumbnails and large views generated on the fly via Cloudinary URLs
- On-demand monochrome MapLibre/OpenFreeMap map with photo previews and optional coordinates

## Project structure

```
website/
├── index.html
├── style.css
├── script.js              # Gallery, lightbox + Cloudinary URL helpers
├── map.js                 # On-demand MapLibre map + photo/lightbox integration
├── photos.js              # Cloud name + photo list, captions, coordinates, aspect ratios
├── publish_photos.py      # Lightroom exports -> Cloudinary + photos.js
├── favicon.svg
├── apple-touch-icon.png
├── slideshow/
│   ├── index.html          # Standalone TV slideshow
│   ├── slideshow.css
│   └── slideshow.js
└── README.md
```

## License

Free to use for your personal portfolio. Modify as needed.
