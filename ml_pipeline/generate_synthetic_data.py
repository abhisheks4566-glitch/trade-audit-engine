import json
import random
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from faker import Faker
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

fake = Faker()
random.seed(42)

# Where the generated files will be saved automatically
BASE_DIR = Path("storage/synthetic_dataset")
DEMO_DIR = Path("storage/demo_bundles")

HS_CATALOG = [
    ("6109.10.00", "100% Cotton Knitted T-Shirts, Mens"),
    ("8471.30.01", "Portable Automatic Data Processing Machines (Laptops)"),
    ("3004.90.99", "Pharmaceutical Medicaments in Measured Doses"),
    ("8708.29.00", "Automotive Chassis and Body Stamping Parts"),
    ("0901.21.10", "Roasted Arabica Coffee Beans, Un-decaffeinated"),
    ("7308.90.90", "Prefabricated Structural Steel Bridge Sections"),
]

PORTS = [
    ("Nhava Sheva, India", "Rotterdam, Netherlands"),
    ("Shanghai, China", "Los Angeles, USA"),
    ("Mundra, India", "Hamburg, Germany"),
    ("Busan, South Korea", "Singapore"),
    ("Chennai, India", "Felixstowe, UK"),
]


def get_font(size=16):
    try:
        return ImageFont.truetype("arial.ttf", size)
    except IOError:
        return ImageFont.load_default()


def apply_scan_effects(img: Image.Image, hard_mode: bool = False) -> Image.Image:
    """Adds slight tilt, blur, and lighting changes so images look like real scanned paper."""
    angle = random.uniform(-2.6, 2.6) if hard_mode else random.uniform(-1.0, 1.0)
    img = img.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=(248, 248, 245))
    if hard_mode or random.random() < 0.45:
        img = img.filter(ImageFilter.GaussianBlur(radius=random.uniform(0.3, 0.8)))
    img = ImageEnhance.Contrast(img).enhance(random.uniform(0.84, 1.16))
    return img


def render_document_image(title: str, bundle_id: str, fields: dict, hard_mode: bool = False) -> Image.Image:
    """Draws the text fields onto a white page to create a document image."""
    width, height = 850, 1100
    bg = random.randint(246, 255)
    img = Image.new("RGB", (width, height), color=(bg, bg, bg - 2))
    draw = ImageDraw.Draw(img)

    font_title = get_font(22)
    font_sub = get_font(13)
    font_label = get_font(14)
    font_val = get_font(15)

    margin = random.randint(35, 55)
    draw.rectangle([margin, margin, width - margin, height - margin], outline=(35, 35, 35), width=2)
    header_h = 85
    draw.rectangle([margin, margin, width - margin, margin + header_h], fill=(228, 235, 245), outline=(35, 35, 35), width=2)
    draw.text((margin + 20, margin + 18), title.upper(), fill=(15, 35, 75), font=font_title)
    draw.text((margin + 20, margin + 52), f"ICC UCP 600 COMPLIANT RECORD | BUNDLE: {bundle_id}", fill=(70, 70, 70), font=font_sub)

    y = margin + header_h + 28
    row_gap = random.randint(46, 55)

    for key, val in fields.items():
        label_text = key.replace("_", " ").upper()
        if hard_mode:
            draw.rectangle([margin + 18, y - 4, width - margin - 18, y + row_gap - 10], outline=(175, 175, 175), width=1)
            draw.text((margin + 26, y + 2), f"{label_text}:", fill=(80, 80, 80), font=font_sub)
            draw.text((margin + 26, y + 20), str(val), fill=(10, 10, 10), font=font_val)
        else:
            draw.text((margin + 24, y + 6), f"{label_text}:", fill=(60, 60, 60), font=font_label)
            draw.text((margin + 275, y + 6), str(val), fill=(10, 10, 10), font=font_val)
            draw.line([margin + 20, y + row_gap - 8, width - margin - 20, y + row_gap - 8], fill=(210, 210, 210), width=1)
        y += row_gap

    draw.rectangle([width - margin - 245, height - margin - 90, width - margin - 25, height - margin - 25], outline=(25, 75, 140), width=2)
    draw.text((width - margin - 230, height - margin - 75), "AUTHORIZED ISSUER STAMP", fill=(25, 75, 140), font=font_sub)
    draw.text((width - margin - 230, height - margin - 52), "VERIFIED ORIGINAL", fill=(25, 75, 140), font=font_sub)

    return apply_scan_effects(img, hard_mode=hard_mode)


