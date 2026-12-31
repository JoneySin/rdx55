//! Per-request producer. Telegram transport and the HTTP writer belong to the
//! caller's asyncio loop. Only immutable bytes cross the boundary.
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use std::collections::VecDeque;

#[pyclass]
pub struct Stream {
    pending: VecDeque<Py<PyAny>>,
    offset: u64,
    size: usize,
    first: usize,
    last: usize,
    parts: u64,
    issued: u64,
    delivered: u64,
    window: usize,
    waiting: bool,
}

#[pymethods]
impl Stream {
    #[new]
    fn new(
        offset: u64,
        first: usize,
        last: usize,
        parts: u64,
        size: usize,
        window: usize,
    ) -> PyResult<Self> {
        if parts == 0
            || size == 0
            || size > 1048576
            || first >= size
            || last == 0
            || last > size
            || (parts == 1 && first >= last)
            || window == 0
            || (parts - 1)
                .checked_mul(size as u64)
                .and_then(|n| offset.checked_add(n))
                .is_none()
        {
            return Err(PyValueError::new_err("Invalid Telegram stream bounds"));
        }
        Ok(Self {
            pending: VecDeque::new(),
            offset,
            size,
            first,
            last,
            parts,
            issued: 0,
            delivered: 0,
            window: window.min(32),
            waiting: false,
        })
    }

    // Refill immediately after a read, so writing to a slow player overlaps
    // the next Telegram fetch without growing memory with the file size.
    fn fill(&mut self, submit: &Bound<'_, PyAny>) -> PyResult<()> {
        while self.issued < self.parts && self.pending.len() < self.window {
            let position = self.offset + self.issued * self.size as u64;
            let task = submit.call1((position, self.size))?;
            self.pending.push_back(task.unbind());
            self.issued += 1;
        }
        Ok(())
    }

    fn take(&mut self) -> PyResult<Option<Py<PyAny>>> {
        if self.waiting {
            return Err(PyRuntimeError::new_err("Read already pending"));
        }
        let task = self.pending.pop_front();
        self.waiting = task.is_some();
        Ok(task)
    }

    fn accept<'py>(&mut self, data: Bound<'py, PyBytes>) -> PyResult<Bound<'py, PyBytes>> {
        if !self.waiting {
            return Err(PyRuntimeError::new_err("Unsolicited read"));
        }
        self.waiting = false;
        let start = if self.delivered == 0 { self.first } else { 0 };
        let end = if self.delivered + 1 == self.parts {
            self.last
        } else {
            self.size
        };
        let bytes = data.as_bytes();
        if bytes.len() < end || bytes.len() > self.size {
            return Err(PyRuntimeError::new_err("Incomplete stream chunk"));
        }
        self.delivered += 1;
        if start == 0 && end == bytes.len() {
            Ok(data)
        } else {
            Ok(PyBytes::new(data.py(), &bytes[start..end]))
        }
    }

    fn close(&mut self, py: Python<'_>) -> PyResult<Vec<Py<PyAny>>> {
        self.issued = self.parts;
        let tasks: Vec<_> = self.pending.drain(..).collect();
        for task in &tasks {
            task.call_method0(py, "cancel")?;
        }
        Ok(tasks)
    }
}

use std::collections::HashMap;
use std::time::{Duration, Instant};

// Never key a chunk by message ID alone. A strong FileId reference pins its
// identity for the entire lifetime of a pending read or cache entry.
type Key = (usize, u64, usize);
struct Read {
    owner: Py<PyAny>,
    task: Py<PyAny>,
    readers: usize,
}
struct Block {
    key: Key,
    _owner: Py<PyAny>,
    data: Py<PyBytes>,
    expires: Instant,
}

#[pyclass]
#[derive(Default)]
pub struct ReadPool {
    active: HashMap<Key, Read>,
    blocks: VecDeque<Block>,
}

#[pymethods]
impl ReadPool {
    #[new]
    fn new() -> Self {
        Self::default()
    }
    fn clear(&mut self) {
        self.blocks.clear();
    }
    fn __len__(&self) -> usize {
        self.active.len()
    }

    fn acquire(
        &mut self,
        py: Python<'_>,
        owner: Py<PyAny>,
        offset: u64,
        size: usize,
        submit: &Bound<'_, PyAny>,
    ) -> PyResult<(Option<Py<PyBytes>>, Option<Py<PyAny>>)> {
        let key = (owner.as_ptr() as usize, offset, size);
        let now = Instant::now();
        self.blocks.retain(|b| b.expires > now);
        if let Some(i) = self.blocks.iter().position(|b| b.key == key) {
            let block = self.blocks.remove(i).unwrap();
            let data = block.data.clone_ref(py);
            self.blocks.push_back(block);
            return Ok((Some(data), None));
        }
        let read = match self.active.entry(key) {
            std::collections::hash_map::Entry::Occupied(e) => e.into_mut(),
            std::collections::hash_map::Entry::Vacant(e) => {
                let task = submit.call0()?.unbind();
                e.insert(Read {
                    owner,
                    task,
                    readers: 0,
                })
            }
        };
        read.readers += 1;
        Ok((None, Some(read.task.clone_ref(py))))
    }

    // Only the final waiter may cancel an unfinished Telegram request.
    #[pyo3(signature=(owner,offset,size,data))]
    fn release(
        &mut self,
        owner: &Bound<'_, PyAny>,
        offset: u64,
        size: usize,
        data: Option<Bound<'_, PyBytes>>,
    ) -> PyResult<bool> {
        let key = (owner.as_ptr() as usize, offset, size);
        let read = self
            .active
            .get_mut(&key)
            .ok_or_else(|| PyRuntimeError::new_err("Missing chunk lease"))?;
        if let Some(bytes) = data {
            if size <= 1048576
                && bytes.as_bytes().len() == size
                && !self.blocks.iter().any(|b| b.key == key)
            {
                if self.blocks.len() >= 8 {
                    self.blocks.pop_front();
                }
                self.blocks.push_back(Block {
                    key,
                    _owner: read.owner.clone_ref(owner.py()),
                    data: bytes.unbind(),
                    expires: Instant::now() + Duration::from_secs(15),
                });
            }
        }
        read.readers -= 1;
        if read.readers != 0 {
            return Ok(false);
        }
        self.active.remove(&key);
        Ok(true)
    }
}

/// A shared flood deadline across all media requests. The asyncio adapter
/// supplies a monotonic clock and releases its permit before retrying.
#[pyclass]
#[derive(Default)]
pub struct FetchPolicy {
    deadline: f64,
}

#[pymethods]
impl FetchPolicy {
    #[new]
    fn new() -> Self {
        Self::default()
    }

    fn remaining(&self, now: f64) -> f64 {
        (self.deadline - now).max(0.0)
    }

    #[pyo3(signature=(now,attempt,invoke,flood))]
    fn retry(&mut self, now: f64, attempt: u32, invoke: bool, flood: Option<u32>) -> Option<f64> {
        let limit = if invoke { 2 } else { 4 };
        if let Some(seconds) = flood {
            self.deadline = self.deadline.max(now + seconds as f64 + 0.5);
            if seconds > 20 {
                return None;
            }
        }
        if attempt >= limit {
            return None;
        }
        Some(if flood.is_some() {
            0.0
        } else {
            0.4 * attempt as f64
        })
    }
}
