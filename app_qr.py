import io, re, zipfile
import streamlit as st
import pandas as pd
from PIL import Image, ImageDraw, ImageFont
import qrcode

st.set_page_config(page_title="Karisma CH Invoices (SPC/0200)", page_icon="💸", layout="wide")
st.title("Karisma Switzerland — Swiss QR-bill (SPC/0200) Invoice Generator")

def chf(x: float) -> str:
    return f"CHF {x:,.2f}".replace(",", "’").replace(".", ",")

def _font(size=18, bold=False):
    try:
        path = "/usr/share/fonts/truetype/dejavu/DejaVuSans" + ("-Bold.ttf" if bold else ".ttf")
        return ImageFont.truetype(path, size)
    except:
        return ImageFont.load_default()

def make_scor_reference(base: str) -> str:
    ref_raw = re.sub(r"[^A-Za-z0-9]", "", str(base)).upper()
    body = f"RF00{ref_raw}"
    def alnum_to_digits(s):
        out = ""
        for ch in s:
            out += ch if ch.isdigit() else str(ord(ch) - 55)
        return out
    num = int(alnum_to_digits(body[4:] + body[:4]))
    check = 98 - (num % 97)
    return f"RF{check:02d}{ref_raw}"

def swiss_qr_payload_spc_0200(iban, creditor, debtor, amount, currency, reference_type, reference, message=""):
    iban = re.sub(r"\s+", "", str(iban))
    def S(x): return "" if x is None else str(x)
    c = creditor; d = debtor
    fields = [
        "SPC","0200","1",
        iban,
        "S",
        S(c.get("name","")),
        S(c.get("street","")),
        S(c.get("building","")),
        S(c.get("postal","")),
        S(c.get("city","")),
        S(c.get("country","CH")),
        "", "", "", "", "", "",
        f"{float(amount):.2f}",
        S(currency),
        "S",
        S(d.get("name","")),
        S(d.get("street","")),
        S(d.get("building","")),
        S(d.get("postal","")),
        S(d.get("city","")),
        S(d.get("country","CH")),
        S(reference_type),
        S(reference),
        S(message or ""),
        "EPD",
        "",
        "",
    ]
    return "\n".join(fields)

def generate_qr_image(payload: str):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=4)
    qr.add_data(payload)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")

def render_invoice_pdf(inv: dict, items: list, settings: dict) -> bytes:
    company = {
        "name": settings["company_name"],
        "street": settings["company_street"],
        "building": settings["company_building"],
        "postal": settings["company_postal"],
        "city": settings["company_city"],
        "country": "CH",
    }
    debtor = {
        "name": inv["Cliente"],
        "street": inv.get("Street",""),
        "building": inv.get("Building",""),
        "postal": str(inv.get("Postal","")),
        "city": inv.get("City",""),
        "country": "CH",
    }

    imponibile = 0.0
    for it in items:
        qty = float(it["Qty"]); unit = float(it["UnitPrice"]); disc = float(it["DiscountPct"])/100.0
        imponibile += qty * unit * (1.0 - disc)
    vat_rate = float(inv.get("AliquotaIVA", 0.0))
    iva = round(imponibile * vat_rate/100.0, 2)
    totale = round(imponibile + iva, 2)

    if settings["reference_type"] == "SCOR":
        reference = make_scor_reference(inv["Numero"])
    else:
        reference = re.sub(r"\\D", "", inv["Numero"]).zfill(27)[:27] or "000000000000000000000000000"
    payload = swiss_qr_payload_spc_0200(
        settings["iban"], company, debtor, totale, "CHF",
        settings["reference_type"], reference, f"Fattura {inv['Numero']}"
    )
    qr_img = generate_qr_image(payload)

    W, H = 1240, 1754; M = 60
    img = Image.new("RGB", (W, H), "white"); d = ImageDraw.Draw(img)

    d.text((M, M), company["name"], font=_font(34, True), fill="black")
    d.text((M, M+40), f"{company['street']} {company['building']}, {company['postal']} {company['city']}", font=_font(18), fill="black")
    title = settings.get("logo_word","karisma")
    tw = d.textlength(title, font=_font(48, True))
    d.text((W-M-tw, M), title, font=_font(48, True), fill="black")

    y = M + 100
    d.text((M, y), f"INVOICE  N. {inv['Numero']}", font=_font(26, True), fill="black"); y += 28
    d.text((M, y), f"Date: {inv['Data']}", font=_font(20), fill="black"); y += 22
    d.text((M, y), f"Customer: {debtor['name']}", font=_font(20), fill="black"); y += 22

    y = y + 40
    d.line((M, y, W-M, y), fill="black", width=2); y += 8
    cols = {"ItemCode": M, "Desc": M+160, "Colour": M+520, "Qty": W-M-420, "Unit": W-M-340, "Disc": W-M-260, "Code": W-M-180, "Final": W-M-80}
    for text, x in [("Item code","ItemCode"),("Description","Desc"),("Colour","Colour"),("Qty","Qty"),("Unit","Unit"),("Disc%","Disc"),("Code","Code"),("Final CHF","Final")]:
        d.text((cols[x], y), text, font=_font(20, True), fill="black")
    y += 26
    d.line((M, y, W-M, y), fill="black", width=1); y += 12

    for it in items:
        qty = float(it["Qty"]); unit = float(it["UnitPrice"]); disc = float(it["DiscountPct"])/100.0
        final = qty * unit * (1.0 - disc)
        d.text((cols["ItemCode"], y), str(it["ItemCode"]), font=_font(18), fill="black")
        d.text((cols["Desc"], y), str(it["ItemDescription"]), font=_font(18), fill="black")
        d.text((cols["Colour"], y), str(it["Colour"]), font=_font(18), fill="black")
        d.text((cols["Qty"], y), str(int(qty)), font=_font(18), fill="black")
        d.text((cols["Unit"], y), chf(unit), font=_font(18), fill="black")
        d.text((cols["Disc"], y), f"{int(it['DiscountPct'])}", font=_font(18), fill="black")
        d.text((cols["Code"], y), str(it["DiscountCode"] or "-"), font=_font(18), fill="black")
        d.text((cols["Final"], y), chf(final), font=_font(18), fill="black")
        y += 24

    y += 16
    d.line((W-500, y, W-M, y), fill="black", width=2); y += 8
    d.text((W-480, y), "Subtotal:", font=_font(20), fill="black"); d.text((W-180, y), chf(imponibile), font=_font(20), fill="black"); y += 26
    d.text((W-480, y), f"VAT ({vat_rate:.1f}%):", font=_font(20), fill="black"); d.text((W-180, y), chf(iva), font=_font(20), fill="black"); y += 26
    d.line((W-500, y, W-M, y), fill="black", width=1); y += 10
    d.text((W-480, y), "TOTAL:", font=_font(26, True), fill="black"); d.text((W-180, y), chf(totale), font=_font(26, True), fill="black")

    part_y = H - 500
    d.line((M, part_y, W-M, part_y), fill="black", width=2)
    d.text((M, part_y+10), "Payment section — Swiss QR-bill (SPC/0200)", font=_font(22, True), fill="black")
    qr_resized = qr_img.resize((460, 460))
    img.paste(qr_resized, (M, part_y + 40))
    info_x = M + 480; y2 = part_y + 40
    d.text((info_x, y2), "Creditor IBAN:", font=_font(20, True), fill="black"); y2 += 22
    d.text((info_x, y2), settings["iban"] or "— (insert your IBAN)", font=_font(20), fill="black"); y2 += 28
    d.text((info_x, y2), "Amount:", font=_font(20, True), fill="black"); y2 += 22
    d.text((info_x, y2), chf(totale), font=_font(20), fill="black"); y2 += 24
    d.text((info_x, y2), "Reference:", font=_font(20, True), fill="black"); y2 += 22
    d.text((info_x, y2), reference, font=_font(20), fill="black")

    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=150.0)
    return buf.getvalue()

