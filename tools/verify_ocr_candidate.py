# Dosya Yolu: REPO_ROOT/tools/verify_ocr_candidate.py
# Amac: Yalnız sentetik TR/EN OCR fizibilitesi; urun veya portable kabul degil.
# Modul - Python QA | BURAK DEV STANDARD
# Version: 0.1.0
# Aciklama: Sabit yapay test, yerel motor kaniti.
# Bagimli Oldugu Katman: QA Tool
"""Local Linux developer proof only. No network, real documents, installation,
product routes, model use, or persistence. Requires externally provisioned
Tesseract, Poppler and Pillow; the product runtime remains unchanged."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

MODELS = {
    "eng.traineddata": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "tur.traineddata": "7393381111e1152420fc4092cb44eef4237580d21b92bf30d7d221aad192c6b7",
}
REQUIRED_TEXT = ("OEM 9807289880", "Türkçe: Ön kapı sağ çıtası", "İngilizce: FRONT RIGHT DOOR TRIM")
FIXTURE_FONT_SHA = "57f73e11f51999432bf7ab22ce55b6f945d5eca1bf824404cfa9ec2e3718c84e"


def need(condition, code):
    if not condition:
        raise RuntimeError(code)


def run(tessdata, font_path):
    from PIL import Image, ImageDraw, ImageFont
    for name, expected in MODELS.items():
        need(hashlib.sha256((tessdata / name).read_bytes()).hexdigest()==expected,
             "QA_OCR_LANGUAGE_HASH")
    need(hashlib.sha256(font_path.read_bytes()).hexdigest()==FIXTURE_FONT_SHA, "QA_OCR_FIXTURE_FONT_HASH")
    version=subprocess.check_output(["tesseract","--version"],timeout=10,text=True).splitlines()[0]
    with tempfile.TemporaryDirectory(prefix="nova10-ocr-fixture-") as temp:
        root=Path(temp)
        image=Image.new("RGB",(2000,850),"white")
        draw=ImageDraw.Draw(image)
        font=ImageFont.truetype(str(font_path),65)
        for i, text in enumerate(REQUIRED_TEXT):
            draw.text((65,65+i*140),text,fill="black",font=font)
        image.save(root/"fixture.png")
        image.save(root/"fixture.pdf",resolution=200)
        original=subprocess.check_output(["pdftotext",str(root/"fixture.pdf"),"-"],timeout=10)
        need(not original.strip(),"QA_OCR_FIXTURE_NOT_RASTER_ONLY")
        subprocess.run(["pdftoppm","-f","1","-l","1","-r","200","-png","-singlefile",
                        str(root/"fixture.pdf"),str(root/"render")],
                       check=True,timeout=20,capture_output=True)
        for name in ("fixture.png","render.png"):
            result=subprocess.check_output(["tesseract",str(root/name),"stdout","--tessdata-dir",
                str(tessdata),"-l","tur+eng","--psm","6"],stderr=subprocess.DEVNULL,timeout=30,text=True)
            need(all(line in result for line in REQUIRED_TEXT),"QA_OCR_SYNTHETIC_MISMATCH")
    print(version)
    print("QA_OCR_LOCAL_SYNTHETIC_IMAGE_AND_SCAN_PASS; WINDOWS_NATIVE=NOT_RUN; PRODUCT=NOT_RUN")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tessdata",type=Path,required=True)
    parser.add_argument("--font",type=Path,required=True)
    args=parser.parse_args()
    run(args.tessdata.resolve(),args.font.resolve())
