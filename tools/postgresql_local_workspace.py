# Dosya Yolu: REPO_ROOT/tools/postgresql_local_workspace.py
# Amac: Kurulu ayri PostgreSQL kullanici alanini kanonik Windows girisinden ac.
# Modul - Python Host | BURAK DEV STANDARD
"""Explicit owner-local candidate; no SQLite fallback, setup, migration or admin."""
from contextlib import contextmanager, ExitStack
import os
import re
from pathlib import Path
import sys
from threading import Event
import time

from services.control_plane_contracts import ControlPlaneRenderedResponse
from services.project_memory_session import WindowsAccountObservation
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.portable_postgresql import directory, require
from tools.portable_postgresql_driver import load_windows_driver
from tools.postgresql_cluster_layout import open_prepared_cluster
from tools.postgresql_local_setup import DATA_NAME, _confirm, _owned_setup_job, _ensure_owner
from tools.postgresql_windows_private_root import private_root_lease
from tools.postgresql_workspace_host import open_owned_vault_workspace
from tools.portable_qa import configure_portable_environment, open_local_handoff
from tools.webui_assets import load_webui_assets
from tools.windows_memory_account import read_windows_account

REFUSED = "PG_LOCAL_WORKSPACE_REFUSED"


class _NoControlPlane:
    """No observation/runtime controller in this isolated data-only process."""
    def handle(self, request):
        return self.render_error(status_code=401, error_code="CONTROL_PLANE_UNAUTHORIZED",
                                 request_id=request.request_id)

    def render_error(self, *, status_code, error_code, request_id):
        return ControlPlaneRenderedResponse(status_code, {"ok":False,"error":error_code}, request_id)


@contextmanager
def workspace_listener(host, assets, *, portable_runtime=None, pdf_bridge=None, ocr_bridge=None, raster_bridge=None, research_peer=None):
    """Actual existing HTTP transport with no native/admin control plane."""
    controller=host.controller(assets, local_data_only=True,portable_runtime=portable_runtime,
                               pdf_bridge=pdf_bridge,ocr_bridge=ocr_bridge,raster_bridge=raster_bridge,
                               **({"research_peer":research_peer} if research_peer is not None else {}))
    server=ControlPlaneHttpServer(_NoControlPlane(),"127.0.0.1",0,5,16384,
                                  web_workspace=controller)
    try:
        address,port=server.start()
        require(address=="127.0.0.1" and 0<port<=65535, REFUSED)
        yield f"http://{address}:{port}/"
    finally:
        server.stop()


def select_installed_ocr(*, app_root, pdf_bridge, before, source, output):
    """Existing owner setup only; no package or engine installation."""
    if pdf_bridge is None:
        return None
    require(read_windows_account()==before,REFUSED)
    from services.ocr_native_bridge import InstalledOcrCandidate
    candidate=InstalledOcrCandidate(app_root)
    if not candidate.status():
        return None
    selected=_confirm(source,output,
        "Bu oturumda seçtiğin PNG için yerel OCR önizlemesini açmak ister misin? "
        "Türkçe ve İngilizce metin geçici ve doğrulanmamış olur; belgeye, sohbete "
        "veya veri tabanına otomatik kaydedilmez. Yeni motor indirilmez.")
    require(read_windows_account()==before,REFUSED)
    return candidate if selected else None


def select_installed_raster(*, app_root, ocr_bridge, before, source, output):
    """An installed PNG OCR engine alone does not grant PDF rendering."""
    if ocr_bridge is None:
        return None
    require(read_windows_account()==before,REFUSED)
    from services.ocr_raster_native_bridge import InstalledRasterCandidate
    candidate=InstalledRasterCandidate(app_root)
    if not candidate.status():
        return None
    selected=_confirm(source,output,
        "Ayrıca kayıtlı PDF'lerin metinsiz seçili sayfasında yerel OCR önizlemesini açmak ister misin? "
        "Yalnız açıkça seçtiğin sayfa işlenir; sonuç doğrulanmamış ve geçicidir. "
        "Orijinal veya düzeltmeler değişmez. Yeni motor indirilmez.")
    require(read_windows_account()==before,REFUSED)
    return candidate if selected else None


