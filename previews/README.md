# Store Preview Assets

All thumbnails in `previews/` are lightweight static assets displayed inside the ZMRIX Store client and on `index.html`.

## Recommended Specifications
- **Aspect ratio:** `16:10` (preferred `640×400` px)
- **Format:** `SVG` (preferred for themes/wireframes) or compressed `WebP` / `PNG`
- **File size limit:** strictly enforced by `scripts/build_catalog.py` at **≤ 512 KB** per file
- **Filename rule:** lowercase kebab-case matching the plugin ID (`previews/<id>.svg`, `.webp`, or `.png`)
- **Security:** No embedded JavaScript, external image URLs, or `<foreignObject>` inside SVGs.

## Placeholder Generation Note
For new themes, cards, or panels, start with a clean `640×400` SVG matching the palette tokens (as in `midnight-slate.svg`, `warm-sand-paper.svg`, etc.). Optionally replace SVGs with real device screenshots exported as `640×400` WebP (quality ~82, typically 15–40 KB).
