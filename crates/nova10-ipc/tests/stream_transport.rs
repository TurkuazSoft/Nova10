// Dosya Yolu: REPO_ROOT/crates/nova10-ipc/tests/stream_transport.rs
// Amac: IPC stream transport contract testleri
// Modul - Rust
// Version: 0.1.0
// Aciklama: Parcalanma, hata, sinir ve gercek loopback testleri
// Bagimli Oldugu Katman: IPC | Test

use nova10_ipc::{
    encode_frame,
    stream::{FrameReader, FrameWriter, StreamError},
    FrameError,
};
use std::{
    io::{self, Cursor, Read, Write},
    net::{Ipv4Addr, TcpListener, TcpStream},
    time::Duration,
};

struct ByteReader<R>(R);

impl<R: Read> Read for ByteReader<R> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let length = buf.len().min(1);
        self.0.read(&mut buf[..length])
    }
}

#[test]
fn fragmented_and_consecutive_frames() {
    let first = encode_frame("Türkçe").unwrap();
    let second = encode_frame("second").unwrap();
    let mut bytes = first.clone();
    bytes.extend_from_slice(&second);
    let mut reader = FrameReader::new(ByteReader(Cursor::new(bytes)));
    assert_eq!(reader.read_frame(), Ok(Some(first)));
    assert_eq!(reader.read_frame(), Ok(Some(second)));
    assert_eq!(reader.read_frame(), Ok(None));
    assert_eq!(reader.read_frame(), Err(StreamError::Closed));
}

#[test]
fn incomplete_prefixes_are_terminal() {
    let frame = encode_frame("body").unwrap();
    for length in 1..frame.len() {
        let mut reader = FrameReader::new(&frame[..length]);
        assert_eq!(reader.read_frame(), Err(StreamError::Truncated));
        assert_eq!(reader.read_frame(), Err(StreamError::Closed));
    }
}

#[test]
fn invalid_size_and_encoding_are_terminal() {
    for (bytes, error) in [
        (vec![0; 4], FrameError::EmptyBody),
        (u32::MAX.to_be_bytes().to_vec(), FrameError::OversizedBody),
        (vec![0, 0, 0, 1, 0xff], FrameError::InvalidUtf8),
    ] {
        let mut reader = FrameReader::new(Cursor::new(bytes));
        assert_eq!(reader.read_frame(), Err(StreamError::Frame(error)));
        assert_eq!(reader.read_frame(), Err(StreamError::Closed));
    }
}

#[test]
fn invalid_outbound_frame_writes_nothing() {
    let mut output = Vec::new();
    let mut writer = FrameWriter::new(&mut output);
    assert_eq!(
        writer.write_frame(&[0]),
        Err(StreamError::Frame(FrameError::MissingHeader))
    );
    let frame = encode_frame("valid").unwrap();
    writer.write_frame(&frame).unwrap();
    assert_eq!(output, frame);
}

struct PartialFailure(bool);

impl Write for PartialFailure {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        if self.0 {
            return Err(io::ErrorKind::BrokenPipe.into());
        }
        self.0 = true;
        Ok(buf.len().min(1))
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

#[test]
fn partial_write_cannot_be_retried() {
    let frame = encode_frame("body").unwrap();
    let mut writer = FrameWriter::new(PartialFailure(false));
    assert_eq!(
        writer.write_frame(&frame),
        Err(StreamError::Io(io::ErrorKind::BrokenPipe))
    );
    assert_eq!(writer.write_frame(&frame), Err(StreamError::Closed));
}

#[test]
fn loopback_round_trip_over_real_socket() {
    let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
    let timeout = Duration::from_secs(5);
    let client = TcpStream::connect_timeout(&listener.local_addr().unwrap(), timeout).unwrap();
    let (server, _) = listener.accept().unwrap();
    client.set_read_timeout(Some(timeout)).unwrap();
    client.set_write_timeout(Some(timeout)).unwrap();
    server.set_read_timeout(Some(timeout)).unwrap();
    server.set_write_timeout(Some(timeout)).unwrap();
    let request = encode_frame("request").unwrap();
    let response = encode_frame("response").unwrap();
    FrameWriter::new(&client).write_frame(&request).unwrap();
    assert_eq!(FrameReader::new(&server).read_frame(), Ok(Some(request)));
    FrameWriter::new(&server).write_frame(&response).unwrap();
    assert_eq!(FrameReader::new(&client).read_frame(), Ok(Some(response)));
}

struct InterruptEachByte<R> {
    inner: R,
    interrupt_next: bool,
}

impl<R: Read> Read for InterruptEachByte<R> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        if self.interrupt_next {
            self.interrupt_next = false;
            return Err(io::ErrorKind::Interrupted.into());
        }
        self.interrupt_next = true;
        let length = buf.len().min(1);
        self.inner.read(&mut buf[..length])
    }
}

#[test]
fn interrupted_reads_retry_without_losing_frame_position() {
    let frame = encode_frame("interrupted reads").unwrap();
    let mut reader = FrameReader::new(InterruptEachByte {
        inner: Cursor::new(&frame),
        interrupt_next: true,
    });
    assert_eq!(reader.read_frame(), Ok(Some(frame.clone())));
    assert_eq!(reader.read_frame(), Ok(None));
    assert_eq!(reader.read_frame(), Err(StreamError::Closed));
}

struct FlushFailure<'a>(&'a mut Vec<u8>);

impl Write for FlushFailure<'_> {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.0.write(buf)
    }

    fn flush(&mut self) -> io::Result<()> {
        Err(io::ErrorKind::BrokenPipe.into())
    }
}

#[test]
fn flush_failure_closes_without_resending_already_written_bytes() {
    let frame = encode_frame("written before flush").unwrap();
    let mut output = Vec::new();
    {
        let mut writer = FrameWriter::new(FlushFailure(&mut output));
        assert_eq!(
            writer.write_frame(&frame),
            Err(StreamError::Io(io::ErrorKind::BrokenPipe))
        );
        assert_eq!(writer.write_frame(&frame), Err(StreamError::Closed));
    }
    assert_eq!(output, frame);
}