def select_owner_research(*, before, source, output):
    """Optional existing local provider. No probe, query, startup or installation."""
    require(read_windows_account()==before,REFUSED)
    selected=_confirm(source,output,"Bu oturumda kendi çalıştırdığın yerel SearXNG arama hizmetini seçmek ister misin? "
                    "Yalnız açıkça gönderdiğin arama sorgusu iletilir; hizmet kendi ayarına göre "
                    "sorguyu dış arama motorlarına gönderebilir. Otomatik arama veya kurulum yapılmaz.")
    require(read_windows_account()==before,REFUSED)
    if not selected:
        return None
    print("Yerel SearXNG portu (127.0.0.1, iptal için Enter): ",end="",file=output,flush=True)
    value=source.readline(8)
    require(not value or value.endswith("\n"),REFUSED)
    if not re.fullmatch(r"[1-9][0-9]{3,4}\r?\n",value) or not 1024<=int(value)<=65535:
        return None
    require(read_windows_account()==before,REFUSED)
    from tools.windows_research_listener import WindowsResearchListener
    try:
        peer=WindowsResearchListener(int(value),before)
    except (PermissionError,OSError,ValueError,TypeError,AttributeError):
        print("Yerel arama hizmeti doğrulanamadı; Web Search kapalı.",file=output,flush=True)
        return None
    accepted=False
    try:
        approved=_confirm(source,output,
            f"Bu oturumda {peer.label} tarafından dinlenen 127.0.0.1:{peer.port} hizmetine "
            "yalnız ayrıca onayladığın sorguları göndermeyi kabul ediyor musun? "
            "Sohbet geçmişi, belgeler, hafıza ve kimlik bilgileri gönderilmez.")
        require(read_windows_account()==before,REFUSED)
        if not approved:
            return None
        try:
            peer.check_listener()
        except PermissionError:
            print("Yerel arama hizmeti değişti; Web Search kapalı.",file=output,flush=True)
            return None
        accepted=True
        return peer
    finally:
        if not accepted:
            peer.close()


def select_owner_calendar(*,before,source,output):
    """Existing foreground consent: ordinary calendar/export and restore are independent."""
    require(read_windows_account()==before,REFUSED)
    calendar=_confirm(source,output,
        "Bu oturumda kişisel hatırlatmalar ve takvim yedeği indirmeyi açmak ister misin? "
        "Gerekirse mevcut PostgreSQL'e ayrı ve sınırlı takvim şeması eklenir. "
        "Mevcut sohbet verileri değişmez; arka plan çalıştırma ve otomatik ağ saati kapalı.")
    require(read_windows_account()==before,REFUSED)
    if not calendar:return False,False
    restore=_confirm(source,output,
        "Bu oturumda ayrıca yalnız boş takvime takvim yedeği geri yüklemeyi açmak ister misin? "
        "Takvim için dar restore izinleri etkinleştirilir; sohbet geri yükleme izni verilmez.")
    require(read_windows_account()==before,REFUSED)
    return True,restore


def select_owner_calendar_series(*,before,source,output,calendar_enabled):
    """Separate explicit local decision for durable finite-series schema, not a timer."""
    require(type(calendar_enabled) is bool and read_windows_account()==before,REFUSED)
    if not calendar_enabled:return False
    enabled=_confirm(source,output,
        "Günlük/haftalık sonlu hatırlatma serilerini duraklatma, sürdürme ve ayrı v2 yedeğiyle açmak ister misin? "
        "Gerekirse ayrı seri tablosu eklenir; önceki tekil kayıtlar değişmez. "
        "Seri şeması olan takvimi eski modda açmak güvenli değildir. Arka plan çalıştırma kapalı.")
    require(read_windows_account()==before,REFUSED)
    return enabled


def select_owner_maintenance(*,before,source,output):
    """Independent local instance-owner decision, not system or update authority."""
    require(read_windows_account()==before,REFUSED)
    enabled=_confirm(source,output,
        "Bu oturumda yalnız yerel kurulum sahibine Gözcü sağlık raporunu açmak ister misin? "
        "CPU, bellek, disk ve bağlantı ölçümü yalnız isteğinle yapılır. "
        "Ayrıca yerel model izni varsa seçtiğin kurulu modelle yeni ölçümün önceliğini isteyebilirsin. "
        "Kullanıcı verisi, otomatik işlem ve dış gönderim yok.")
    require(read_windows_account()==before,REFUSED)
    return enabled


def select_owner_maintenance_history(*,before,source,output,maintenance_enabled):
    require(type(maintenance_enabled) is bool and read_windows_account()==before,REFUSED)
    if not maintenance_enabled:return False
    enabled=_confirm(source,output,
        "Gözcü ölçüm geçmişini ayrı sistem tablosunda açmak ister misin? "
        "Yalnız isteğinle ölçüm kaydedilir; en çok 256 kayıt, otomatik silme veya dış gönderim yok. "
        "İlk açık onayda ayrı dar PostgreSQL rolü oluşturulur.")
    require(read_windows_account()==before,REFUSED)
    return enabled


