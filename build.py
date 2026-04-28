#!/usr/bin/env python3
"""Build del sitio estático: lee Drive + Sheets y genera dist/."""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.parse
from pathlib import Path

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
from jinja2 import Environment, FileSystemLoader, select_autoescape

import config

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
TEMPLATES = ROOT / "templates"
STATIC = ROOT / "static"

CRED_PATH = os.environ.get(
    "GOOGLE_CREDENTIALS",
    "/home/pajaro/.openclaw/workspace/google-credentials.json",
)
SCOPES = [
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/spreadsheets.readonly",
]

IMAGE_MIMES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
PDF_MIME = "application/pdf"


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text or "item"


def ascii_lower(text: str) -> str:
    return slugify(text).replace("-", " ")


def get_services():
    creds = service_account.Credentials.from_service_account_file(CRED_PATH, scopes=SCOPES)
    drive = build("drive", "v3", credentials=creds, cache_discovery=False)
    sheets = build("sheets", "v4", credentials=creds, cache_discovery=False)
    return drive, sheets


def read_products(sheets) -> list[dict]:
    res = sheets.spreadsheets().values().get(
        spreadsheetId=config.SHEET_ID,
        range=f"'{config.SHEET_TAB}'!A1:Z200",
    ).execute()
    rows = res.get("values", [])
    if not rows:
        return []

    header_row = None
    for i, row in enumerate(rows):
        cells = [c.strip().lower() for c in row]
        if "producto" in cells:
            header_row = i
            break
    if header_row is None:
        raise RuntimeError("No encontré encabezado con 'Producto' en el sheet")

    headers = [c.strip() for c in rows[header_row]]

    def col(name: str) -> int | None:
        target = ascii_lower(name)
        for idx, h in enumerate(headers):
            if ascii_lower(h) == target:
                return idx
        return None

    c_name = col("Producto")
    c_price = col("Precio de Venta")
    c_desc = col("Descripcion web")
    c_obs = col("Observaciones")

    if c_name is None or c_price is None:
        raise RuntimeError("Faltan columnas obligatorias: Producto / Precio de Venta")

    products = []
    for row in rows[header_row + 1:]:
        if len(row) <= c_name:
            continue
        name = (row[c_name] or "").strip()
        if not name:
            continue
        price = (row[c_price] or "").strip() if len(row) > c_price else ""
        # Filter out non-product rows (e.g. headers of a different section below).
        # A real product price contains at least one digit.
        if not any(ch.isdigit() for ch in price):
            continue
        desc = (row[c_desc] or "").strip() if c_desc is not None and len(row) > c_desc else ""
        obs = (row[c_obs] or "").strip() if c_obs is not None and len(row) > c_obs else ""
        products.append({
            "name": name,
            "slug": slugify(name),
            "price": price,
            "description": desc,
            "internal_obs": obs,
        })
    return products


def list_subfolders(drive, parent_id: str) -> list[dict]:
    res = drive.files().list(
        q=f"'{parent_id}' in parents and trashed=false and mimeType='application/vnd.google-apps.folder'",
        fields="files(id,name)",
        pageSize=200,
        supportsAllDrives=True,
        includeItemsFromAllDrives=True,
    ).execute()
    return res.get("files", [])


def list_folder_files(drive, folder_id: str) -> list[dict]:
    res = drive.files().list(
        q=f"'{folder_id}' in parents and trashed=false",
        fields="files(id,name,mimeType,modifiedTime)",
        pageSize=200,
        supportsAllDrives=True,
        includeItemsFromAllDrives=True,
    ).execute()
    return res.get("files", [])


def best_folder_match(product_name: str, folders: list[dict]) -> dict | None:
    """Match por palabras significativas en común (ignora acentos/case/typos cortos)."""
    p_words = set(w for w in ascii_lower(product_name).split() if len(w) > 2)
    if not p_words:
        return None
    scored = []
    for f in folders:
        f_words = set(w for w in ascii_lower(f["name"]).split() if len(w) > 2)
        common = p_words & f_words
        if not common:
            # fallback: substring match on the longest word
            longest = max(p_words, key=len)
            if longest[:5] in ascii_lower(f["name"]):
                scored.append((1, f))
            continue
        scored.append((len(common), f))
    if not scored:
        return None
    scored.sort(key=lambda x: -x[0])
    return scored[0][1]


