// Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/diagnostic_policy/checkpoint_store/anchor_transaction/task_session.rs
// Amac: Checkpoint intent ile host-local tanilama onayini ayirir
// Modul - Rust
// Version: 0.1.0
// Aciklama: Kayit oncesi onay yok; belirsiz islemde oturum kapanir
// Bagimli Oldugu Katman: Runtime | Storage | Core

//! Experimental diagnostic session only. Backend trust and disk durability
//! remain unqualified. No production grant, worker dispatch or OS side effect.

use super::{checked_read, publish, recover, AnchorBackend, AnchorState, TransactionError};
use crate::diagnostic_policy::{
    DiagnosticLedger, DiagnosticLedgerError, DiagnosticProposal, DiagnosticResult, DiagnosticStatus,
};
use nova10_core::RequestId;
use std::{path::PathBuf, time::Instant};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SessionError {
    Closed,
    HistoryChanged,
    Ledger(DiagnosticLedgerError),
    Transaction(TransactionError),
}

/// Owns the backend and ledger; no mutable ledger or backend accessor.
/// Drop and explicit recovery are required after uncertain storage operations.
pub struct DiagnosticSession<B: AnchorBackend> {
    directory: PathBuf,
    backend: B,
    ledger: DiagnosticLedger,
    anchor: super::HeadAnchor,
    closed: bool,
}

impl<B: AnchorBackend> DiagnosticSession<B> {
    // @dev-id NOVA10-RUNTIME-062
    // @purpose Dogrulanmis checkpoint'ten yetkisiz oturum olusturur.
    // @contract Trusted single writer; no restoration of approvals.
    pub fn open(directory: PathBuf, mut backend: B) -> Result<Self, SessionError> {
        let ledger = recover(&directory, &mut backend).map_err(SessionError::Transaction)?;
        let AnchorState::Stable(anchor) =
            checked_read(&mut backend).map_err(SessionError::Transaction)?
        else {
            return Err(SessionError::HistoryChanged);
        };
        let verified = super::recover_anchored_chain(&directory, anchor)
            .map_err(TransactionError::Checkpoint)
            .map_err(SessionError::Transaction)?;
        if ledger.checkpoint_ids() != verified.checkpoint_ids() {
            return Err(SessionError::HistoryChanged);
        }
        Ok(Self {
            directory,
            backend,
            ledger,
            anchor,
            closed: false,
        })
    }

    pub fn is_closed(&self) -> bool {
        self.closed
    }

    fn ensure_current(&mut self) -> Result<(), SessionError> {
        if self.closed {
            return Err(SessionError::Closed);
        }
        let result = (|| {
            let state = checked_read(&mut self.backend).map_err(SessionError::Transaction)?;
            if state != AnchorState::Stable(self.anchor) {
                return Err(SessionError::HistoryChanged);
            }
            let persisted = super::recover_anchored_chain(&self.directory, self.anchor)
                .map_err(TransactionError::Checkpoint)
                .map_err(SessionError::Transaction)?;
            if persisted.checkpoint_ids() != self.ledger.checkpoint_ids() {
                return Err(SessionError::HistoryChanged);
            }
            Ok(())
        })();
        if result.is_err() {
            self.closed = true;
        }
        result
    }

    // @dev-id NOVA10-RUNTIME-063
    // @purpose Yeni ID kaydi dogrulanmadan onaylanabilir proposal sunmaz.
    // @reason Belirsiz publication sonrasi bellek ici gate kullanilmamali.
    // @contract Experimental checkpoint protocol; not qualified durability.
    pub fn submit(&mut self, proposal: DiagnosticProposal) -> Result<RequestId, SessionError> {
        self.ensure_current()?;
        let id = self.ledger.submit(proposal).map_err(SessionError::Ledger)?;
        match publish(&self.directory, &mut self.backend, &self.ledger) {
            Ok(anchor) => {
                self.anchor = anchor;
                Ok(id)
            }
            Err(error) => {
                self.closed = true;
                Err(SessionError::Transaction(error))
            }
        }
    }

    pub fn status(&self, id: &RequestId) -> Option<DiagnosticStatus> {
        if self.closed {
            return None;
        }
        self.ledger.status(id)
    }

    pub fn pending_proposal(&self, id: &RequestId) -> Option<&DiagnosticProposal> {
        if self.closed {
            return None;
        }
        self.ledger.pending_proposal(id)
    }

    pub fn approve(&mut self, id: &RequestId, now: Instant) -> Result<(), SessionError> {
        self.ensure_current()?;
        self.ledger.approve(id, now).map_err(SessionError::Ledger)
    }

    pub fn evaluate(
        &mut self,
        id: &RequestId,
        now: Instant,
        frame: &[u8],
    ) -> Result<DiagnosticResult, SessionError> {
        self.ensure_current()?;
        self.ledger
            .evaluate(id, now, frame)
            .map_err(SessionError::Ledger)
    }

    pub fn revoke(&mut self, id: &RequestId) -> Result<(), SessionError> {
        self.ensure_current()?;
        self.ledger.revoke(id).map_err(SessionError::Ledger)
    }
}