def select_owner_maintenance_scheduler(*,before,source,output,history_enabled,calendar_enabled):
    require(type(history_enabled) is bool and type(calendar_enabled) is bool and read_windows_account()==before,REFUSED)
    if not history_enabled or not calendar_enabled:return False
    enabled=_confirm(source,output,
        "Gözcü için yerel ölçüm planlarını açmak ister misin? İlk açık onayda ayrı zamanlama rolü oluşturulur. "
        "Planlar yalnız bu izinli, oturum açık ve imzalı saat doğrulanmışken çalışır. "
        "Kapanınca ölçüm durur; eski planlar korunur. Model, güncelleme ve dış gönderim yok.")
    require(read_windows_account()==before,REFUSED)
    return enabled


def select_owner_maintenance_system_run(*,before,source,output,scheduler_enabled):
    require(type(scheduler_enabled) is bool and read_windows_account()==before,REFUSED)
    if not scheduler_enabled:return False,False
    enabled=_confirm(source,output,
        "Gözcü planları tarayıcı oturumu kapalıyken de bu yerel uygulama açık kaldığı sürece çalışsın mı? "
        "Yalnız kurulum sahibinin yerel sistem ölçümleri; kapatınca veya sahiplik sona erince durur. "
        "Otomatik açılış, model, güncelleme veya dış rapor gönderimi yok.")
    require(read_windows_account()==before,REFUSED)
    if not enabled:return False,False
    signed=_confirm(source,output,
        "Yalnız etkin ölçüm planı varken doğrulanmış UTC için mevcut sabit imzalı zaman kaynaklarına "
        "ağ isteği gönderilmesine ayrıca izin veriyor musun? Yerel saat kullanılmaz; kişisel veri gönderilmez.")
    require(read_windows_account()==before,REFUSED)
    # A declined second permission means the independent runner stays off.
    return signed,signed


def foreground_maintenance_loop(host,*,read_key,monotonic,sleep):
    """Existing foreground console lifetime; no new timer/thread or HTTP tick."""
    next_tick=None
    while True:
        key=read_key()
        if key in ("\r","\n"):return
        now=monotonic()
        if next_tick is None or now>=next_tick:
            host.maintenance_schedule_tick()
            next_tick=monotonic()+30
        sleep(.2)


# @dev-id NOVA10-PGTRAY-003
# @purpose One foreground PG session with optional native tray lifetime.
# @reason Reopening requires fresh local approval and the original enrollment;
# concurrent or expired proofs cannot restore authority.
# @contract One existing listener and maintenance loop. No startup service,
# no SQLite fallback, no code printed, no extra grant or automatic model.
def foreground_tray_loop(host,*,before,enrollment,url,stop,reopen,maintenance_enabled,
                         read_key,monotonic,sleep,confirm,open_handoff):
    last_valid=monotonic()
    next_probe=last_valid
    next_tick=None
    verified=False
    def check():
        checked,current=host.tray_owner_snapshot(before)
        if checked and current!=enrollment:
            raise PermissionError(REFUSED)
        return checked
    while not stop.is_set():
        if read_key() in ("\r","\n"):
            break
        now=monotonic()
        if now>=next_probe:
            verified=check()
            if verified:
                last_valid=monotonic()
            elif now-last_valid>=8:
                break
            next_probe=monotonic()+2
        if reopen.is_set():
            reopen.clear()
            if check() and not stop.is_set() and confirm(stop):
                if not stop.is_set() and check():
                    code=host._issue_pairing(approve=lambda:not stop.is_set(),
                        expected_observation=before,expected_enrollment=enrollment)
                    if not stop.is_set() and check():
                        # If handing the exact code off fails, fail closed. Do not
                        # print it, retry implicitly or leave new authority alive.
                        require(open_handoff(url,code),REFUSED)
                    else:
                        break
            # Coalesce any Open messages while the modal dialog was active.
            reopen.clear()
        if stop.is_set():
            break
        now=monotonic()
        if verified and maintenance_enabled and (next_tick is None or now>=next_tick):
            host.maintenance_schedule_tick()
            next_tick=monotonic()+30
        sleep(.2)
    stop.set()


