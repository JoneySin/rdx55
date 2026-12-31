use pyo3::prelude::*;

fn uint(b: &[u8]) -> u128 {
    b.iter().fold(0, |n, &x| (n << 8) | x as u128)
}

fn vint(data: &mut &[u8], id: bool) -> Option<u64> {
    let len = data.first()?.leading_zeros() as usize + 1;
    if len > 8 {
        return None;
    }
    let n = uint(data.get(..len)?) as u64;
    *data = &data[len..];
    if id {
        return Some(n);
    }
    let mask = (1u64 << (7 * len)) - 1;
    Some(if n & mask == mask { u64::MAX } else { n & mask })
}

fn element<'a>(data: &mut &'a [u8]) -> Option<(u64, u64, &'a [u8])> {
    let id = vint(data, true)?;
    let size = vint(data, false)?;
    let n = usize::try_from(size).unwrap_or(usize::MAX).min(data.len());
    let (body, rest) = data.split_at(n);
    *data = rest;
    Some((id, size, body))
}

#[derive(Default)]
struct Matroska {
    dims: [u128; 4],
    duration: Option<f64>,
    scale: Option<u128>,
    seen: bool,
    done: bool,
}

const SEGMENT: u64 = 0x18538067;
impl Matroska {
    fn walk(&mut self, mut data: &[u8], depth: u8, video: bool) {
        if depth > 8 {
            return;
        }
        while !self.done {
            let Some((id, size, p)) = element(&mut data) else {
                break;
            };
            if size == 0 {
                continue;
            }
            match id {
                SEGMENT | 0x1549a966 | 0x1654ae6b | 0xae => self.walk(p, depth + 1, video),
                0xe0 => {
                    if !self.seen {
                        self.seen = true;
                        self.walk(p, depth + 1, true);
                        self.done = self.duration.is_some();
                    }
                }
                _ if p.is_empty() || p.len() > 16 => continue,
                _ => {
                    match id {
                        0x4489 if self.duration.is_none() => {
                            self.duration = match p.len() {
                                4 => Some(f32::from_be_bytes(p.try_into().unwrap()) as f64),
                                8 => Some(f64::from_be_bytes(p.try_into().unwrap())),
                                _ => None,
                            }
                        }
                        0x2ad7b1 if self.scale.is_none() => self.scale = Some(uint(p)),
                        _ if video => {
                            if let Some(i) =
                                [0xb0, 0xba, 0x54b0, 0x54ba].iter().position(|&k| k == id)
                            {
                                if self.dims[i] == 0 {
                                    self.dims[i] = uint(p)
                                }
                            }
                        }
                        _ => (),
                    }
                    self.done =
                        self.seen && !video && self.duration.is_some() && self.scale.is_some();
                }
            }
        }
    }
}

#[pyfunction]
pub fn matroska(py: Python<'_>, data: &[u8]) -> (u128, u128, Option<f64>) {
    py.allow_threads(|| {
        let mut input = data;
        if data.len() >= 16 && matches!(element(&mut input), Some((0x1a45dfa3, _, _))) {
            while let Some((id, size, p)) = element(&mut input) {
                if id == SEGMENT {
                    let mut s = Matroska::default();
                    s.walk(p, 0, false);
                    let [pw, ph, dw, dh] = s.dims;
                    let (w, h) = if dw != 0 && dh != 0 {
                        (dw, dh)
                    } else {
                        (pw, ph)
                    };
                    let scale = s.scale.filter(|&n| n > 0).unwrap_or(1000000);
                    return (
                        w,
                        h,
                        s.duration
                            .filter(|&v| v != 0.)
                            .map(|v| v * scale as f64 / 1e9),
                    );
                }
                if size == 0 {
                    break;
                }
            }
        }
        (0, 0, None)
    })
}

fn little(p: &[u8], i: usize) -> u32 {
    u32::from_le_bytes(p[i..i + 4].try_into().unwrap())
}
type Avi = (u32, u32, Option<f64>);

fn riff(mut data: &[u8], level: u8) -> Avi {
    let mut result = (0, 0, None);
    let mut video = false;
    while data.len() >= 8 {
        let n = little(data, 4) as usize;
        let end = 8 + n.min(data.len() - 8);
        let p = &data[8..end];
        match &data[..4] {
            b"LIST"
                if (level == 0 && p.starts_with(b"hdrl"))
                    || (level == 1 && p.starts_with(b"strl")) =>
            {
                let (w, h, d) = riff(&p[4..], level + 1);
                if w != 0 && h != 0 && result.0 == 0 {
                    result.0 = w;
                    result.1 = h
                }
                result.2 = result.2.or(d);
            }
            b"avih" if level < 2 && p.len() >= 20 => {
                let micros = little(p, 0) as u64 * little(p, 16) as u64;
                if micros != 0 {
                    result.2 = Some(micros as f64 / 1e6)
                }
            }
            b"strh" if level == 2 && p.len() >= 4 => video = p.starts_with(b"vids"),
            b"strf" if video && p.len() >= 12 => {
                let w = (little(p, 4) as i32).unsigned_abs();
                let h = (little(p, 8) as i32).unsigned_abs();
                if w != 0 && h != 0 {
                    result.0 = w;
                    result.1 = h
                }
            }
            _ => (),
        }
        data = data.get(end + (n & 1)..).unwrap_or_default();
    }
    result
}

#[pyfunction]
pub fn avi(py: Python<'_>, data: &[u8]) -> Avi {
    py.allow_threads(|| {
        if data.len() < 32 || !data.starts_with(b"RIFF") || &data[8..12] != b"AVI " {
            return (0, 0, None);
        }
        let p = &data[12..];
        riff(&p[..p.len().min(little(data, 4) as usize)], 0)
    })
}