def download_file(drive, file_id: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = drive.files().get_media(fileId=file_id, supportsAllDrives=True)
    with open(dest, "wb") as fh:
        dl = MediaIoBaseDownload(fh, req)
        done = False
        while not done:
            _, done = dl.next_chunk()


def pdf_to_jpg(pdf_path: Path, out_prefix: Path) -> list[Path]:
    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(
        ["pdftoppm", "-jpeg", "-r", "200", str(pdf_path), str(out_prefix)],
        stdout=subprocess.DEVNULL,
    )
    return sorted(out_prefix.parent.glob(f"{out_prefix.name}-*.jpg"))


def gather_product_images(drive, product: dict, folder: dict | None, images_dir: Path) -> list[str]:
    """Devuelve lista de paths relativos (desde dist/) a las imágenes del producto."""
    if folder is None:
        return []
    files = list_folder_files(drive, folder["id"])
    images = [f for f in files if f["mimeType"] in IMAGE_MIMES]
    pdfs = [f for f in files if f["mimeType"] == PDF_MIME]

    out_dir = images_dir / product["slug"]
    out_dir.mkdir(parents=True, exist_ok=True)
    rel_paths = []

    if images:
        for i, f in enumerate(images, 1):
            ext = "jpg" if "jpeg" in f["mimeType"] or f["mimeType"] == "image/jpg" else f["mimeType"].split("/")[-1]
            local = out_dir / f"{i:02d}.{ext}"
            download_file(drive, f["id"], local)
            rel_paths.append(f"images/{product['slug']}/{local.name}")
    elif pdfs:
        # fallback: convertir el primer PDF a páginas JPG
        pdf = pdfs[0]
        local_pdf = out_dir / "_source.pdf"
        download_file(drive, pdf["id"], local_pdf)
        prefix = out_dir / "page"
        pages = pdf_to_jpg(local_pdf, prefix)
        for p in pages:
            rel_paths.append(f"images/{product['slug']}/{p.name}")
        local_pdf.unlink(missing_ok=True)

    return rel_paths


def whatsapp_link(product_name: str, price: str) -> str:
    msg = f"Hola! Me interesa: {product_name}"
    if price:
        msg += f" ({price})"
    msg += ". ¿Está disponible?"
    return f"https://wa.me/{config.WHATSAPP_NUMBER}?text={urllib.parse.quote(msg)}"


def render_site(products: list[dict]) -> None:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=select_autoescape(["html", "xml"]),
    )
    tpl = env.get_template("index.html")
    html = tpl.render(
        site_title=config.SITE_TITLE,
        tagline=config.SITE_TAGLINE,
        whatsapp_number=config.WHATSAPP_NUMBER,
        products=products,
    )
    (DIST / "index.html").write_text(html, encoding="utf-8")


def copy_static() -> None:
    target = DIST / "static"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(STATIC, target)


def main() -> int:
    print("→ Conectando a Google APIs…")
    drive, sheets = get_services()

    print("→ Leyendo planilla…")
    products = read_products(sheets)
    print(f"  · {len(products)} producto(s): {[p['name'] for p in products]}")

    print("→ Listando subcarpetas en Drive…")
    folders = list_subfolders(drive, config.ROOT_FOLDER_ID)
    print(f"  · {len(folders)} carpeta(s): {[f['name'] for f in folders]}")

    print("→ Limpiando dist/…")
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True, exist_ok=True)
    images_dir = DIST / "images"

    for p in products:
        folder = best_folder_match(p["name"], folders)
        if folder:
            print(f"→ {p['name']} ↔ {folder['name']}")
        else:
            print(f"→ {p['name']} (SIN carpeta de imágenes)")
        p["images"] = gather_product_images(drive, p, folder, images_dir)
        p["whatsapp_url"] = whatsapp_link(p["name"], p["price"])
        if not p["images"]:
            print(f"   ⚠ sin imágenes/PDFs para {p['name']}")

    print("→ Copiando estáticos…")
    copy_static()

    print("→ Renderizando HTML…")
    render_site(products)

    print(f"\n✔ Listo. Output en: {DIST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
