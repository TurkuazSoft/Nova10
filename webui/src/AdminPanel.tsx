// Dosya Yolu: REPO_ROOT/webui/src/AdminPanel.tsx
// Amac: Sunucunun web-admin izniyle korunan ayri yonetim alani
// Modul - View React TypeScript
// Version: 0.3.1-preview
// Aciklama: Yerel hesap olusturma/onaylama, salt-okunur grup/izin on izlemesi; OWNER ayridir
// Bagimli Oldugu Katman: local-auth | ModelHub | App

import { useEffect, useState } from "react";
import { ModelHub } from "./ModelHub";

type AdminTab = "overview" | "users" | "models";
type Account = {
  username: string;
  role: "admin" | "user" | "pending";
  groups: string[];
  permissions: string[];
};

export function AdminPanel({ csrf, onModelsInstalled }: {
  csrf: string; onModelsInstalled: () => void;
}) {
  const [tab, setTab] = useState<AdminTab>("overview");
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [status, setStatus] = useState<"loading" | "ready" | "failed">("loading");
  const [refresh, setRefresh] = useState(0);
  const [username, setUsername] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [adminPassword, setAdminPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (tab !== "users") return;
    const controller = new AbortController();
    setStatus("loading");
    const load = async () => {
      const response = await fetch("/api/admin/users", {
        method: "GET", credentials: "same-origin", cache: "no-store",
        signal: controller.signal,
      });
      if (!response.ok) throw new Error("ADMIN_REQUIRED");
      const payload: unknown = await response.json();
      if (typeof payload !== "object" || payload === null ||
          !("ok" in payload) || payload.ok !== true ||
          !("users" in payload) || !Array.isArray(payload.users) || payload.users.length > 100)
        throw new Error("INVALID_ADMIN_USERS");
      const users: Account[] = [];
      for (const item of payload.users) {
        if (typeof item !== "object" || item === null ||
            !("username" in item) || typeof item.username !== "string" ||
            !/^[A-Za-z0-9][A-Za-z0-9_.-]{2,31}$/.test(item.username) ||
            !("role" in item) || !["admin", "user", "pending"].includes(String(item.role)) ||
            !("groups" in item) || !Array.isArray(item.groups) || item.groups.length > 64 ||
            !item.groups.every((group: unknown) => typeof group === "string" && group.length <= 64) ||
            !("permissions" in item) || !Array.isArray(item.permissions) || item.permissions.length > 32 ||
            !item.permissions.every((permission: unknown) => typeof permission === "string" &&
              /^[a-z][a-z0-9_.-]{1,63}$/.test(permission)))
          throw new Error("INVALID_ADMIN_USERS");
        users.push({
          username: item.username, role: item.role as Account["role"],
          groups: item.groups as string[], permissions: item.permissions as string[],
        });
      }
      if (!controller.signal.aborted) { setAccounts(users); setStatus("ready"); }
    };
    void load().catch(() => {
      if (!controller.signal.aborted) {
        setAccounts([]); setStatus("failed");
      }
    });
    return () => controller.abort();
  }, [tab, refresh]);

  const manageUser = async (action: "create" | "set-status",
    target: string, role?: "user" | "pending") => {
    if (busy || !adminPassword) return;
    setBusy(true);
    setNotice("");
    try {
      const body = action === "create"
        ? { action, username: target, new_password: newPassword, admin_password: adminPassword }
        : { action, username: target, role, admin_password: adminPassword };
      const response = await fetch("/api/admin/users", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify(body),
      });
      const payload: unknown = await response.json();
      if (!response.ok || typeof payload !== "object" || payload === null ||
          !("ok" in payload) || payload.ok !== true)
        throw new Error("İşlem reddedildi. Admin parolanı, kullanıcı adını ve oturumunu kontrol et.");
      setNotice(action === "create"
        ? "Hesap beklemede oluşturuldu. Giriş yapabilmesi için hesabı onayla."
        : role === "user" ? "Kullanıcı onaylandı." : "Hesap beklemeye alındı; eski oturumları kapatıldı.");
      setUsername("");
      setRefresh((value) => value + 1);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "İşlem tamamlanamadı.");
    } finally {
      // Never keep typed passwords in React state after the request.
      setAdminPassword("");
      setNewPassword("");
      setBusy(false);
    }
  };

  return <section className="nova-admin-page" aria-label="Nova10 Admin Paneli">
    <header className="nova-settings-header">
      <p className="model-overline">NOVA10 · WEB YÖNETİMİ</p>
      <h2>Admin Paneli</h2>
      <p>Yerel web yöneticisine açık kullanıcı envanteri ve model yönetimi. Nova10 OWNER yetkisi vermez.</p>
    </header>
    <nav className="nova-admin-tabs" aria-label="Admin bölümleri">
      <button type="button" className={tab === "overview" ? "active" : ""}
        aria-current={tab === "overview" ? "page" : undefined}
        onClick={() => setTab("overview")}>Genel</button>
      <button type="button" className={tab === "users" ? "active" : ""}
        aria-current={tab === "users" ? "page" : undefined}
        onClick={() => setTab("users")}>Kullanıcılar</button>
      <button type="button" className={tab === "models" ? "active" : ""}
        aria-current={tab === "models" ? "page" : undefined}
        onClick={() => setTab("models")}>Modeller</button>
    </nav>
    <div className="nova-admin-content">
      {tab === "overview" && <div className="nova-settings-panel">
        <h3>Yönetim kapsamı</h3>
        <p>Bu alan yalnızca local-auth tarafından admin rolü doğrulanan oturumlarda açılır.
          Sunucu genelinde model indirme yetkisi ayrı API denetimine bağlıdır.</p>
        <p>Yönetici parolanı tekrar girerek yerel kullanıcı oluşturabilir, hesabı
          onaylayabilir veya beklemeye alabilirsin. Admin terfisi, grup ataması,
          hesap silme veya OWNER/worker yetkisi buradan verilemez.</p>
      </div>}
      {tab === "users" && <div className="nova-settings-panel">
        <h3>Kullanıcılar, gruplar ve etkin izinler</h3>
        <div className="nova-settings-field">
          <label htmlFor="nova-admin-confirm-password">Yönetici parolanı doğrula</label>
          <input id="nova-admin-confirm-password" type="password" autoComplete="current-password"
            maxLength={128} value={adminPassword}
            onChange={(event) => setAdminPassword(event.target.value)} disabled={busy} />
          <small>Her işlem için tekrar istenir. Parolan tarayıcıda kalıcı saklanmaz.</small>
        </div>
        <form className="nova-settings-field" onSubmit={(event) => {
          event.preventDefault(); void manageUser("create", username);
        }}>
          <h4>Yeni yerel kullanıcı oluştur</h4>
          <label htmlFor="nova-admin-new-username">Kullanıcı adı</label>
          <input id="nova-admin-new-username" type="text" minLength={3} maxLength={32}
            pattern="[A-Za-z0-9][A-Za-z0-9_.-]{2,31}" required
            value={username} onChange={(event) => setUsername(event.target.value)}
            disabled={busy} />
          <label htmlFor="nova-admin-new-password">Yeni kullanıcının parolası</label>
          <input id="nova-admin-new-password" type="password" autoComplete="new-password"
            minLength={12} maxLength={128} required value={newPassword}
            onChange={(event) => setNewPassword(event.target.value)} disabled={busy} />
          <button className="nova-settings-primary" type="submit"
            disabled={busy || !adminPassword || newPassword.length < 12 || !username}>
            Beklemede hesap oluştur
          </button>
        </form>
        {notice && <p role="status" className="nova-settings-notice">{notice}</p>}
        {status === "loading" && <p role="status">Yetkili kullanıcı listesi alınıyor…</p>}
        {status === "failed" && <p role="alert">Kullanıcı listesi okunamadı veya yetki reddedildi.</p>}
        {status === "ready" && <table className="nova-admin-user-table">
          <thead><tr><th scope="col">Kullanıcı</th><th scope="col">Web rolü</th>
            <th scope="col">Gruplar</th><th scope="col">Etkin izinler</th>
            <th scope="col">Hesap işlemi</th></tr></thead>
          <tbody>{accounts.map((item) => <tr key={item.username}>
            <td>{item.username}</td>
            <td>{item.role === "admin" ? "Admin" : item.role === "pending" ? "Beklemede" : "Kullanıcı"}</td>
            <td>{item.groups.length ? item.groups.join(", ") : "—"}</td>
            <td><details><summary>{item.permissions.length} izin</summary>
              <ul>{item.permissions.map((permission) => <li key={permission}><code>{permission}</code></li>)}</ul>
            </details></td>
            <td>{item.role === "admin" ? "Konsol korumalı" : <button type="button"
              disabled={busy || !adminPassword}
              onClick={() => { void manageUser("set-status", item.username,
                item.role === "pending" ? "user" : "pending"); }}>
              {item.role === "pending" ? "Hesabı onayla" : "Beklemeye al"}
            </button>}</td>
          </tr>)}</tbody>
        </table>}
        <p className="nova-settings-muted">Admin rolü bu ekrandan verilmez; son admin korunur.
          Grup yönetimi ve kaynak izinleri sonraki aşamadır. OWNER ve özel sohbet erişimi
          devredilmez; işlem sonrası kullanıcı listesini yeniden yükleyebilirsin.</p>
      </div>}
      {tab === "models" && <ModelHub csrf={csrf} onInstalled={onModelsInstalled} />}
    </div>
  </section>;
}