def run_workspace_tray(host,*,before,enrollment,url,maintenance_enabled,source,output):
    """Called only after the initial actual console consent and handoff."""
    require(os.name=="nt" and source.isatty() and output.isatty(),REFUSED)
    import msvcrt
    from tools.windows_tray import WindowsTray, hide_owned_console, show_owned_console, confirm_pg_tray_reopen
    stop,reopen=Event(),Event()
    def request_open():
        if stop.is_set():return False
        reopen.set()
        return True
    tray=WindowsTray(request_open,stop.set)
    try:
        tray.start()
    except RuntimeError:
        # No console hidden, no grants changed. Existing console path remains.
        tray.close()
        print("Sistem tepsisi açılamadı; konsol açık kalacak.",file=output,flush=True)
        return False
    hidden=False
    try:
        print("PostgreSQL deneme alanı sistem tepsisinde. Aç: yeniden yerel onay. Çıkış: sunucuyu kapat.",file=output,flush=True)
        hidden=hide_owned_console()
        tray.mark_startup_complete()
        foreground_tray_loop(host,before=before,enrollment=enrollment,url=url,stop=stop,reopen=reopen,
            maintenance_enabled=maintenance_enabled,read_key=lambda:msvcrt.getwch() if msvcrt.kbhit() else None,
            monotonic=time.monotonic,sleep=time.sleep,confirm=confirm_pg_tray_reopen,open_handoff=open_local_handoff)
        return True
    except PermissionError:
        # Owner or custody loss closes this app-lifetime session normally.
        # Do not leave a hidden diagnostic process waiting for Enter.
        print("Yerel sahiplik veya bağlantı doğrulanamadı; çalışma alanı kapanıyor.",file=output,flush=True)
        return True
    except BaseException:
        # Rust diagnostic exit can wait for Enter; never leave its owned
        # console hidden on a failed tray session.
        if hidden:show_owned_console()
        raise
    finally:
        stop.set()
        try:tray.close()
        except RuntimeError:
            if hidden:show_owned_console()
            raise


