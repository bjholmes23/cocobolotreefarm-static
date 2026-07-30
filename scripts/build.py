#!/usr/bin/env python3
"""Build the Cocobolo Tree Farm static site from the Rails SQL dump + uploads."""

from __future__ import annotations

import html
import re
import shutil
import unicodedata
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
RAILS = Path("/Users/bjholmes/dev/cocobolotreefarm")
SQL = RAILS / "cocobolo_backup.sql"
UPLOADS = RAILS / "app" / "public" / "uploads"
LAYOUT_SRC = RAILS / "app" / "public" / "images" / "layout"
SITE = ROOT / "site"
TEMPLATES = ROOT / "templates"
ASSETS = SITE / "assets"
IMG_OUT = ASSETS / "images"

MAX_EDGE = 1200
JPEG_QUALITY = 80


def cols_ordered(schema_sql: str, table: str) -> list[str]:
    m = re.search(rf"CREATE TABLE `{table}` \((.*?)\) ENGINE", schema_sql, re.S)
    if not m:
        raise SystemExit(f"Missing table {table}")
    out: list[str] = []
    for line in m.group(1).split("\n"):
        line = line.strip().rstrip(",")
        if line.startswith("`"):
            out.append(line.split("`")[1])
        elif line.upper().startswith(("PRIMARY", "KEY", "UNIQUE", "CONSTRAINT")):
            break
    return out


def parse_insert(schema_sql: str, table: str) -> list[dict]:
    cols = cols_ordered(schema_sql, table)
    m = re.search(rf"INSERT INTO `{table}` VALUES (.*?);\n", schema_sql, re.S)
    if not m:
        return []
    raw = m.group(1)
    rows: list[list[str]] = []
    i, n = 0, len(raw)
    while i < n:
        while i < n and raw[i] in " \n\r\t,":
            i += 1
        if i >= n:
            break
        if raw[i] != "(":
            raise SystemExit(f"Parse error in {table} at {i}")
        i += 1
        fields: list[str] = []
        field: list[str] = []
        in_str = False
        while i < n:
            c = raw[i]
            if in_str:
                if c == "\\" and i + 1 < n:
                    field.append(raw[i : i + 2])
                    i += 2
                    continue
                if c == "'":
                    if i + 1 < n and raw[i + 1] == "'":
                        field.append("''")
                        i += 2
                        continue
                    in_str = False
                    i += 1
                    continue
                field.append(c)
                i += 1
            else:
                if c == "'":
                    in_str = True
                    i += 1
                elif c == ",":
                    fields.append("".join(field))
                    field = []
                    i += 1
                elif c == ")":
                    fields.append("".join(field))
                    i += 1
                    break
                else:
                    field.append(c)
                    i += 1
        rows.append(fields)

    def unescape(s: str):
        if s == "NULL":
            return None
        s = s.replace("\\'", "'").replace('\\"', '"').replace("\\n", "\n")
        s = s.replace("\\r", "\r").replace("\\t", "\t").replace("\\\\", "\\")
        s = s.replace("''", "'")
        return s

    out = []
    for fields in rows:
        if len(fields) != len(cols):
            # tolerate trailing extras
            fields = fields[: len(cols)]
            if len(fields) < len(cols):
                fields += [None] * (len(cols) - len(fields))
        d = {c: unescape(f) if isinstance(f, str) else f for c, f in zip(cols, fields)}
        out.append(d)
    return out


def truthy(v) -> bool:
    if v is None:
        return False
    return str(v).lower() in ("1", "true", "t", "yes")


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = text.encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^\w\s-]", "", text.lower())
    return re.sub(r"[-\s]+", "-", text).strip("-") or "item"


