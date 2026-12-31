use pyo3::prelude::*;
type Metadata = (u32, u32, Option<f64>);

fn word(data: &[u8], i: usize) -> u32 {
    u32::from_be_bytes(data[i..i + 4].try_into().unwrap())
}

// A Telegram sample can end inside the last box. Clamp payloads to the
// available bytes, but never accept an incomplete or non-advancing header.
fn boxes(mut data: &[u8]) -> impl Iterator<Item = (&[u8], &[u8])> {
    std::iter::from_fn(move || {
        let kind = data.get(4..8)?;
        let mut start = 8;
        let size = match word(data, 0) {
            0 => data.len(),
            1 => {
                start = 16;
                usize::try_from(u64::from_be_bytes(data.get(8..16)?.try_into().ok()?))
                    .unwrap_or(usize::MAX)
            }
            n => n as usize,
        };
        if kind == b"uuid" {
            start += 16
        }
        let end = size.min(data.len());
        let payload = data.get(start..end)?;
        data = &data[end..];
        Some((kind, payload))
    })
}

fn duration(p: &[u8]) -> Option<f64> {
    let (scale, ticks) = match *p.first()? {
        1 if p.len() >= 32 => (word(p, 20), u64::from_be_bytes(p[24..32].try_into().ok()?)),
        1 => return None,
        _ if p.len() >= 20 => (word(p, 12), word(p, 16) as u64),
        _ => return None,
    };
    (scale > 0 && ticks > 0).then(|| ticks as f64 / scale as f64)
}

fn track(data: &[u8]) -> (u32, u32) {
    let mut dimensions = (0, 0);
    let mut video = true;
    for (kind, p) in boxes(data) {
        match kind {
            b"tkhd" => {
                let i = if p.first() == Some(&1) { 88 } else { 76 };
                dimensions = (0, 0);
                if p.len() < i + 8 {
                    continue;
                }
                let dim = |j| (word(p, j) as f64 / 65536.).round_ties_even() as u32;
                dimensions = (dim(i), dim(i + 4));
                let m = i - 36;
                if word(p, m) == 0
                    && word(p, m + 16) == 0
                    && word(p, m + 4) != 0
                    && word(p, m + 12) != 0
                {
                    dimensions = (dimensions.1, dimensions.0);
                }
            }
            b"mdia" => {
                if let Some((_, handler)) = boxes(p).find(|(k, _)| *k == b"hdlr") {
                    video = handler.get(8..12) == Some(b"vide")
                }
            }
            _ => (),
        }
    }
    if video {
        dimensions
    } else {
        (0, 0)
    }
}

#[pyfunction]
pub fn movie(py: Python<'_>, data: &[u8], payload: bool) -> Metadata {
    py.allow_threads(|| {
        let mut result = (0, 0, None);
        let body = if payload {
            data
        } else if let Some((_, p)) = boxes(data).find(|(k, _)| *k == b"moov") {
            p
        } else {
            return result;
        };
        for (kind, p) in boxes(body) {
            match kind {
                b"mvhd" if result.2.is_none() => result.2 = duration(p),
                b"trak" if result.0 == 0 => {
                    let (w, h) = track(p);
                    if w > 0 && h > 0 {
                        result.0 = w;
                        result.1 = h
                    }
                }
                _ => (),
            }
        }
        result
    })
}
