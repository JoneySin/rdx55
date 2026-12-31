use pyo3::prelude::*;
use std::collections::HashMap;
mod containers;
mod mp4;
mod stream;

// Preserve encounter order independently of hash order. An episode repeated
// at multiple resolutions counts as one identity for series admission.
#[pyfunction]
fn buckets(
    py: Python<'_>,
    rows: Vec<(String, String, String)>,
    series: bool,
    low: usize,
    high: usize,
) -> Vec<Vec<usize>> {
    py.allow_threads(move || {
        let mut lookup = HashMap::new();
        let mut groups: Vec<Vec<usize>> = Vec::new();
        for (i, (title, duration, episode)) in rows.iter().enumerate() {
            if title.is_empty() {
                continue;
            }
            let key = (title, duration, if series { "" } else { episode.as_str() });
            let j = *lookup.entry(key).or_insert_with(|| {
                groups.push(Vec::new());
                groups.len() - 1
            });
            groups[j].push(i);
        }
        groups
            .into_iter()
            .filter(|g| {
                (low..=high).contains(&g.len())
                    && (!series || g.iter().any(|&i| rows[i].2 != rows[g[0]].2))
            })
            .collect()
    })
}

fn number(s: &str) -> Option<u64> {
    if s.is_empty() || s.len() > 4300 || !s.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    Some(s.bytes().fold(0u64, |n, b| {
        n.saturating_mul(10).saturating_add((b - b'0') as u64)
    }))
}

#[pyfunction]
fn stream_plan(header: &str, size: u64) -> Option<(u64, u64, u64, bool, u64, u64, u64, u64, u64)> {
    let end = size.checked_sub(1)?;
    let (unit, spec) = header.split_once('=').unwrap_or((header, ""));
    let partial = unit.trim().eq_ignore_ascii_case("bytes");
    let (first, last) = if partial {
        let (a, b) = spec.split(',').next()?.trim().split_once('-')?;
        if a.is_empty() {
            (size.saturating_sub(number(b)?), end)
        } else {
            (
                number(a)?,
                if b.is_empty() {
                    end
                } else {
                    number(b)?.min(end)
                },
            )
        }
    } else {
        (0, end)
    };
    let length = last.checked_sub(first)? + 1;
    let chunk = length.clamp(4096, 1048576).next_power_of_two();
    let offset = first / chunk * chunk;
    Some((
        first,
        last,
        length,
        partial,
        chunk,
        offset,
        first - offset,
        last % chunk + 1,
        last / chunk - first / chunk + 1,
    ))
}

#[pymodule]
fn rdx_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<stream::Stream>()?;
    m.add_class::<stream::ReadPool>()?;
    m.add_class::<stream::FetchPolicy>()?;
    m.add_function(wrap_pyfunction!(buckets, m)?)?;
    m.add_function(wrap_pyfunction!(stream_plan, m)?)?;
    m.add_function(wrap_pyfunction!(mp4::movie, m)?)?;
    m.add_function(wrap_pyfunction!(containers::matroska, m)?)?;
    m.add_function(wrap_pyfunction!(containers::avi, m)?)?;
    Ok(())
}
