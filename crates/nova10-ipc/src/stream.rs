// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/src/stream.rs
// Amac: Sinirli IPC stream framing
// Modul - Rust
// Version: 0.1.0
// Aciklama: Read/Write tasima adaptoru ve terminal hata politikasi
// Bagimli Oldugu Katman: IPC

use crate::{decode_frame, validate_length, FrameError, HEADER_BYTES};
use std::{
    error::Error,
    fmt,
    io::{self, Read, Write},
};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StreamError {
    Closed,
    Truncated,
    Frame(FrameError),
    Io(io::ErrorKind),
}

impl fmt::Display for StreamError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Closed => f.write_str("stream closed"),
            Self::Truncated => f.write_str("truncated stream frame"),
            Self::Frame(error) => write!(f, "{error}"),
            Self::Io(kind) => write!(f, "stream I/O error: {kind:?}"),
        }
    }
}

impl Error for StreamError {}

fn read_error(error: io::Error) -> StreamError {
    if error.kind() == io::ErrorKind::UnexpectedEof {
        StreamError::Truncated
    } else {
        StreamError::Io(error.kind())
    }
}

/// Blocking framing adapter. The host must bound I/O time externally.
/// A successful frame is not peer authentication or authorization.
pub struct FrameReader<R> {
    inner: R,
    closed: bool,
}

impl<R: Read> FrameReader<R> {
    pub fn new(inner: R) -> Self {
        Self {
            inner,
            closed: false,
        }
    }

    // @dev-id NOVA10-IPC-004
    // @purpose Tam frame okur ve hata sonrasi stream'i kalici kapatir.
    // @reason Guvenilmeyen boyut veya eksik frame ile allocation/resync riskini azaltir.
    // @contract EOF only at frame boundary; no retry after partial I/O failure.
    pub fn read_frame(&mut self) -> Result<Option<Vec<u8>>, StreamError> {
        if self.closed {
            return Err(StreamError::Closed);
        }
        let result = self.read_next();
        if !matches!(&result, Ok(Some(_))) {
            self.closed = true;
        }
        result
    }

    fn read_next(&mut self) -> Result<Option<Vec<u8>>, StreamError> {
        let mut header = [0_u8; HEADER_BYTES];
        loop {
            match self.inner.read(&mut header[..1]) {
                Ok(0) => return Ok(None),
                Ok(_) => break,
                Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
                Err(error) => return Err(read_error(error)),
            }
        }
        self.inner
            .read_exact(&mut header[1..])
            .map_err(read_error)?;
        let length = u32::from_be_bytes(header) as usize;
        validate_length(length).map_err(StreamError::Frame)?;
        let mut frame = vec![0; HEADER_BYTES + length];
        frame[..HEADER_BYTES].copy_from_slice(&header);
        self.inner
            .read_exact(&mut frame[HEADER_BYTES..])
            .map_err(read_error)?;
        decode_frame(&frame).map_err(StreamError::Frame)?;
        Ok(Some(frame))
    }
}

/// Blocking framing writer. Invalid input is rejected before any bytes are
/// written; partial write or flush failure permanently closes the adapter.
pub struct FrameWriter<W> {
    inner: W,
    closed: bool,
}

impl<W: Write> FrameWriter<W> {
    pub fn new(inner: W) -> Self {
        Self {
            inner,
            closed: false,
        }
    }

    // @dev-id NOVA10-IPC-005
    // @purpose Dogrulanmis frame'i yazar ve I/O hatasinda yazmayi kapatir.
    // @reason Kismi yazimdan sonra sinir belirsizligi ile devam edilmemelidir.
    pub fn write_frame(&mut self, frame: &[u8]) -> Result<(), StreamError> {
        if self.closed {
            return Err(StreamError::Closed);
        }
        decode_frame(frame).map_err(StreamError::Frame)?;
        let result = self
            .inner
            .write_all(frame)
            .and_then(|()| self.inner.flush());
        if let Err(error) = result {
            self.closed = true;
            return Err(StreamError::Io(error.kind()));
        }
        Ok(())
    }
}
