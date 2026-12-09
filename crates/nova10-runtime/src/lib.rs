// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/lib.rs
// Amac: Native runtime giris modulu
// Modul - Rust
// Version: 0.1.0
// Aciklama: Yetkisiz worker gozlemi icin lifecycle politikasi
// Bagimli Oldugu Katman: IPC

//! Host-owned child lifecycle and observation policy; no worker launch or dispatch API.

pub mod child;
pub mod diagnostic_policy;
pub mod goal;
pub mod goal_store;
pub mod identity;
pub mod observed_child;
pub mod pipe_observer;
#[cfg(all(feature = "experimental-auth", any(target_os = "linux", windows)))]
pub mod process_proof;
pub mod sandbox;
pub mod supervisor;
