---
paths:
  - "webshop/webshop/utils/{renditions,test_renditions,videos,test_videos}.py"
  - "webshop/webshop/doctype/website_item_video/**"
  - "webshop/templates/generators/item/item_image.html"
  - "webshop/public/scss/webshop_product_gallery.scss"
  - "webshop/patches/make_picture_copies.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): the WebP copies, the pictures loaded first and the product videos. -->

# Pictures and videos

### The pictures' WebP copies (`utils/renditions.py`, #691 lot 5)

Every public raster picture of the catalogue has WebP copies at 400, 800, 1200 and 1600 px,
never wider than the picture, under `/files/wsr/<file name>.<width>w.webp`:

- **Written in advance** by a job when a Website Item is saved (`on_website_item_update`), and
  once for the whole catalogue by the patch `make_picture_copies`.
- **Written on first request** when nobody has written a copy yet (`RenditionRenderer`). nginx
  serves a file that exists and hands Frappe the rest, so from then on nginx serves the copy.
- **Given to an `<img>`** by `webshop_picture(url, layout)`, a Jinja method: its `srcset`, the
  `sizes` of its layout (`SIZES`) and the picture's width and height.
- **The `src` stays the original**, for crawlers, old browsers and the structured data.
- **Never copied:** SVG, GIF (it may be animated), external addresses and private files.
- **Measured on osiris:** 24.3 MB of originals against 1.71 MB of 400 px copies; a product's
  main picture weighs 49 KB instead of 647 KB.

> **A script that swaps an `<img>`'s `src` swaps its `srcset` too**: with a srcset set, the
> browser ignores a new src. The gallery's rail and `wspGallery.showImage` do; a new script must.

> **The head's preload offers the same copies at the same sizes as the first picture**
> (`imagesrcset`/`imagesizes`), and the gallery's desktop tile and the phone slide use one
> `sizes`: both are fetched at once, one of them hidden, and two sizes would mean two downloads.

> **A phone photograph is stored on its side and says so in its EXIF**: its displayed width is
> its stored height. `picture_size` reads the orientation from the header, `make_rendition`
> turns the picture before resizing it, and a JPEG is decoded at a fraction of its size when the
> copy is much smaller (`draft`): 0.23 s for osiris' heaviest picture.

- **The pictures seen first load first** (lot 5): a listing's first page loads its first row at
  once (`attach_cards(eager=FIRST_ROW)` in `api.get_product_filter_data`), its first picture with
  `fetchpriority="high"`; the product page announces its first picture in the head
  (`<link rel="preload">`). Every other picture stays lazy.
- **Frappe's icon sprites are fetched, not printed** (frappe `6196fd2c5a`, lot 5): `base.html`
  included 117 + 203 kB of SVG sprites inline at the top of every website page. It now fetches
  them as the desk already did (`www/app.html`), under the build's version (`build_version`, which
  `base_template_page.py` now gives every page, a product page included), into a hidden
  `#all-symbols`. Pages went from 452–523 kB to 133–204 kB on osiris, icons unchanged in the
  visual harness. A crawler reads the page's own content first.

### Product videos

Website Item carries a `videos` table (`Website Item Video`: YouTube, Vimeo or a
hosted file, a title, an optional poster). `utils/videos.py` turns a row into what
the page needs — the platform id read off the address as the browser shows it, an
embed URL (`youtube-nocookie.com`, Vimeo `dnt=1`) or the file's `src` and mime, a
poster (the merchant's, else YouTube's own thumbnail, else a hosted file's first frame
through `<video preload="metadata">`) — and `has_video`, a hidden Check mirrored in
`validate`, is what the listing query, the recommendations and the carousel read to
put a play mark on the tile. The gallery draws the videos after the photos, as tiles
with a play badge; the lightbox creates the player only then, and empties its host
on close so nothing keeps playing. `utils/test_videos.py` is in the CI's blocking list.

> **The lightbox lives under `<body>`, moved there on init.** A sticky box is a stacking
> context: the fixed overlay inside the sticky gallery column painted *under* the buy
> column, sticky too and later in the DOM, and the player sat behind the price. Never
> keep a full-screen layer inside the hero.

> **A third party is reached only on the click.** The poster is a static image; the
> iframe is created when the visitor presses play. A shop that would rather show no
> YouTube thumbnail at load attaches a poster.