def strip_tags(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def excerpt(text: str | None, length: int = 280) -> str:
    s = strip_tags(text)
    if len(s) <= length:
        return s
    cut = s[: length].rsplit(" ", 1)[0]
    return cut + "…"


def rewrite_emails(text: str, replacement: str = "b.holmes@cocobolotreefarm.com") -> str:
    """Normalize @cocobolotreefarm.com addresses. Always keep info@ unless replacement is info@."""
    if not text:
        return text

    def sub(match: re.Match) -> str:
        addr = match.group(0)
        if replacement.lower() == "info@cocobolotreefarm.com":
            return "info@cocobolotreefarm.com"
        if addr.lower() == "info@cocobolotreefarm.com":
            return "info@cocobolotreefarm.com"
        return replacement

    return re.sub(
        r"[A-Za-z0-9._%+\-]+@cocobolotreefarm\.com",
        sub,
        text,
        flags=re.I,
    )


def rewrite_cms_html(
    body: str | None,
    root: str,
    email: str = "b.holmes@cocobolotreefarm.com",
) -> str:
    if not body:
        return ""
    # Fix escaped quotes from SQL / CKEditor
    body = body.replace('\\"', '"')
    body = rewrite_emails(body, email)
    # Common Rails upload / image paths inside CMS HTML
    body = re.sub(
        r'(src|href)=(["\'])/uploads/',
        rf'\1=\2{root}/assets/images/uploads/',
        body,
    )
    body = re.sub(
        r'(src|href)=(["\'])/images/',
        rf'\1=\2{root}/assets/images/layout/',
        body,
    )
    body = re.sub(
        r'(src|href)=(["\'])https?://(?:www\.)?cocobolotreefarm\.com/',
        rf'\1=\2{root}/',
        body,
    )
    return body


def find_variant(dir_path: Path, filename: str, prefixes: list[str]) -> Path | None:
    if not dir_path.exists() or not filename:
        return None
    for prefix in prefixes:
        candidate = dir_path / f"{prefix}{filename}"
        if candidate.exists():
            return candidate
    # fallback: exact or any file containing name
    exact = dir_path / filename
    if exact.exists():
        return exact
    stem = Path(filename).stem
    for p in dir_path.iterdir():
        if p.is_file() and stem in p.name and not p.name.startswith("."):
            return p
    return None


def optimize_copy(src: Path, dest: Path, max_edge: int = MAX_EDGE) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not src or not src.exists():
        return False
    suffix = src.suffix.lower()
    try:
        if suffix in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
            with Image.open(src) as im:
                im = im.convert("RGB") if im.mode in ("RGBA", "P", "LA") and suffix != ".png" else im
                if max(im.size) > max_edge:
                    im.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
                if suffix == ".png" and im.mode in ("RGBA", "P"):
                    dest = dest.with_suffix(".png")
                    im.save(dest, optimize=True)
                else:
                    dest = dest.with_suffix(".jpg")
                    if im.mode != "RGB":
                        im = im.convert("RGB")
                    im.save(dest, "JPEG", quality=JPEG_QUALITY, optimize=True)
            return True
        shutil.copy2(src, dest)
        return True
    except Exception as e:
        print(f"  warn: could not process {src}: {e}")
        try:
            shutil.copy2(src, dest)
            return True
        except Exception:
            return False


def is_faker_plant(tree: dict) -> bool:
    name = (tree.get("name") or "").strip()
    if not name:
        return True
    # Real inventory mostly starts around id 31; also filter latin-person faker names
    try:
        tid = int(tree.get("id") or 0)
    except ValueError:
        tid = 0
    if tid and tid < 31:
        return True
    if re.match(
        r"^(Mr\.|Mrs\.|Ms\.|Miss |Dr\. )?[A-Z][a-z]+ [A-Z][a-z]+( (I|II|III|IV|PhD|Jr\.?))?$",
        name,
    ) and "," not in name and "Fruit" not in name and "Tree" not in name:
        return True
    # seed/lorem descriptions
    desc = tree.get("descriptionEN") or ""
    if "Voluptatem" in desc or "Lorem" in desc:
        return True
    if truthy(tree.get("delFlag")):
        return True
    return False


def dim_display(vmin, vmax, unit) -> str | None:
    parts = []
    if vmin not in (None, "", "NULL"):
        parts.append(str(vmin))
    if vmax not in (None, "", "NULL") and str(vmax) != str(vmin):
        if parts:
            parts.append("–")
        parts.append(str(vmax))
    if not parts:
        return None
    u = (unit or "").strip()
    return " ".join(parts) + (f" {u}" if u else "")


def copy_layout_assets():
    dest = IMG_OUT / "layout"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(LAYOUT_SRC, dest)
    # also copy Reference if needed — skip
    print(f"Copied layout assets → {dest}")


def content_map(rows: list[dict]) -> dict[str, dict]:
    return {r["title"]: r for r in rows if r.get("title")}


def main():
    print("Loading SQL dump…")
    sql = SQL.read_text(errors="ignore")
    trees_raw = parse_insert(sql, "trees")
    categories_raw = parse_insert(sql, "tree_categories")
    contents = content_map(parse_insert(sql, "contents"))
    deanposts = parse_insert(sql, "deanposts")
    sliders = parse_insert(sql, "home_sliders")
    pictures = parse_insert(sql, "pictures")

    cats = []
    for c in categories_raw:
        if truthy(c.get("delFlag")):
            continue
        cats.append(
            {
                "id": str(c["id"]),
                "name": (c.get("name") or "").strip(),
                "slug": c.get("slug") or slugify(c.get("name") or "category"),
                "description": c.get("descriptionEN") or "",
            }
        )
    cat_by_id = {c["id"]: c for c in cats}

    # Index pictures by tree id
    pics_by_tree: dict[str, list[dict]] = {}
    for p in pictures:
        if p.get("attachable_type") != "Tree":
            continue
        if truthy(p.get("delFlag")):
            continue
        if p.get("isVisible") is not None and not truthy(p.get("isVisible")):
            continue
        tid = str(p.get("attachable_id"))
        pics_by_tree.setdefault(tid, []).append(p)

    for lst in pics_by_tree.values():
        lst.sort(key=lambda x: int(x.get("position") or 0))

    print("Preparing site directories…")
    # keep css; wipe generated html/images except css
    for sub in ["plants", "about", "contact", "deanscorner", "portfolio", "promotions", "archive"]:
        d = SITE / sub
        if d.exists():
            shutil.rmtree(d)
    for f in SITE.glob("*.html"):
        f.unlink()

    copy_layout_assets()
    uploads_out = IMG_OUT / "uploads"
    if uploads_out.exists():
        shutil.rmtree(uploads_out)
    uploads_out.mkdir(parents=True)

    plants = []
    for t in trees_raw:
        if is_faker_plant(t):
            continue
        if t.get("isActive") is not None and not truthy(t.get("isActive")):
            # keep featured-looking inactive? Prefer active only for public site
            # Many real plants may have isActive=1; include if active OR has real desc
            if not truthy(t.get("isActive")):
                continue
        slug = t.get("slug") or slugify(t.get("name") or "")
        cat = cat_by_id.get(str(t.get("tree_category_id") or ""))
        plant = {
            "id": str(t["id"]),
            "name": (t.get("name") or "").strip(),
            "slug": slug,
            "speciesES": t.get("speciesES") or "",
            "botanical": t.get("botanical") or "",
            "description": rewrite_cms_html(t.get("descriptionEN"), ""),
            "excerpt": excerpt(t.get("descriptionEN")),
            "familyEN": t.get("familyEN") or "",
            "familyLN": t.get("familyLN") or "",
            "genusEN": t.get("genusEN") or "",
            "bloomColor": t.get("bloomColor") or "",
            "shape": t.get("shape") or "",
            "foliage": t.get("foliage") or "",
            "care": rewrite_cms_html(t.get("careInstructionsEN"), ""),
            "leaf_desc": rewrite_cms_html(t.get("leafDescriptionEN"), ""),
            "flower_desc": rewrite_cms_html(t.get("flowerDescriptionEN"), ""),
            "fruit_desc": rewrite_cms_html(t.get("fruitDescriptionEN"), ""),
            "precautions": rewrite_cms_html(t.get("precautionsEN"), ""),
            "height_display": dim_display(t.get("matHeightMin"), t.get("matHeightMax"), t.get("matHeightDisplayUnit")),
            "spread_display": dim_display(t.get("matSpreadMin"), t.get("matSpreadMax"), t.get("matSpreadDisplayUnit")),
            "category": cat,
            "images": [],
            "thumb": None,
        }

        # Process images for this plant
        for p in pics_by_tree.get(plant["id"], []):
            filename = p.get("picture")
            if not filename:
                continue
            src_dir = UPLOADS / "picture" / "picture" / str(p["id"])
            thumb_src = find_variant(src_dir, filename, ["thumb_", "mini_", "medium_", ""])
            med_src = find_variant(src_dir, filename, ["medium_", "slider_", "homeslider_", ""])
            if not med_src and not thumb_src:
                continue
            rel_dir = Path("assets/images/uploads/picture") / str(p["id"])
            thumb_rel = None
            med_rel = None
            if thumb_src:
                out = IMG_OUT / "uploads" / "picture" / str(p["id"]) / f"thumb_{Path(filename).stem}.jpg"
                if optimize_copy(thumb_src, out, max_edge=400):
                    thumb_rel = str(rel_dir / out.name).replace("\\", "/")
            if med_src:
                out = IMG_OUT / "uploads" / "picture" / str(p["id"]) / f"medium_{Path(filename).stem}.jpg"
                if optimize_copy(med_src, out, max_edge=MAX_EDGE):
                    med_rel = str(rel_dir / out.name).replace("\\", "/")
            if not med_rel and thumb_rel:
                med_rel = thumb_rel
            if not thumb_rel and med_rel:
                thumb_rel = med_rel
            if med_rel:
                plant["images"].append(
                    {
                        "title": p.get("title") or "",
                        "thumb": thumb_rel,
                        "medium": med_rel,
                        "subtype": p.get("subtype"),
                    }
                )

        # Prefer thumbnail subtype for list thumb
        thumbs = [i for i in plant["images"] if i.get("subtype") == "thumbnail"]
        if thumbs:
            plant["thumb"] = thumbs[-1]["thumb"]
        elif plant["images"]:
            plant["thumb"] = plant["images"][0]["thumb"]

        plants.append(plant)

    plants.sort(key=lambda p: (p["name"] or "").lower())
    print(f"Plants included: {len(plants)}")

    # Home sliders
    deanpost_by_id = {str(d["id"]): d for d in deanposts}
    slider_items = []
    for s in sorted(sliders, key=lambda x: int(x.get("position") or 0)):
        sid = str(s["id"])
        filename = s.get("picture")
        src_dir = UPLOADS / "home_slider" / "picture" / sid
        src = find_variant(src_dir, filename or "", ["homeslider_", "medium_", "slider_", ""])
        # Fall back to linked Dean's Corner / promotion post image when slider has none
        if not src and s.get("deanpost_id"):
            dp = deanpost_by_id.get(str(s["deanpost_id"]))
            if dp and dp.get("picture"):
                src_dir = UPLOADS / "deanpost" / "picture" / str(dp["id"])
                src = find_variant(
                    src_dir,
                    dp["picture"],
                    ["homeslider_", "medium_", "slider_", ""],
                )
        image_rel = None
        if src:
            out = IMG_OUT / "uploads" / "home_slider" / sid / f"slide_{sid}.jpg"
            if optimize_copy(src, out, max_edge=1400):
                image_rel = f"assets/images/uploads/home_slider/{sid}/{out.name}"
        link = s.get("link") or "/plants/index.html"
        # map old rails paths
        href = link
        if href.startswith("/plants/categories/"):
            slug = href.rstrip("/").split("/")[-1]
            href = f"/plants/categories/{slug}/index.html"
        elif href.startswith("/deanposts/"):
            dp = deanpost_by_id.get(href.rstrip("/").split("/")[-1])
            if dp and dp.get("heading"):
                href = f"/deanscorner/{slugify(dp['heading'])}/index.html"
            else:
                href = "/deanscorner/index.html"
        elif href.startswith("/deanscorner"):
            href = "/deanscorner/index.html"
        elif href.startswith("/plants/") and href.count("/") >= 2:
            slug = href.rstrip("/").split("/")[-1]
            href = f"/plants/{slug}/index.html"
        elif href == "/" or href.startswith("/home"):
            href = "/index.html"
        slider_items.append(
            {
                "title": s.get("title") or s.get("minititle") or "",
                "body": excerpt(s.get("body"), 160),
                "href": href if href.startswith("http") else href,
                "image": image_rel,
            }
        )

    # Dean posts by category
    def process_posts(category: str):
        items = []
        for d in deanposts:
            if (d.get("category") or "") != category:
                continue
            # isVisible can be 0/1/NULL — include unless explicitly false and empty body
            heading = (d.get("heading") or "").strip()
            if not heading:
                continue
            slug = slugify(heading)
            filename = d.get("picture")
            src_dir = UPLOADS / "deanpost" / "picture" / str(d["id"])
            src = find_variant(src_dir, filename or "", ["medium_", "homeslider_", "thumb_", ""])
            image_rel = None
            if src:
                out = IMG_OUT / "uploads" / "deanpost" / str(d["id"]) / f"post_{d['id']}.jpg"
                if optimize_copy(src, out, max_edge=1000):
                    image_rel = f"assets/images/uploads/deanpost/{d['id']}/{out.name}"
            items.append(
                {
                    "id": str(d["id"]),
                    "heading": heading,
                    "slug": slug,
                    "body": rewrite_cms_html(d.get("body"), ""),
                    "excerpt": excerpt(d.get("body"), 220),
                    "image": image_rel,
                }
            )
        return items

    deans = process_posts("deanscorner") + process_posts("portfolio")
    promotions = process_posts("promotion")

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        autoescape=select_autoescape(["html", "xml"]),
    )

    def depth_root(rel_path: Path) -> str:
        # rel_path relative to SITE, e.g. plants/foo/index.html
        parts = rel_path.parts
        # number of directories deep
        depth = len(parts) - 1
        if depth <= 0:
            return "."
        return "/".join([".."] * depth)

    def render(template: str, rel: str, **ctx):
        path = SITE / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        root = depth_root(Path(rel))
        email = ctx.pop("contact_email", "b.holmes@cocobolotreefarm.com")
        # rewrite CMS bodies with correct relative root
        for key in ("page_header", "side", "main", "intro", "home_sidebar"):
            if key in ctx and isinstance(ctx[key], str):
                ctx[key] = rewrite_cms_html(ctx[key], root, email=email)
        # plant description already stored — re-root on plant pages
        if "tree" in ctx and ctx["tree"]:
            tree = dict(ctx["tree"])
            for k in ("description", "care", "leaf_desc", "flower_desc", "fruit_desc", "precautions"):
                if tree.get(k):
                    tree[k] = rewrite_cms_html(tree[k], root, email=email)
            ctx["tree"] = tree
        if "post" in ctx and ctx["post"]:
            post = dict(ctx["post"])
            post["body"] = rewrite_cms_html(post.get("body"), root, email=email)
            ctx["post"] = post
        if "posts" in ctx:
            fixed = []
            for p in ctx["posts"]:
                q = dict(p)
                q["body"] = rewrite_cms_html(q.get("body"), root, email=email)
                fixed.append(q)
            ctx["posts"] = fixed
        # fix slider hrefs to be relative
        if "sliders" in ctx:
            fixed = []
            for s in ctx["sliders"]:
                q = dict(s)
                href = q.get("href") or "/index.html"
                if href.startswith("/") and not href.startswith("//"):
                    q["href"] = root + href
                fixed.append(q)
            ctx["sliders"] = fixed

        html_out = env.get_template(template).render(root=root, **ctx)
        path.write_text(html_out, encoding="utf-8")
        print(f"  wrote {rel}")

    def body_of(title: str) -> str:
        row = contents.get(title) or {}
        return row.get("body") or ""

    print("Rendering pages…")
    render(
        "home.html",
        "index.html",
        title="Home",
        page_header=body_of("home_header"),
        home_sidebar=body_of("home_sidebar"),
        sliders=slider_items,
    )
    # Force About sidebar portraits to stack name under photo (CKEditor put them inline)
    about_side = body_of("about_side")
    about_side = re.sub(
        r'(<img[^>]+content__DSC2687\.jpg[^>]*/>)\s*(<span)',
        r'\1<br/>\2',
        about_side,
        count=1,
        flags=re.I,
    )
    about_side = about_side.replace(
        "<strong>Dean </strong></span><span style=\"font-size:14px\"><strong>Holmes-</strong></span>ASLA President&nbsp;</span>",
        "<strong>Dean Holmes</strong> — ASLA President</span></span>",
    )
    render(
        "about.html",
        "about/index.html",
        title="About Us",
        page_header=body_of("about_opening"),
        side=about_side,
        main=body_of("about_second"),
        contact_email="info@cocobolotreefarm.com",
    )
    render(
        "contact.html",
        "contact/index.html",
        title="Contact Us",
        page_header=body_of("contact_header"),
        side=body_of("contact_sidebar"),
        main=body_of("contact_main") or body_of("contact_second") or "",
    )
    render(
        "plants.html",
        "plants/index.html",
        title="Plant Inventory",
        page_header=body_of("tree_header"),
        side=body_of("tree_leftside"),
        plants=plants,
        categories=cats,
        current_category=None,
    )
    for cat in cats:
        cat_plants = [p for p in plants if p["category"] and p["category"]["id"] == cat["id"]]
        render(
            "plants.html",
            f"plants/categories/{cat['slug']}/index.html",
            title=cat["name"],
            page_header=body_of("tree_header"),
            side=body_of("tree_leftside"),
            plants=cat_plants,
            categories=cats,
            current_category=cat,
        )
    for plant in plants:
        render(
            "plant.html",
            f"plants/{plant['slug']}/index.html",
            title=plant["name"],
            page_header=body_of("tree_header"),
            tree=plant,
        )

    section_meta = [
        ("deanscorner", "Dean's Corner", "deanpost_deanscorner", deans),
        # Old sales / holiday posts kept for history but not linked in main nav
        ("archive", "Archive", "deanpost_promotion", promotions),
    ]
    for dirname, title, intro_key, posts in section_meta:
        render(
            "posts.html",
            f"{dirname}/index.html",
            title=title,
            section_title=title,
            page_header=body_of("deanpost_header"),
            posts=posts,
            post_dir=dirname,
        )
        for post in posts:
            render(
                "post.html",
                f"{dirname}/{post['slug']}/index.html",
                title=post["heading"],
                section_title=title,
                page_header=body_of("deanpost_header"),
                post=post,
                post_dir=dirname,
            )

    # GitHub Pages custom domain
    (SITE / "CNAME").write_text("cocobolotreefarm.com\n", encoding="utf-8")
    (SITE / ".nojekyll").write_text("", encoding="utf-8")

    # Copy any CMS-referenced uploads (e.g. About sidebar portraits) still missing
    copied = 0
    for html_path in SITE.rglob("*.html"):
        text = html_path.read_text(encoding="utf-8", errors="ignore")
        for rel in re.findall(r'(?:src|href)=["\'](?:\./|\.\./)*(assets/images/uploads/[^"\']+)', text):
            dest = SITE / rel
            if dest.exists():
                continue
            # Map assets/images/uploads/X -> Rails public/uploads/X
            src = UPLOADS / rel.split("assets/images/uploads/", 1)[1]
            if src.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                optimize_copy(src, dest, max_edge=900)
                copied += 1
            else:
                print(f"  missing upload: {src}")
    if copied:
        print(f"Copied {copied} CMS upload assets")

    # size report
    total = sum(f.stat().st_size for f in SITE.rglob("*") if f.is_file())
    print(f"\nDone. Site size: {total / (1024 * 1024):.1f} MB → {SITE}")


if __name__ == "__main__":
    main()