def generate_bundle(bundle_id: str, inject_rule: str = None, hard_mode: bool = False) -> dict:
    """Creates 1 bundle of 4 documents + optional planted error (Rules R1 to R8)."""
    hs_code, description = random.choice(HS_CATALOG)
    pol, pod = random.choice(PORTS)
    seller = f"{fake.company()} Exports Pvt Ltd, India"
    buyer = f"{fake.company()} Trading GmbH, Germany"

    base_date = datetime(2026, 10, 15) + timedelta(days=random.randint(0, 30))
    inv_date = base_date.strftime("%Y-%m-%d")
    ship_date = (base_date + timedelta(days=4)).strftime("%Y-%m-%d")
    lc_latest_ship = (base_date + timedelta(days=7)).strftime("%Y-%m-%d")

    qty = random.randint(100, 2000)
    unit_price = round(random.uniform(12.5, 85.0), 2)
    total_amount = round(qty * unit_price, 2)
    lc_amount = round(total_amount * 1.05, 2)

    net_weight = round(qty * random.uniform(1.2, 4.5), 2)
    gross_weight = round(net_weight + random.uniform(25.0, 120.0), 2)

    lc_terms = {
        "lc_number": f"LC{random.randint(100000, 999999)}",
        "latest_shipment_date": lc_latest_ship,
        "port_of_loading": pol,
        "country_of_origin": "India",
        "lc_amount": lc_amount,
        "currency": "USD",
        "weight_tolerance_pct": 2.0,
        "amount_tolerance_pct": 5.0,
    }

    invoice = {
        "invoice_no": f"INV-{random.randint(10000, 99999)}",
        "invoice_date": inv_date,
        "seller": seller,
        "buyer": buyer,
        "hs_code": hs_code,
        "description": description,
        "quantity": qty,
        "gross_weight": gross_weight,
        "total_amount": total_amount,
        "currency": "USD",
    }

    bill_of_lading = {
        "bl_no": f"BL-{random.randint(100000, 999999)}",
        "shipper": seller,
        "consignee": buyer,
        "port_of_loading": pol,
        "port_of_discharge": pod,
        "shipped_date": ship_date,
        "hs_code": hs_code,
        "gross_weight": gross_weight,
        "container_no": f"MSKU{random.randint(1000000, 9999999)}",
    }

    packing_list = {
        "packing_list_no": f"PL-{random.randint(10000, 99999)}",
        "packages": random.randint(10, 80),
        "net_weight": net_weight,
        "gross_weight": gross_weight,
        "hs_code": hs_code,
        "description": description,
    }

    certificate_of_origin = {
        "certificate_no": f"COO-{random.randint(10000, 99999)}",
        "exporter": seller,
        "country_of_origin": "India",
        "hs_code": hs_code,
        "issue_date": ship_date,
    }

    # Deliberately break one rule in ~50% of bundles so we can test discrepancy detection
    if inject_rule == "R1":
        bill_of_lading["hs_code"] = "9999.88.77"
    elif inject_rule == "R2":
        packing_list["gross_weight"] = round(gross_weight * 1.18, 2)
    elif inject_rule == "R3":
        packing_list["net_weight"] = round(gross_weight + 45.0, 2)
    elif inject_rule == "R4":
        bill_of_lading["shipped_date"] = (base_date + timedelta(days=14)).strftime("%Y-%m-%d")
    elif inject_rule == "R5":
        bill_of_lading["port_of_loading"] = "Colombo, Sri Lanka"
    elif inject_rule == "R6":
        certificate_of_origin["country_of_origin"] = "Vietnam"
    elif inject_rule == "R7":
        invoice["total_amount"] = round(lc_amount * 1.22, 2)
    elif inject_rule == "R8":
        bill_of_lading["shipper"] = "Apex Global Logistics & Shell Corp."

    return {
        "bundle_id": bundle_id,
        "injected_rule": inject_rule,
        "lc_terms": lc_terms,
        "documents": {
            "commercial_invoice": invoice,
            "bill_of_lading": bill_of_lading,
            "packing_list": packing_list,
            "certificate_of_origin": certificate_of_origin,
        },
    }


def save_bundle(bundle_data: dict, target_dir: Path, hard_mode: bool = False):
    b_dir = target_dir / bundle_data["bundle_id"]
    b_dir.mkdir(parents=True, exist_ok=True)
    titles = {
        "commercial_invoice": "Commercial Invoice",
        "bill_of_lading": "Bill of Lading",
        "packing_list": "Packing List",
        "certificate_of_origin": "Certificate of Origin",
    }
    for doc_type, fields in bundle_data["documents"].items():
        img = render_document_image(titles[doc_type], bundle_data["bundle_id"], fields, hard_mode=hard_mode)
        img.save(b_dir / f"{doc_type}.png")
    with open(b_dir / "ground_truth.json", "w", encoding="utf-8") as f:
        json.dump(bundle_data, f, indent=2)


def main():
    print("Generating synthetic trade bundles... Please wait ~15 seconds.")
    rules = ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8"]
    for i in range(150):
        split = "val" if i >= 135 else "train"
        rule = rules[i % len(rules)] if i % 2 == 1 else None
        save_bundle(
            generate_bundle(f"BND_{i:04d}", inject_rule=rule, hard_mode=(i % 5 == 0)),
            BASE_DIR / split,
            hard_mode=(i % 5 == 0),
        )

    # Create 3 Ready-to-Use Demo Bundles for your live college presentation
    save_bundle(generate_bundle("demo_01_clean", inject_rule=None), DEMO_DIR)
    save_bundle(generate_bundle("demo_02_discrepant_R1", inject_rule="R1"), DEMO_DIR)
    save_bundle(generate_bundle("demo_03_hard_R2", inject_rule="R2", hard_mode=True), DEMO_DIR, hard_mode=True)

    # Zip the dataset so you can easily upload it to Google Colab
    shutil.make_archive("trade_synthetic_dataset", "zip", BASE_DIR)
    print("SUCCESS! Everything has been generated and saved automatically.")


if __name__ == "__main__":
    main()