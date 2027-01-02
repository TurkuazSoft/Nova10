// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/lib.rs
// Amac: Native runtime giris modulu
// Modul - Rust
// Version: 0.1.2
// Aciklama: Yetkisiz worker gozlemi icin lifecycle politikasi
// Bagimli Oldugu Katman: IPC

//! Host-owned child lifecycle and diagnostic observation; no production dispatch API.

pub mod authority;
#[cfg(all(feature = "experimental-auth", any(target_os = "linux", windows)))]
pub mod bundled_worker;
pub mod child;
pub mod diagnostic_policy;
pub mod identity;
pub mod memory_authority;
pub mod observed_child;
#[cfg(feature = "ocr-native-qa")]
pub mod ocr_native;
#[cfg(feature = "pdf-native-qa")]
pub mod pdf_native;
pub mod pipe_observer;
#[cfg(all(feature = "experimental-auth", any(target_os = "linux", windows)))]
pub mod process_proof;
pub mod sandbox;
pub mod supervisor;