def run_local_workspace(*, source, output):
    """Open only a previously provisioned enrolled Windows account.

    Optional owned portable models require explicit preparation and selection.
    Optional native PDF management is separate from model inference.
    Restore, PNG OCR and selected-page PDF OCR require distinct explicit owner approval
    and verified installed runtimes.
    System administration remains unavailable. Local pairing is consumed by the existing
    browser handoff, never printed to logs or returned in the CLI result.
    """
    require(os.name=="nt" and source.isatty() and output.isatty()
            and sys.flags.isolated and sys.flags.no_site and sys.flags.ignore_environment, REFUSED)
    before=read_windows_account()
    require(isinstance(before,WindowsAccountObservation),REFUSED)
    app_root=Path(__file__).resolve().parents[2]
    state=configure_portable_environment(dict(os.environ),app_root=app_root)
    root=state.parent/DATA_NAME
    directory(root)
    assets=load_webui_assets(app_root/"app"/"webui"/"dist")
    if not _confirm(source,output,"Ayrı PostgreSQL deneme çalışma alanı açılacak. "
                    "Sohbet geçmişi, projeler, ayarlar ve yedek indirme kullanılabilir; "
                    "Yerel motor, PDF bilgi tabanı ve kurulu PNG/PDF OCR ayrı izinlerle açılabilir. Sistem yönetimi kapalı; çalışma alanı geri yükleme ayrı onay gerektirir."):
        return "cancelled"
    require(read_windows_account()==before,REFUSED)
    enable_model=_confirm(source,output,"Bu oturumda portable Ollama model seçimini ve kataloğunu açmak ister misin? "
                          "Motor ve model otomatik indirilmez; her katalog indirmesi ayrı onay gerektirir.")
    require(read_windows_account()==before,REFUSED)
    pdf_bridge=None
    from services.pdf_native_bridge import InstalledPdfCandidate
    candidate=InstalledPdfCandidate(app_root)
    if candidate.status():
        if _confirm(source,output,"Bu oturumda yerel PDF bilgi tabanı yönetimini açmak ister misin? "
                    "Belgeler yalnız kendi PostgreSQL alanında saklanır; PDF OCR ayrıca izin gerektirir; model bağlamı yalnız ayrıca model izni varsa seçilebilir."):
            pdf_bridge=candidate
    require(read_windows_account()==before,REFUSED)
    ocr_bridge=select_installed_ocr(app_root=app_root,pdf_bridge=pdf_bridge,before=before,source=source,output=output)
    require(read_windows_account()==before,REFUSED)
    raster_bridge=select_installed_raster(app_root=app_root,ocr_bridge=ocr_bridge,before=before,source=source,output=output)
    require(read_windows_account()==before,REFUSED)
    enable_restore=_confirm(source,output,"Bu oturumda kendi çalışma alanı yedeğini geri yüklemeyi açmak ister misin? "
        "Yalnız boş çalışma alanında doğrulanmış yedek kullanılabilir; gerekli ayrı restore rolü izinleri etkinleştirilir.")
    require(read_windows_account()==before,REFUSED)
    enable_calendar,enable_calendar_restore=select_owner_calendar(before=before,source=source,output=output)
    enable_calendar_series=select_owner_calendar_series(before=before,source=source,output=output,calendar_enabled=enable_calendar)
    require(read_windows_account()==before,REFUSED)
    enable_maintenance=select_owner_maintenance(before=before,source=source,output=output)
    enable_maintenance_history=select_owner_maintenance_history(before=before,source=source,output=output,maintenance_enabled=enable_maintenance)
    enable_maintenance_scheduler=select_owner_maintenance_scheduler(before=before,source=source,output=output,history_enabled=enable_maintenance_history,calendar_enabled=enable_calendar)
    enable_maintenance_system_run,enable_maintenance_signed_time=select_owner_maintenance_system_run(
        before=before,source=source,output=output,scheduler_enabled=enable_maintenance_scheduler)
    tray_requested=_confirm(source,output,"Bu çalışma alanı sistem tepsisinde çalışsın mı? "
        "İlk yerel onaydan sonra yalnız kendi konsolu gizlenir. Aç seçeneği yeni yerel onay ister; "
        "Çıkış mevcut PostgreSQL işlemini ve tarayıcı erişimini kapatır.")
    require(read_windows_account()==before,REFUSED)
    # Only verified existing engine and driver; never fetch from this command.
    load_windows_driver(app_root)
    with private_root_lease(root):
        prepared=open_prepared_cluster(root)
    with _owned_setup_job(app_root,prepared,observe_now=read_windows_account,
                          before=before) as (job,password):
        require(_ensure_owner(job,prepared,password,observe_now=read_windows_account,
                              before=before,approve=lambda:False)=="existing",REFUSED)
        with open_owned_vault_workspace(job,prepared,password,expected_observation=before,enable_restore=enable_restore,
                                        enable_calendar=enable_calendar,enable_calendar_restore=enable_calendar_restore,enable_calendar_series=enable_calendar_series,enable_maintenance=enable_maintenance,enable_maintenance_history=enable_maintenance_history,enable_maintenance_scheduler=enable_maintenance_scheduler,
                                        enable_maintenance_system_run=enable_maintenance_system_run,enable_maintenance_signed_time=enable_maintenance_signed_time) as host:
            from services.portable_ollama_runtime import PortableOllamaRuntime
            runtime=PortableOllamaRuntime(app_root) if enable_model else None
            with ExitStack() as scope:
                peer=select_owner_research(before=before,source=source,output=output) if runtime is not None else None
                if peer is not None:
                    scope.callback(peer.close)
                url=scope.enter_context(workspace_listener(host,assets,portable_runtime=runtime,
                    pdf_bridge=pdf_bridge,ocr_bridge=ocr_bridge,raster_bridge=raster_bridge,research_peer=peer))
                enrollment=None
                if tray_requested:
                    checked,enrollment=host.tray_owner_snapshot(before)
                    require(checked,REFUSED)
                    code=host.issue_local_pairing(source=source,output=output,
                        expected_observation=before,expected_enrollment=enrollment)
                else:
                    code=host.issue_local_pairing(source=source,output=output)
                require(read_windows_account()==before and open_local_handoff(url,code),REFUSED)
                code=None
                if tray_requested:
                    try:
                        if run_workspace_tray(host,before=before,enrollment=enrollment,url=url,
                                maintenance_enabled=enable_maintenance_scheduler,source=source,output=output):
                            return "closed"
                    except KeyboardInterrupt:
                        return "closed"
                print("PostgreSQL deneme alanı açık. Kapatmak için Enter'a bas.",file=output,flush=True)
                try:
                    if enable_maintenance_scheduler:
                        import msvcrt,time
                        foreground_maintenance_loop(host,read_key=lambda:msvcrt.getwch() if msvcrt.kbhit() else None,monotonic=time.monotonic,sleep=time.sleep)
                    else:source.readline(16)
                except KeyboardInterrupt:
                    pass
    return "closed"
