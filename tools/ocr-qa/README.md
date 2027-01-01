<!--
Dosya Yolu: REPO_ROOT/tools/ocr-qa/README.md
Amac: Sabit sentetik OCR QA girdisi ve provenans
Modul - Markdown | Version: 0.1.0
Aciklama: Windows aday, urun veya kullanici dosyasi degil
Bagimli Oldugu Katman: QA Tool
-->
# Fixed OCR QA inputs

Synthetic fixed test, no user material or actual vehicle fitment claim.
The PNG was generated from plain test strings using Pillow 13 and
DejaVu Sans (font not distributed here). Grayscale PNG
db6f93700c10ed732b176cae3f306247127e957f4b5fcf6e3d8e021959ed8f46;
single-page raster-only PDF d9664e2e48d5bcf47adc6b9468163f2d3dd3c85764ac92732f9e646e4ef57992
built from the same pixels, no text layer. Data is fictitious: the
number 9807289880 is a fixed token, not a verified product claim.
Model-language pins are the reviewed official tessdata_fast 4.1.0 commit
65727574dfcd264acbb0c3e07860e4e9e9b22185.

The explicit Windows OCR candidate CI marker uses vcpkg exact
76722a1eb383175d39e3e55a12ed675a64d3eb41, Tesseract 5.5.6 static,
default curl/libarchive/training features off, no PATH/service/registry
integration. Source downloads verified by upstream pinned port hashes,
binary-cache disabled. Windows Python 3.12 renderer fixture-only venv
with pinned official PDFium and Pillow wheels. The job tests real
recognition with exact fixed text and emits receipt and package/notice
inventory; no exe artifact distribution and no claimed license closure
or native isolation. Product runtime, sandbox/admission, arbitrary
input, management selection, portable package and release separate.

Sources: [Tesseract vcpkg port](https://github.com/microsoft/vcpkg/blob/76722a1eb383175d39e3e55a12ed675a64d3eb41/ports/tesseract/portfile.cmake),
[official build guide](https://tesseract-ocr.github.io/tessdoc/Compiling.html),
[PDFium wheel](https://pypi.org/project/pypdfium2/5.16.1/),
[Pillow](https://pypi.org/project/Pillow/13.0.0/).

## Isolated raster chain candidate

The existing fixed PNG native proof remains mandatory. The separate
fixed raster chain stages the exact CPython 3.14.11 embeddable archive
and PDFium 5.16.1 Windows wheel (pinned archive and DLL SHA-256), includes
the wheel notices, and runs only the fixed one-page scanned fixture.
The guest accepts only its exact SHA via stdin, preflights dimensions
before allocating the bitmap, enforces a maximum of 2M pixels and
emits bounded RGB PNG via stdout. It requires no host-installed Pillow
or subprocess in the raster guest. The host validates the source and
recursive stage inventory, fresh AppContainer with no network
capabilities, one-process 256 MiB kill-on-close Job, exact process image,
deadline, stdout/stderr and unchanged staged files. Only the resulting
fixed 2000×850 PNG bytes enter the independent existing native OCR
worker with a new stage and profile; the fixed TR/EN/OEM result is
required. The candidate receipt records both source and derived image
hash, native raster and separate OCR outcome. User files, cancellation
and revocation, arbitrary scanning and product authorization remain
separate unqualified gates.


## Active native OCR cancellation candidate

A dedicated fixed PNG test creates a fresh AppContainer and one-process
Job, resumes the actual pinned Tesseract executable with only a PNG
signature on its inherited anonymous stdin pipe, and withholds EOF.
The host must observe the child still running, terminate its Job,
observe exit 79 within 5 seconds, accept no recognized output, verify
unchanged source/runtime hashes and remove the private stage/profile.
A separate fresh job must still recognize all fixed TR/EN/OEM strings.
The candidate receipt distinguishes this native incomplete-input
cancellation from mid-recognition, PDF-render cancellation, late-result
revocation and actual product authorization; those are not yet qualified.


## Native raster late-result gate candidate

For the exact 18,024-byte fixed PDF only, the QA guest optionally
reads the exact source length on its inherited stdin, performs the
actual pinned PDFium render, publishes only the SHA-256 readiness
marker, and waits for one explicit G byte before releasing PNG bytes.
The normal native raster→OCR proof still runs unchanged. A second
independent native AppContainer/Job must reach a gate digest equal
to the normal render, remain alive with no grant, and be terminated
with exit 79. No PNG bytes or OCR job may follow the cancelled render;
source and runtime hashes are rechecked and the temporary output is
removed. The receipt records native_result_gate_cancel, cancel_job_exit,
no_image_after_cancel and post-render-pre-publication scope. This is a
fixed real renderer cancellation after rendering, not proof of stopping
mid-render, product owner revocation or arbitrary user files.

## Separate portable engine QA archive

The fixed Windows candidate also constructs a deterministic
`ocr-runtime-qa.zip` (not installed and not a distribution package)
after the existing native proofs. It contains the exact static engine,
two pinned language models, original notices from all ten pinned
target dependency packages, the exact upstream tessdata Apache license,
the build package status and source/tree-bound canonical manifest.
It independently reopens and verifies every archive member, then runs
the existing actual AppContainer fixed PNG proof from the extracted
engine and language-data bytes. The updated QA artifact contains this
archive and the receipt's independent digest. No automatic download
or extraction in the application, no arbitrary images, and no new
admin capability. This is the separate engine payload required for
later native host/installation admission; PDFium raster packaging,
license/security closure, owner authorization and user OCR remain separate.