with st.sidebar:
    st.header("Company / Payment")
    company_name = st.text_input("Company name", "Karisma Switzerland")
    company_street = st.text_input("Street", "Seestrasse")
    company_building = st.text_input("Building", "89")
    company_postal = st.text_input("Postal code", "8700")
    company_city = st.text_input("City", "Küsnacht (ZH)")
    iban = st.text_input("IBAN (or QR-IBAN)", "")
    reference_type = st.selectbox("Reference type", ["SCOR","QRR"], index=0)
    logo_word = st.text_input("Header word", "karisma")
    uploaded = st.file_uploader("Upload Excel (invoices + items)", type=["xlsx"])
    if st.button("Download template (Excel)"):
        inv = pd.DataFrame([{"Numero":"KS-001","Data":"2025-10-15","Cliente":"Demo SA","Street":"Via Centrale","Building":"5","Postal":"6900","City":"Lugano","AliquotaIVA":8.1}])
        items = pd.DataFrame([{"Numero":"KS-001","ItemCode":"KRS-100","ItemDescription":"T-shirt cotton","Colour":"White","Qty":2,"UnitPrice":25.0,"DiscountPct":10,"DiscountCode":"WELCOME10"}])
        bio = io.BytesIO()
        with pd.ExcelWriter(bio, engine="openpyxl") as w:
            inv.to_excel(w, "invoices", index=False); items.to_excel(w, "items", index=False)
        st.download_button("Save template", bio.getvalue(), "orders_template.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

if uploaded:
    try:
        xls = pd.ExcelFile(uploaded)
        df_inv = pd.read_excel(xls, "invoices")
        df_items = pd.read_excel(xls, "items")
        st.success(f"Loaded {len(df_inv)} invoices, {len(df_items)} items.")
        settings = {
            "company_name": company_name,
            "company_street": company_street,
            "company_building": company_building,
            "company_postal": company_postal,
            "company_city": company_city,
            "iban": iban,
            "reference_type": reference_type,
            "logo_word": logo_word,
        }
        if st.button("Generate PDFs + ZIP"):
            memzip = io.BytesIO()
            with zipfile.ZipFile(memzip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for inv in df_inv.to_dict(orient="records"):
                    its = df_items[df_items["Numero"] == inv["Numero"]].to_dict(orient="records")
                    pdf = render_invoice_pdf(inv, its, settings)
                    zf.writestr(f"karisma_ch_{inv['Numero']}.pdf", pdf)
            memzip.seek(0)
            st.download_button("Download ZIP", memzip, file_name="fatture_karisma_ch.zip", mime="application/zip")
    except Exception as e:
        st.error(f"Error: {e}")
else:
    st.info("Upload an Excel with 'invoices' and 'items' sheets (or click 'Download template').")
